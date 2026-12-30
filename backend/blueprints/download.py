from __future__ import annotations

import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import quote

from flask import Blueprint, request, send_file

from cache_store import (
    CacheFetchError,
    TTL_PLAYLIST,
    TTL_SONG_META,
    TTL_SONG_URL,
    api_cached_fetch,
)
from file_utils import build_safe_filename
from music_api import name_v1, playlist_detail, url_v1
from music_downloader import DownloadException
from services import (
    APIResponse,
    _is_refresh_request,
    _netease_cache_identity,
    api_service,
)

bp = Blueprint('download', __name__)


VALID_QUALITIES = ['standard', 'exhigh', 'lossless', 'hires', 'sky', 'jyeffect', 'jymaster', 'vivid', 'dolby']
BATCH_MAX_WORKERS = 3

batch_tasks: Dict[str, Dict[str, Any]] = {}
batch_tasks_lock = threading.Lock()


def _task_snapshot(task: Dict[str, Any]) -> Dict[str, Any]:
    """返回任务的可序列化副本（去掉内部字段）"""
    return {k: v for k, v in task.items() if not k.startswith('_')}


def _get_task(task_id: str) -> Optional[Dict[str, Any]]:
    with batch_tasks_lock:
        task = batch_tasks.get(task_id)
        return _task_snapshot(task) if task else None


def _batch_download_worker(task_id: str, playlist_id: str, quality: str, limit: int = 0):
    """后台线程：逐首下载歌单歌曲到 downloads 目录"""
    try:
        cookies = api_service._get_cookies()
        detail = api_cached_fetch(
            'netease_playlist',
            {'id': str(playlist_id), 'account': _netease_cache_identity()},
            TTL_PLAYLIST,
            lambda: playlist_detail(playlist_id, cookies),
        )
        tracks = detail.get('tracks') or []
        if limit and limit > 0:
            tracks = tracks[:limit]

        with batch_tasks_lock:
            task = batch_tasks[task_id]
            task['playlist_name'] = detail.get('name') or ''
            task['total'] = len(tracks)
            task['phase'] = 'downloading'
            task['updated_at'] = time.time()

        if not tracks:
            raise RuntimeError('歌单为空或未获取到歌曲列表')

        def download_one(track: Dict[str, Any]):
            with batch_tasks_lock:
                task = batch_tasks[task_id]
                if task['_cancel']:
                    return
                task['current'] = f"{track.get('name', '')} - {track.get('artists', '')}"
                task['updated_at'] = time.time()

            song_id = track.get('id')
            last_error = ''
            for attempt in range(2):
                try:
                    result = api_service.downloader.download_music_file(int(song_id), quality, cookies)
                    if result.success:
                        with batch_tasks_lock:
                            t = batch_tasks[task_id]
                            t['completed'] += 1
                            t['success'] += 1
                            t['updated_at'] = time.time()
                        return
                    last_error = result.error_message or '下载失败'
                except Exception as e:
                    last_error = str(e)
                    api_service.logger.warning(
                        f"批量下载失败(第{attempt + 1}次): {song_id} {track.get('name', '')} - {last_error}",
                        exc_info=True,
                    )
                time.sleep(1.5)

            with batch_tasks_lock:
                t = batch_tasks[task_id]
                t['completed'] += 1
                t['failed'] += 1
                if len(t['errors']) < 500:
                    t['errors'].append({
                        'id': song_id,
                        'name': track.get('name', ''),
                        'artists': track.get('artists', ''),
                        'error': last_error[:200]
                    })
                t['updated_at'] = time.time()

        with ThreadPoolExecutor(max_workers=BATCH_MAX_WORKERS) as executor:
            futures = []
            for track in tracks:
                with batch_tasks_lock:
                    if batch_tasks[task_id]['_cancel']:
                        break
                futures.append(executor.submit(download_one, track))
            for future in futures:
                future.result()

        with batch_tasks_lock:
            t = batch_tasks[task_id]
            t['finished_at'] = time.time()
            t['updated_at'] = t['finished_at']
            if t['_cancel']:
                t['status'] = 'cancelled'
                t['phase'] = 'cancelled'
                t['message'] = f"已取消，完成 {t['completed']}/{t['total']}"
            else:
                t['status'] = 'completed'
                t['phase'] = 'done'
                t['message'] = f"下载完成：成功 {t['success']} 首，失败 {t['failed']} 首"

    except Exception as e:
        api_service.logger.exception(f"批量下载任务异常: {e}")
        with batch_tasks_lock:
            task = batch_tasks.get(task_id)
            if task:
                task['status'] = 'failed'
                task['phase'] = 'failed'
                task['error'] = str(e)
                task['message'] = f"任务失败：{e}"
                task['finished_at'] = time.time()
                task['updated_at'] = task['finished_at']


@bp.route('/playlist/download', methods=['POST'])
def start_playlist_download():
    """创建歌单批量下载任务（后台执行，下载到 downloads 目录）"""
    try:
        data = api_service._safe_get_request_data()
        playlist_id = data.get('id') or data.get('url')
        quality = data.get('quality', 'lossless')
        limit = int(data.get('limit') or 0)

        validation_error = api_service._validate_request_params({'playlist_id': playlist_id})
        if validation_error:
            return validation_error

        if quality not in VALID_QUALITIES:
            return APIResponse.error(f"无效的音质参数，支持: {', '.join(VALID_QUALITIES)}")

        playlist_id = api_service._extract_music_id(str(playlist_id))

        with batch_tasks_lock:
            for existing in batch_tasks.values():
                if existing['status'] in ('pending', 'running'):
                    if (existing['playlist_id'] == playlist_id
                            and existing['quality'] == quality):
                        return APIResponse.success(_task_snapshot(existing), "该歌单已有批量下载任务在进行")
                    return APIResponse.error("已有批量下载任务在进行，请等待完成或取消后再试", 409)

            task_id = uuid.uuid4().hex[:12]
            task = {
                'task_id': task_id,
                'playlist_id': playlist_id,
                'playlist_name': '',
                'quality': quality,
                'status': 'pending',
                'phase': 'fetching',
                'total': 0,
                'completed': 0,
                'success': 0,
                'failed': 0,
                'current': '',
                'errors': [],
                'message': '正在获取歌单信息...',
                'downloads_dir': str(api_service.get_download_dir().absolute()),
                'created_at': time.time(),
                'updated_at': time.time(),
                'finished_at': None,
                '_cancel': False,
            }
            batch_tasks[task_id] = task

        threading.Thread(
            target=_batch_download_worker,
            args=(task_id, playlist_id, quality, limit),
            daemon=True,
            name=f"batch-download-{task_id}"
        ).start()

        return APIResponse.success(_task_snapshot(task), "批量下载任务已创建", 202)

    except Exception as e:
        api_service.logger.exception(f"创建歌单批量下载任务失败: {e}")
        return APIResponse.error(f"创建批量下载任务失败: {str(e)}", 500)


@bp.route('/playlist/download/status', methods=['GET'])
def get_playlist_download_status():
    """查询歌单批量下载任务进度"""
    task_id = request.args.get('task_id')
    if not task_id:
        return APIResponse.error("缺少 task_id 参数", 400)
    task = _get_task(task_id)
    if not task:
        return APIResponse.error("任务不存在", 404)
    return APIResponse.success(task, "获取任务进度成功")


@bp.route('/playlist/download/cancel', methods=['POST'])
def cancel_playlist_download():
    """取消歌单批量下载任务"""
    data = api_service._safe_get_request_data()
    task_id = data.get('task_id')
    if not task_id:
        return APIResponse.error("缺少 task_id 参数", 400)
    with batch_tasks_lock:
        task = batch_tasks.get(task_id)
        if not task:
            return APIResponse.error("任务不存在", 404)
        if task['status'] in ('pending', 'running'):
            task['_cancel'] = True
            task['message'] = '正在取消...'
            task['updated_at'] = time.time()
        snapshot = _task_snapshot(task)
    return APIResponse.success(snapshot, "已发送取消请求")


@bp.route('/download', methods=['GET', 'POST'])
@bp.route('/Download', methods=['GET', 'POST'])  # 向后兼容
def download_music_api():
    """下载音乐API"""
    try:
        # 获取请求参数
        data = api_service._safe_get_request_data()
        music_id = data.get('id')
        quality = data.get('quality', 'lossless')
        return_format = data.get('format', 'file')  # file 或 json

        # 参数验证
        validation_error = api_service._validate_request_params({'music_id': music_id})
        if validation_error:
            return validation_error

        # 验证音质参数
        valid_qualities = ['standard', 'exhigh', 'lossless', 'hires', 'sky', 'jyeffect', 'jymaster', 'vivid', 'dolby']
        if quality not in valid_qualities:
            return APIResponse.error(f"无效的音质参数，支持: {', '.join(valid_qualities)}")

        # 验证返回格式
        if return_format not in ['file', 'json']:
            return APIResponse.error("返回格式只支持 'file' 或 'json'")

        music_id = api_service._extract_music_id(music_id)
        cookies = api_service._get_cookies()
        refresh = _is_refresh_request(data)
        cache_account = _netease_cache_identity()

        def _fetch_song_detail():
            result = name_v1(music_id)
            if not result or 'songs' not in result or not result['songs']:
                raise CacheFetchError("未找到音乐信息")
            return result

        def _fetch_song_url():
            result = url_v1(music_id, quality, cookies)
            if not result or 'data' not in result or not result['data'] or not result['data'][0].get('url'):
                raise CacheFetchError("无法获取音乐下载链接，可能是版权限制或音质不支持")
            return result

        # 获取音乐基本信息（缓存 24 小时）
        try:
            song_info = api_cached_fetch(
                'netease_song_detail',
                {'id': str(music_id), 'account': cache_account},
                TTL_SONG_META,
                _fetch_song_detail,
                refresh=refresh,
            )
        except CacheFetchError as e:
            return APIResponse.error(str(e), 404)

        # 获取音乐下载链接（直链仅缓存 2 分钟）
        try:
            url_info = api_cached_fetch(
                'netease_song_url',
                {'id': str(music_id), 'level': quality, 'account': cache_account},
                TTL_SONG_URL,
                _fetch_song_url,
                refresh=refresh,
                allow_stale=False,
            )
        except CacheFetchError as e:
            return APIResponse.error(str(e), 404)

        # 构建音乐信息
        song_data = song_info['songs'][0]
        url_data = url_info['data'][0]

        music_info = {
            'id': music_id,
            'name': song_data['name'],
            'artist_string': ', '.join(artist['name'] for artist in song_data['ar']),
            'album': song_data['al']['name'],
            'pic_url': song_data['al']['picUrl'],
            'file_type': url_data['type'],
            'file_size': url_data['size'],
            'duration': song_data.get('dt', 0),
            'download_url': url_data['url']
        }

        # 生成安全文件名（过滤非法字符并按 UTF-8 字节截断，保留 [quality] 与扩展名）
        filename = build_safe_filename(
            music_info['name'],
            music_info['file_type'],
            suffix=f" [{quality}]",
        )

        file_path = api_service.get_download_dir('netease') / filename

        # 检查文件是否已存在
        if file_path.exists():
            api_service.logger.info(f"文件已存在: {filename}")
        else:
            # 使用优化后的下载器下载
            try:
                download_result = api_service.downloader.download_music_file(
                    music_id, quality, cookies
                )

                if not download_result.success:
                    return APIResponse.error(f"下载失败: {download_result.error_message}", 500)

                file_path = Path(download_result.file_path)
                api_service.logger.info(f"下载完成: {filename}")

            except DownloadException as e:
                api_service.logger.exception(f"下载异常: {e}")
                return APIResponse.error(f"下载失败: {str(e)}", 500)

        # 根据返回格式返回结果
        if return_format == 'json':
            response_data = {
                'music_id': music_id,
                'name': music_info['name'],
                'artist': music_info['artist_string'],
                'album': music_info['album'],
                'quality': quality,
                'quality_name': api_service._get_quality_display_name(quality),
                'file_type': music_info['file_type'],
                'file_size': music_info['file_size'],
                'file_size_formatted': api_service._format_file_size(music_info['file_size']),
                'file_path': str(file_path.absolute()),
                'filename': filename,
                'duration': music_info['duration']
            }
            return APIResponse.success(response_data, "下载完成")
        else:
            # 返回文件下载
            if not file_path.exists():
                return APIResponse.error("文件不存在", 404)

            try:
                response = send_file(
                    str(file_path),
                    as_attachment=True,
                    download_name=filename,
                    mimetype=f"audio/{music_info['file_type']}"
                )
                response.headers['X-Download-Message'] = 'Download completed successfully'
                response.headers['X-Download-Filename'] = quote(filename, safe='')
                return response
            except Exception as e:
                api_service.logger.exception(f"发送文件失败: {e}")
                return APIResponse.error(f"文件发送失败: {str(e)}", 500)

    except Exception as e:
        api_service.logger.exception(f"下载音乐异常: {e}")
        return APIResponse.error(f"下载异常: {str(e)}", 500)
