from __future__ import annotations

import sys
import time

from flask import Blueprint, request

from cache_store import (
    CacheFetchError,
    TTL_ALBUM,
    TTL_MY_PLAYLISTS,
    TTL_PLAYLIST,
    TTL_SEARCH,
    TTL_SONG_META,
    TTL_SONG_URL,
    api_cached_fetch,
    rewrite_image_urls,
)
from music_api import (
    APIException,
    album_detail,
    fetch_account_info,
    get_api_session,
    lyric_v1,
    name_v1,
    playlist_detail,
    search_music,
    url_v1,
)
from services import (
    APIResponse,
    APP_VERSION,
    _get_accounts_status,
    _is_refresh_request,
    _netease_cache_identity,
    api_service,
    config,
)

bp = Blueprint('music', __name__)


@bp.route('/health', methods=['GET'])
def health_check():
    """健康检查API"""
    try:
        # 检查当前生效账号的 Cookie 状态（主账号无 VIP 时可能是子账号）
        cookies = api_service._get_cookies()
        cookie_status = 'valid' if cookies else 'invalid'

        health_info = {
            'service': 'running',
            'timestamp': int(time.time()) if 'time' in sys.modules else None,
            'cookie_status': cookie_status,
            'cookie_count': len(cookies),
            'downloads_dir': str(api_service.downloads_path.absolute()),
            'version': APP_VERSION
        }

        return APIResponse.success(health_info, "API服务运行正常")

    except Exception as e:
        api_service.logger.exception(f"健康检查失败: {e}")
        return APIResponse.error(f"健康检查失败: {str(e)}", 500)


@bp.route('/song', methods=['GET', 'POST'])
@bp.route('/Song_V1', methods=['GET', 'POST'])  # 向后兼容
def get_song_info():
    """获取歌曲信息API"""
    try:
        # 获取请求参数
        data = api_service._safe_get_request_data()
        song_ids = data.get('ids') or data.get('id')
        url = data.get('url')
        level = data.get('level', 'lossless')
        info_type = data.get('type', 'url')

        # 参数验证
        if not song_ids and not url:
            return APIResponse.error("必须提供 'ids'、'id' 或 'url' 参数")

        # 提取音乐ID
        music_id = api_service._extract_music_id(song_ids or url)

        # 验证音质参数
        valid_levels = ['standard', 'exhigh', 'lossless', 'hires', 'sky', 'jyeffect', 'jymaster', 'vivid', 'dolby']
        if level not in valid_levels:
            return APIResponse.error(f"无效的音质参数，支持: {', '.join(valid_levels)}")

        # 验证类型参数
        valid_types = ['url', 'name', 'lyric', 'json']
        if info_type not in valid_types:
            return APIResponse.error(f"无效的类型参数，支持: {', '.join(valid_types)}")

        cookies = api_service._get_cookies()
        refresh = _is_refresh_request(data)
        cache_account = _netease_cache_identity()

        def _fetch_song_detail():
            result = name_v1(music_id)
            if not result or 'songs' not in result or not result['songs']:
                raise CacheFetchError("未找到歌曲信息")
            return result

        def _fetch_song_url():
            result = url_v1(music_id, level, cookies)
            if not result or not result.get('data') or len(result['data']) == 0:
                raise CacheFetchError("获取音乐URL失败，可能是版权限制或音质不支持")
            return result

        def _fetch_lyric():
            result = lyric_v1(music_id, cookies)
            if result is None:
                raise CacheFetchError("获取歌词失败")
            return result

        # 根据类型获取不同信息（元数据/歌词缓存 24 小时，直链只缓存 2 分钟）
        if info_type == 'url':
            try:
                result = api_cached_fetch(
                    'netease_song_url',
                    {'id': str(music_id), 'level': level, 'account': cache_account},
                    TTL_SONG_URL,
                    _fetch_song_url,
                    refresh=refresh,
                    allow_stale=False,
                )
            except CacheFetchError as e:
                return APIResponse.error(str(e), 404)
            song_data = result['data'][0]
            response_data = {
                'id': song_data.get('id'),
                'url': song_data.get('url'),
                'level': song_data.get('level'),
                'quality_name': api_service._get_quality_display_name(song_data.get('level', level)),
                'size': song_data.get('size'),
                'size_formatted': api_service._format_file_size(song_data.get('size', 0)),
                'type': song_data.get('type'),
                'bitrate': song_data.get('br')
            }
            return APIResponse.success(response_data, "获取歌曲URL成功")

        elif info_type == 'name':
            try:
                result = api_cached_fetch(
                    'netease_song_detail',
                    {'id': str(music_id), 'account': cache_account},
                    TTL_SONG_META,
                    _fetch_song_detail,
                    refresh=refresh,
                )
            except CacheFetchError as e:
                return APIResponse.error(str(e), 404)
            return APIResponse.success(rewrite_image_urls(result, 'netease'), "获取歌曲信息成功")

        elif info_type == 'lyric':
            result = api_cached_fetch(
                'netease_lyric',
                {'id': str(music_id), 'account': cache_account},
                TTL_SONG_META,
                _fetch_lyric,
                refresh=refresh,
            )
            return APIResponse.success(result, "获取歌词成功")

        elif info_type == 'json':
            # 获取完整的歌曲信息（用于前端解析）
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
            lyric_info = api_cached_fetch(
                'netease_lyric',
                {'id': str(music_id), 'account': cache_account},
                TTL_SONG_META,
                _fetch_lyric,
                refresh=refresh,
            )
            try:
                url_info = api_cached_fetch(
                    'netease_song_url',
                    {'id': str(music_id), 'level': level, 'account': cache_account},
                    TTL_SONG_URL,
                    _fetch_song_url,
                    refresh=refresh,
                    allow_stale=False,
                )
            except CacheFetchError:
                url_info = None

            if not song_info or 'songs' not in song_info or not song_info['songs']:
                return APIResponse.error("未找到歌曲信息", 404)

            song_data = song_info['songs'][0]

            # 构建前端期望的响应格式
            response_data = {
                'id': music_id,
                'name': song_data.get('name', ''),
                'ar_name': ', '.join(artist['name'] for artist in song_data.get('ar', [])),
                'al_name': song_data.get('al', {}).get('name', ''),
                'pic': song_data.get('al', {}).get('picUrl', ''),
                'level': level,
                'lyric': lyric_info.get('lrc', {}).get('lyric', '') if lyric_info else '',
                'tlyric': lyric_info.get('tlyric', {}).get('lyric', '') if lyric_info else ''
            }

            # 添加URL和大小信息
            if url_info and url_info.get('data') and len(url_info['data']) > 0:
                url_data = url_info['data'][0]
                response_data.update({
                    'url': url_data.get('url', ''),
                    'size': api_service._format_file_size(url_data.get('size', 0)),
                    'level': url_data.get('level', level)
                })
            else:
                response_data.update({
                    'url': '',
                    'size': '获取失败'
                })

            return APIResponse.success(rewrite_image_urls(response_data, 'netease'), "获取歌曲信息成功")

    except APIException as e:
        api_service.logger.warning(f"API调用失败: {e}")
        return APIResponse.error(f"API调用失败: {str(e)}", 500)
    except Exception as e:
        api_service.logger.exception(f"获取歌曲信息异常: {e}")
        return APIResponse.error(f"服务器错误: {str(e)}", 500)


@bp.route('/search', methods=['GET', 'POST'])
@bp.route('/Search', methods=['GET', 'POST'])  # 向后兼容
def search_music_api():
    """搜索音乐API"""
    try:
        # 获取请求参数
        data = api_service._safe_get_request_data()
        keyword = data.get('keyword') or data.get('keywords') or data.get('q')
        limit = int(data.get('limit', 30))
        offset = int(data.get('offset', 0))
        search_type = data.get('type', '1')  # 1-歌曲, 10-专辑, 100-歌手, 1000-歌单

        # 参数验证
        validation_error = api_service._validate_request_params({'keyword': keyword})
        if validation_error:
            return validation_error

        # 限制搜索数量
        if limit > 100:
            limit = 100

        cookies = api_service._get_cookies()
        refresh = _is_refresh_request(data)
        cache_account = _netease_cache_identity()
        result = api_cached_fetch(
            'netease_search',
            {
                'keyword': str(keyword or '').strip(),
                'limit': limit,
                'offset': offset,
                'type': search_type,
                'account': cache_account,
            },
            TTL_SEARCH,
            lambda: search_music(keyword, cookies, limit),
            refresh=refresh,
        )

        # search_music返回的是歌曲列表，需要包装成前端期望的格式
        if result:
            for song in result:
                # 添加艺术家字符串（如果需要）
                if 'artists' in song:
                    song['artist_string'] = song['artists']
        result = rewrite_image_urls(result, 'netease')

        return APIResponse.success(result, "搜索完成")

    except ValueError as e:
        return APIResponse.error(f"参数格式错误: {str(e)}")
    except Exception as e:
        api_service.logger.exception(f"搜索音乐异常: {e}")
        return APIResponse.error(f"搜索失败: {str(e)}", 500)


@bp.route('/playlist', methods=['GET', 'POST'])
@bp.route('/Playlist', methods=['GET', 'POST'])  # 向后兼容
def get_playlist():
    """获取歌单详情API"""
    try:
        # 获取请求参数
        data = api_service._safe_get_request_data()
        playlist_id = data.get('id')

        # 参数验证
        validation_error = api_service._validate_request_params({'playlist_id': playlist_id})
        if validation_error:
            return validation_error

        cookies = api_service._get_cookies()
        refresh = _is_refresh_request(data)
        cache_account = _netease_cache_identity()
        result = api_cached_fetch(
            'netease_playlist',
            {'id': str(playlist_id), 'account': cache_account},
            TTL_PLAYLIST,
            lambda: playlist_detail(playlist_id, cookies),
            refresh=refresh,
        )
        result = rewrite_image_urls(result, 'netease')

        # 适配前端期望的响应格式
        response_data = {
            'status': 'success',
            'playlist': result
        }

        return APIResponse.success(response_data, "获取歌单详情成功")

    except Exception as e:
        api_service.logger.exception(f"获取歌单异常: {e}")
        return APIResponse.error(f"获取歌单失败: {str(e)}", 500)


@bp.route('/api/netease/my/playlists', methods=['GET'])
def netease_my_playlists():
    """只读获取网易云当前生效账号的我喜欢的音乐、创建/收藏的歌单"""
    try:
        refresh = _is_refresh_request(request.args)
        cache_account = _netease_cache_identity()

        def _fetch_netease_my_playlists():
            account_info = fetch_account_info(api_service._get_cookies())
            if not account_info.get('account_valid'):
                return {
                    'logged_in': False,
                    'nickname': '',
                    'avatar_url': '',
                    'userId': '',
                    'liked': None,
                    'created': [],
                    'collected': [],
                    'message': '未登录网易云音乐账号',
                }
            uid = str(account_info.get('userId') or '')
            nickname = str(account_info.get('nickname') or '')
            avatar_url = str(account_info.get('avatarUrl') or '')
            if not uid:
                raise RuntimeError("未获取到网易云账号 ID")
            cookies = api_service._get_cookies()
            headers = {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36',
                'Referer': 'https://music.163.com/',
            }
            resp = get_api_session().get(
                'https://music.163.com/api/user/playlist',
                params={'uid': uid, 'offset': 0, 'limit': 1000, 'includeVideo': 'true', 'timestamp': int(time.time() * 1000)},
                headers=headers,
                cookies=cookies,
                timeout=15,
            )
            resp.raise_for_status()
            payload = resp.json()
            if int(payload.get('code', 0)) != 200:
                raise RuntimeError(f"获取网易云歌单失败: {payload.get('message') or payload.get('code')}")

            liked = None
            created = []
            collected = []
            for pl in payload.get('playlist') or []:
                pl_id = str(pl.get('id') or '')
                if not pl_id:
                    continue
                creator = pl.get('creator') or {}
                creator_id = str(creator.get('userId') or '')
                special_type = int(pl.get('specialType') or 0)
                item = {
                    'id': pl_id,
                    'name': pl.get('name') or '',
                    'coverImgUrl': pl.get('coverImgUrl') or pl.get('picUrl') or '',
                    'description': pl.get('description') or '',
                    'trackCount': int(pl.get('trackCount') or 0),
                    'creator': creator.get('nickname') or '',
                    'category': 'created',
                    'source': 'netease',
                }
                if special_type == 5:
                    item['category'] = 'liked'
                    item['name'] = pl.get('name') or '我喜欢的音乐'
                    liked = item
                elif creator_id == uid:
                    created.append(item)
                else:
                    item['category'] = 'collected'
                    collected.append(item)
            return {
                'logged_in': True,
                'slot': _get_accounts_status().get('active_slot'),
                'slot_label': _get_accounts_status().get('active_label'),
                'nickname': nickname,
                'avatar_url': avatar_url,
                'userId': uid,
                'liked': liked,
                'created': created,
                'collected': collected,
                'synced_at': time.strftime('%Y-%m-%d %H:%M:%S'),
            }

        data = api_cached_fetch(
            'netease_my_playlists',
            {'account': cache_account},
            TTL_MY_PLAYLISTS,
            _fetch_netease_my_playlists,
            refresh=refresh,
        )
        data = rewrite_image_urls(data, 'netease')
        return APIResponse.success(data, '同步网易云歌单成功')
    except Exception as e:
        api_service.logger.exception(f"获取网易云我的歌单失败: {e}")
        return APIResponse.error(f"获取网易云我的歌单失败: {e}", 502)

@bp.route('/album', methods=['GET', 'POST'])
@bp.route('/Album', methods=['GET', 'POST'])  # 向后兼容
def get_album():
    """获取专辑详情API"""
    try:
        # 获取请求参数
        data = api_service._safe_get_request_data()
        album_id = data.get('id')

        # 参数验证
        validation_error = api_service._validate_request_params({'album_id': album_id})
        if validation_error:
            return validation_error

        cookies = api_service._get_cookies()
        refresh = _is_refresh_request(data)
        cache_account = _netease_cache_identity()
        result = api_cached_fetch(
            'netease_album',
            {'id': str(album_id), 'account': cache_account},
            TTL_ALBUM,
            lambda: album_detail(album_id, cookies),
            refresh=refresh,
        )
        result = rewrite_image_urls(result, 'netease')

        # 适配前端期望的响应格式
        response_data = {
            'status': 200,
            'album': result
        }

        return APIResponse.success(response_data, "获取专辑详情成功")

    except Exception as e:
        api_service.logger.exception(f"获取专辑异常: {e}")
        return APIResponse.error(f"获取专辑失败: {str(e)}", 500)


@bp.route('/api/info', methods=['GET'])
def api_info():
    """API信息接口"""
    try:
        info = {
            'name': '网易云音乐API服务',
            'version': APP_VERSION,
            'description': '提供网易云音乐相关API服务',
            'endpoints': {
                '/health': 'GET - 健康检查',
                '/song': 'GET/POST - 获取歌曲信息',
                '/search': 'GET/POST - 搜索音乐',
                '/playlist': 'GET/POST - 获取歌单详情',
                '/album': 'GET/POST - 获取专辑详情',
                '/download': 'GET/POST - 下载音乐',
                '/api/login/status': 'GET - 查询当前账号登录状态',
                '/api/accounts/status': 'GET - 查询主账号/子账号状态与 VIP',
                '/api/login/qr': 'GET/POST - 生成扫码登录二维码',
                '/api/login/qr/status': 'GET - 轮询扫码状态并保存 Cookie（可传 slot=main/sub1~sub5）',
                '/api/login/cookie': 'POST - 手动导入 Cookie 并写入对应账号（可传 slot=main/sub1~sub5）',
                '/api/login/captcha/sent': 'POST - 发送手机登录验证码',
                '/api/login/cellphone': 'POST - 手机号验证码登录并写入对应账号（可传 slot=main/sub1~sub5）',
                '/api/netease/my/playlists': 'GET - 只读同步当前账号我喜欢的音乐与创建/收藏歌单',
                '/api/image-cache': 'GET - 头像/封面图片缓存（默认 SQLite，可配置 MySQL）',
                '/api/cache/stats': 'GET - 查看缓存后端与占用（图片缓存默认上限 1GB）',
                '/api/info': 'GET - API信息'
            },
            'supported_qualities': [
                'standard', 'exhigh', 'lossless',
                'hires', 'sky', 'jyeffect', 'jymaster', 'vivid', 'dolby'
            ],
            'config': {
                'downloads_dir': str(api_service.get_download_dir().absolute()),
                'max_file_size': f"{config.max_file_size // (1024*1024)}MB",
                'request_timeout': f"{config.request_timeout}s"
            }
        }

        return APIResponse.success(info, "API信息获取成功")

    except Exception as e:
        api_service.logger.exception(f"获取API信息异常: {e}")
        return APIResponse.error(f"获取API信息失败: {str(e)}", 500)
