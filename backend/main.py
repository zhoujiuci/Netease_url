"""网易云音乐API服务主程序

提供网易云音乐相关API服务，包括：
- 歌曲信息获取
- 音乐搜索
- 歌单和专辑详情
- 音乐下载
- 健康检查
"""

import logging
import sys
import os
import hmac
import secrets
import time
import base64
import io
import re
import requests
import traceback
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Dict, Any, Optional, Tuple
from urllib.parse import quote
from flask import Flask, request, send_file, render_template, Response, session, redirect, url_for, g

# 项目根目录（backend 的上一级），保证从任意工作目录运行时路径一致
BASE_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = Path(__file__).resolve().parent


def _read_app_version() -> str:
    """从根目录 VERSION 读取唯一版本号，缺失时回退到默认版本"""
    try:
        version = (BASE_DIR / 'VERSION').read_text(encoding='utf-8').strip()
        return version or '2.0.0'
    except OSError:
        return '2.0.0'


APP_VERSION = _read_app_version()
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from cache_store import (
    CacheFetchError,
    TTL_ALBUM,
    TTL_MY_PLAYLISTS,
    TTL_PLAYLIST,
    TTL_SEARCH,
    TTL_SONG_META,
    TTL_SONG_URL,
    api_cached_fetch,
    cache_stats,
    get_cache_backend_info,
    get_or_fetch_image,
    is_allowed_image_url,
    normalize_image_url,
    rewrite_image_urls,
    start_cache_cleanup,
)

try:
    from music_api import (
        NeteaseAPI, APIException, QualityLevel,
        url_v1, name_v1, lyric_v1, search_music,
        playlist_detail, album_detail,
        load_cookies, parse_cookie_string, QRLoginManager, SMSLoginManager, fetch_account_info,
    )
    from music_downloader import MusicDownloader, DownloadException, AudioFormat
except ImportError as e:
    print(f"导入模块失败: {e}")
    print("请确保所有依赖模块存在且可用")
    sys.exit(1)


@dataclass
class APIConfig:
    """API配置类"""
    host: str = '0.0.0.0'
    port: int = 5000
    debug: bool = False
    downloads_dir: str = str(BASE_DIR / 'downloads')
    max_file_size: int = 500 * 1024 * 1024  # 500MB
    request_timeout: int = 30
    log_level: str = 'INFO'
    cors_origins: str = '*'


class APIResponse:
    """API响应工具类"""
    
    @staticmethod
    def success(data: Any = None, message: str = 'success', status_code: int = 200) -> Tuple[Dict[str, Any], int]:
        """成功响应"""
        response = {
            'status': status_code,
            'success': True,
            'message': message
        }
        if data is not None:
            response['data'] = data
        return response, status_code
    
    @staticmethod
    def error(message: str, status_code: int = 400, error_code: str = None) -> Tuple[Dict[str, Any], int]:
        """错误响应"""
        response = {
            'status': status_code,
            'success': False,
            'message': message
        }
        if error_code:
            response['error_code'] = error_code
        return response, status_code


class MusicAPIService:
    """音乐API服务类"""
    
    def __init__(self, config: APIConfig):
        self.config = config
        self.logger = self._setup_logger()
        self.netease_api = NeteaseAPI()

        # 下载目录：downloads/netease（单音源也按音源分目录，便于与多音源版本保持一致）
        self.downloads_path = Path(config.downloads_dir)
        self.downloads_path.mkdir(parents=True, exist_ok=True)
        self.netease_downloads_path = self.downloads_path / 'netease'
        self.netease_downloads_path.mkdir(parents=True, exist_ok=True)
        self.downloader = MusicDownloader(download_dir=str(self.netease_downloads_path))

        self.logger.info(f"音乐API服务初始化完成，下载目录: {self.downloads_path.absolute()} (网易云: {self.netease_downloads_path.name})")

    def get_download_dir(self, source: str = 'netease') -> Path:
        """获取网易云下载目录：downloads/netease"""
        path = self.netease_downloads_path
        path.mkdir(parents=True, exist_ok=True)
        return path
    
    def _setup_logger(self) -> logging.Logger:
        """设置日志记录器"""
        logger = logging.getLogger('music_api')
        logger.setLevel(getattr(logging, self.config.log_level.upper()))
        
        if not logger.handlers:
            # 控制台处理器
            console_handler = logging.StreamHandler()
            console_formatter = logging.Formatter(
                '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
            )
            console_handler.setFormatter(console_formatter)
            logger.addHandler(console_handler)
            
            # 文件处理器
            try:
                log_dir = BASE_DIR / 'logs'
                log_dir.mkdir(parents=True, exist_ok=True)
                file_handler = logging.FileHandler(log_dir / 'music_api.log', encoding='utf-8')
                file_formatter = logging.Formatter(
                    '%(asctime)s - %(name)s - %(levelname)s - %(funcName)s:%(lineno)d - %(message)s'
                )
                file_handler.setFormatter(file_formatter)
                logger.addHandler(file_handler)
            except Exception as e:
                logger.warning(f"无法创建日志文件: {e}")
        
        return logger
    
    def _get_cookies(self) -> Dict[str, str]:
        """读取当前生效账号的 Cookie（主账号无 VIP 时自动切换到有 VIP 的子账号）"""
        try:
            accounts = _get_accounts_status()
            slot = accounts.get('active_slot')
            if slot:
                cookies = _load_account_cookies(slot)
                if cookies:
                    return cookies
            cookies = load_cookies(str(ACCOUNT_SLOTS['main']['path']))
            if not cookies:
                self.logger.warning("未配置账号 Cookie，部分接口（VIP 音质）将不可用")
            return cookies
        except Exception as e:
            self.logger.error(f"读取账号 Cookie 异常: {e}")
            try:
                return load_cookies(str(ACCOUNT_SLOTS['main']['path']))
            except Exception:
                return {}
    
    def _extract_music_id(self, id_or_url: str) -> str:
        """提取音乐ID"""
        try:
            # 处理短链接
            if '163cn.tv' in id_or_url:
                import requests
                response = requests.get(id_or_url, allow_redirects=False, timeout=10)
                id_or_url = response.headers.get('Location', id_or_url)
            
            # 处理网易云链接
            if 'music.163.com' in id_or_url:
                index = id_or_url.find('id=') + 3
                if index > 2:
                    return id_or_url[index:].split('&')[0]
            
            # 直接返回ID
            return str(id_or_url).strip()
            
        except Exception as e:
            self.logger.error(f"提取音乐ID失败: {e}")
            return str(id_or_url).strip()
    
    def _format_file_size(self, size_bytes: int) -> str:
        """格式化文件大小"""
        if size_bytes == 0:
            return "0B"
        
        units = ["B", "KB", "MB", "GB", "TB"]
        size = float(size_bytes)
        unit_index = 0
        
        while size >= 1024.0 and unit_index < len(units) - 1:
            size /= 1024.0
            unit_index += 1
        
        return f"{size:.2f}{units[unit_index]}"
    
    def _get_quality_display_name(self, quality: str) -> str:
        """获取音质显示名称"""
        quality_names = {
            'standard': "标准音质",
            'exhigh': "极高音质", 
            'lossless': "无损音质",
            'hires': "Hi-Res音质",
            'sky': "沉浸环绕声",
            'jyeffect': "高清环绕声",
            'jymaster': "超清母带",
            'vivid': "臻音全景声",
            'dolby': "杜比全景声"
        }
        return quality_names.get(quality, f"未知音质({quality})")
    
    def _validate_request_params(self, required_params: Dict[str, Any]) -> Optional[Tuple[Dict[str, Any], int]]:
        """验证请求参数"""
        for param_name, param_value in required_params.items():
            if not param_value:
                return APIResponse.error(f"参数 '{param_name}' 不能为空", 400)
        return None
    
    def _safe_get_request_data(self) -> Dict[str, Any]:
        """安全获取请求数据"""
        try:
            if request.method == 'GET':
                return dict(request.args)
            else:
                # 优先使用JSON数据，然后是表单数据
                json_data = request.get_json(silent=True) or {}
                form_data = dict(request.form)
                # 合并数据，JSON优先
                return {**form_data, **json_data}
        except Exception as e:
            self.logger.error(f"获取请求数据失败: {e}")
            return {}


# 创建Flask应用和服务实例
config = APIConfig()
app = Flask(
    __name__,
    template_folder=str(BASE_DIR / 'templates'),
    static_folder=str(BASE_DIR / 'static'),
)
api_service = MusicAPIService(config)

# ============ 网页访问保护 ============
# 本地直接运行 python backend/main.py 默认关闭；Dockerfile 中设置 WEB_ACCESS_ENABLED=1 默认开启
WEB_ACCESS_ENABLED = os.environ.get('WEB_ACCESS_ENABLED', '').strip().lower() in ('1', 'true', 'yes', 'on')
WEB_ACCESS_PASSWORD = os.environ.get('WEB_ACCESS_PASSWORD', '').strip()
if WEB_ACCESS_PASSWORD:
    WEB_ACCESS_ENABLED = True
if WEB_ACCESS_ENABLED and not WEB_ACCESS_PASSWORD:
    WEB_ACCESS_PASSWORD = 'netease-url'

app.secret_key = os.environ.get('WEB_SECRET_KEY') or secrets.token_hex(32)
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE='Lax',
    PERMANENT_SESSION_LIFETIME=timedelta(days=7),
)


def _safe_next_url(target: Optional[str]) -> str:
    """只允许跳转回站内路径，避免开放重定向"""
    if target and target.startswith('/') and not target.startswith('//') and not target.startswith('/web-login'):
        return target
    return url_for('index')


@app.before_request
def require_web_access():
    """Docker 部署时启用网页访问保护，未通过验证不能访问页面和 API"""
    if not WEB_ACCESS_ENABLED:
        return None
    path = request.path
    if path.startswith('/static/') or path in ('/web-login', '/favicon.ico'):
        return None
    if session.get('web_authenticated'):
        return None
    if path.startswith('/api/') or path == '/health':
        return APIResponse.error('请先完成网页访问验证', 401)
    target = request.full_path.rstrip('?') if request.query_string else path
    return redirect(url_for('web_login', next=target))


@app.route('/web-login', methods=['GET', 'POST'])
def web_login():
    """网页访问保护登录页"""
    if not WEB_ACCESS_ENABLED:
        return redirect(url_for('index'))
    next_url = _safe_next_url(request.values.get('next'))
    if request.method == 'POST':
        password = request.form.get('password', '')
        if password and hmac.compare_digest(password, WEB_ACCESS_PASSWORD):
            session['web_authenticated'] = True
            session.permanent = True
            return redirect(next_url)
        return render_template('web_login.html', error='访问密码不正确，请重新输入', next_url=next_url, app_version=APP_VERSION), 401
    if session.get('web_authenticated'):
        return redirect(next_url)
    return render_template('web_login.html', error='', next_url=next_url, app_version=APP_VERSION)


@app.route('/web-logout', methods=['GET', 'POST'])
def web_logout():
    """退出网页访问保护"""
    session.pop('web_authenticated', None)
    if not WEB_ACCESS_ENABLED:
        return redirect(url_for('index'))
    return redirect(url_for('web_login'))


# ============ 图片缓存 ============

@app.route('/api/image-cache', methods=['GET'])
def image_cache_proxy():
    """头像/封面图片缓存：首次下载写入缓存数据库，后续直接从缓存返回。"""
    url = request.args.get('url', '')
    source = request.args.get('source', 'netease')
    kind = request.args.get('kind', 'cover')
    if not is_allowed_image_url(url):
        return Response(status=404)
    result = get_or_fetch_image(url, source=source, kind=kind)
    if not result:
        return Response(status=404)
    data, content_type, cache_status = result
    max_age = 7 * 24 * 3600 if str(kind).lower() == 'avatar' else 30 * 24 * 3600
    try:
        resp = Response(data, mimetype=content_type)
    except Exception as exc:
        api_service.logger.warning(f"发送缓存图片失败: {exc}")
        return Response(status=404)
    resp.headers['Cache-Control'] = f'public, max-age={max_age}'
    resp.headers['X-Image-Cache'] = cache_status
    return resp


@app.route('/api/cache/stats', methods=['GET'])
def cache_stats_view():
    """查看缓存占用情况（默认 SQLite，配置 MySQL 后显示 MySQL；图片上限默认 1GB）。"""
    return APIResponse.success(cache_stats(), "获取缓存状态成功")


# ============ 歌单批量下载任务 ============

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
                        f"批量下载失败(第{attempt + 1}次): {song_id} {track.get('name', '')} - {last_error}"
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
        api_service.logger.error(f"批量下载任务异常: {e}\n{traceback.format_exc()}")
        with batch_tasks_lock:
            task = batch_tasks.get(task_id)
            if task:
                task['status'] = 'failed'
                task['phase'] = 'failed'
                task['error'] = str(e)
                task['message'] = f"任务失败：{e}"
                task['finished_at'] = time.time()
                task['updated_at'] = task['finished_at']


@app.before_request
def before_request():
    """请求前处理"""
    # 图片缓存请求量大，不逐条记录，避免日志刷屏
    if request.path == '/api/image-cache':
        return
    # 记录请求信息
    api_service.logger.info(
        f"{request.method} {request.path} - IP: {request.remote_addr} - "
        f"User-Agent: {request.headers.get('User-Agent', 'Unknown')}"
    )


@app.after_request
def after_request(response: Response) -> Response:
    """请求后处理 - 设置CORS头"""
    response.headers.add('Access-Control-Allow-Origin', config.cors_origins)
    response.headers.add('Access-Control-Allow-Headers', 'Content-Type,Authorization')
    response.headers.add('Access-Control-Allow-Methods', 'GET,POST,OPTIONS')
    response.headers.add('Access-Control-Max-Age', '3600')

    statuses = getattr(g, 'cache_statuses', None)
    if statuses:
        response.headers['X-Music-Cache'] = ','.join(str(s) for s in statuses)

    # 图片缓存请求不逐条记录响应状态
    if request.path != '/api/image-cache':
        # 记录响应信息
        api_service.logger.info(f"响应状态: {response.status_code}")
    return response


def _is_refresh_request(data: Any = None) -> bool:
    """判断是否请求绕过缓存强制刷新（refresh=1/true/force）。"""
    try:
        # 同时兼容普通 dict、request.args / request.form（MultiDict）以及直接传入的字符串值
        value = data.get('refresh') if hasattr(data, 'get') else data
    except Exception:
        value = None
    return str(value or '').strip().lower() in ('1', 'true', 'yes', 'on', 'force')


def _file_mtime_ns(path: Path) -> int:
    try:
        return int(path.stat().st_mtime_ns)
    except OSError:
        return 0


def _netease_cache_identity() -> str:
    """网易云缓存账号标识：当前生效槽位 + Cookie 文件修改时间，避免串号/换号串缓存。"""
    try:
        status = _get_accounts_status()
        slot = status.get('active_slot')
        if slot:
            return f"{slot}:{_file_mtime_ns(_account_cookie_path(slot))}"
    except Exception:
        pass
    return 'anonymous'


@app.errorhandler(400)
def handle_bad_request(e):
    """处理400错误"""
    return APIResponse.error("请求参数错误", 400)


@app.errorhandler(404)
def handle_not_found(e):
    """处理404错误"""
    return APIResponse.error("请求的资源不存在", 404)


@app.errorhandler(500)
def handle_internal_error(e):
    """处理500错误"""
    api_service.logger.error(f"服务器内部错误: {e}")
    return APIResponse.error("服务器内部错误", 500)


@app.route('/')
def index() -> str:
    """首页路由"""
    return render_template('index.html', web_login_enabled=WEB_ACCESS_ENABLED, app_version=APP_VERSION)


@app.route('/login')
def login_page() -> str:
    """网易云账号登录页"""
    return render_template('login.html', app_version=APP_VERSION)


COOKIE_FILE = BASE_DIR / 'cookie.txt'
ACCOUNTS_DIR = BASE_DIR / 'accounts'
COOKIE_SUB_LEGACY_FILE = ACCOUNTS_DIR / 'cookie_sub.txt'
MAX_SUB_ACCOUNTS = 5
SUB_SLOTS = [f'sub{i}' for i in range(1, MAX_SUB_ACCOUNTS + 1)]
ACCOUNT_SLOTS: Dict[str, Dict[str, Any]] = {
    'main': {'label': '主账号', 'path': COOKIE_FILE, 'relative_path': 'cookie.txt'},
}
for _sub_index in range(1, MAX_SUB_ACCOUNTS + 1):
    _sub_key = f'sub{_sub_index}'
    ACCOUNT_SLOTS[_sub_key] = {
        'label': f'子账号{_sub_index}',
        'path': ACCOUNTS_DIR / f'cookie_sub_{_sub_index}.txt',
        'relative_path': f'accounts/cookie_sub_{_sub_index}.txt',
    }
ACCOUNT_SLOT_ORDER = ['main'] + SUB_SLOTS


def _migrate_legacy_sub_cookie() -> None:
    """把旧版单子账号 accounts/cookie_sub.txt 迁移为子账号1（保留旧文件不删除）"""
    try:
        if not COOKIE_SUB_LEGACY_FILE.exists():
            return
        legacy_cookies = load_cookies(str(COOKIE_SUB_LEGACY_FILE))
        if not legacy_cookies.get('MUSIC_U'):
            return
        target = ACCOUNT_SLOTS['sub1']['path']
        existing_cookies = load_cookies(str(target)) if target.exists() else {}
        if not existing_cookies.get('MUSIC_U'):
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(COOKIE_SUB_LEGACY_FILE.read_text(encoding='utf-8'), encoding='utf-8')
    except Exception as _e:
        logger.warning(f"迁移旧子账号 Cookie 失败: {_e}")


_migrate_legacy_sub_cookie()

ACCOUNT_CACHE_TTL = 300
account_status_cache: Dict[str, Dict[str, Any]] = {}
account_status_lock = threading.Lock()
cookie_write_lock = threading.Lock()
sms_send_lock = threading.Lock()
sms_send_times: Dict[str, float] = {}
SMS_COOLDOWN_SECONDS = 60


def _normalize_slot(slot: Any) -> str:
    """规范化账号槽位：main（主账号）或 sub1 ~ sub5（子账号）"""
    value = str(slot or 'main').strip().lower()
    if value == 'sub':
        value = 'sub1'
    return value if value in ACCOUNT_SLOTS else 'main'


def _slot_label(slot: Any) -> str:
    return ACCOUNT_SLOTS[_normalize_slot(slot)]['label']


def _slot_relpath(slot: Any) -> str:
    return ACCOUNT_SLOTS[_normalize_slot(slot)]['relative_path']


def _account_cookie_path(slot: Any) -> Path:
    return ACCOUNT_SLOTS[_normalize_slot(slot)]['path']


def _load_account_cookies(slot: Any) -> Dict[str, str]:
    return load_cookies(str(_account_cookie_path(slot)))


def _invalidate_account_status(slot: Optional[str] = None) -> None:
    with account_status_lock:
        if slot is None:
            account_status_cache.clear()
        else:
            account_status_cache.pop(_normalize_slot(slot), None)


def _get_account_status(slot: Any, refresh: bool = False) -> Dict[str, Any]:
    """读取单个账号槽位的 Cookie、昵称和 VIP 状态（带短缓存）"""
    slot = _normalize_slot(slot)
    meta = ACCOUNT_SLOTS[slot]
    path: Path = meta['path']
    cookies = _load_account_cookies(slot)
    has_cookie = bool(cookies.get('MUSIC_U'))
    exists = path.exists()
    mtime = 0.0
    updated_at = None
    if exists:
        try:
            stat = path.stat()
            mtime = stat.st_mtime
            updated_at = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(mtime))
        except OSError:
            pass

    base: Dict[str, Any] = {
        'slot': slot,
        'label': meta['label'],
        'cookie_file': meta['relative_path'],
        'has_cookie': has_cookie,
        'logged_in': False,
        'account_valid': None,
        'nickname': '',
        'userId': '',
        'is_vip': None,
        'vip_type': 0,
        'vip_expire_ts': None,
        'vip_expire_at': None,
        'vip_expire_status': None,
        'vip_days_left': 0,
        'vip_days_expired': 0,
        'vip_expire_text': '',
        'updated_at': updated_at,
        'file_exists': exists,
    }
    if not has_cookie:
        base.update({'account_valid': False, 'is_vip': False})
        return base

    now = time.time()
    if not refresh:
        with account_status_lock:
            cached = account_status_cache.get(slot)
        if cached and cached.get('mtime') == mtime and now - cached.get('time', 0) < cached.get('ttl', ACCOUNT_CACHE_TTL):
            data = dict(cached['data'])
            data['updated_at'] = updated_at
            data['file_exists'] = exists
            data['has_cookie'] = has_cookie
            return data

    info = fetch_account_info(cookies)
    account_valid = info.get('account_valid')
    is_vip = info.get('is_vip')
    logged_in = bool(has_cookie and account_valid is not False)
    if account_valid is False:
        is_vip = False

    data = dict(base)
    data.update({
        'logged_in': logged_in,
        'account_valid': account_valid,
        'nickname': info.get('nickname', ''),
        'userId': info.get('userId', ''),
        'is_vip': is_vip,
        'vip_type': info.get('vip_type', 0),
        'vip_expire_ts': info.get('vip_expire_ts'),
        'vip_expire_at': info.get('vip_expire_at'),
        'vip_expire_status': info.get('vip_expire_status'),
        'vip_days_left': info.get('vip_days_left', 0),
        'vip_days_expired': info.get('vip_days_expired', 0),
        'vip_expire_text': info.get('vip_expire_text', ''),
    })
    ttl = ACCOUNT_CACHE_TTL if not info.get('error') else 30
    with account_status_lock:
        account_status_cache[slot] = {'time': now, 'mtime': mtime, 'ttl': ttl, 'data': dict(data)}
    return data


def _select_active_account(accounts: Dict[str, Dict[str, Any]]) -> Tuple[Optional[str], str]:
    """选择当前生效账号：主账号有 VIP 用主账号，否则任选有 VIP 的子账号，都没有则优先主账号。"""
    main = accounts.get('main') or {}
    main_logged = bool(main.get('logged_in'))
    main_vip = main.get('is_vip') is True

    if main_logged and main_vip:
        return 'main', 'main_vip'

    sub_vip_slot = next(
        (s for s in SUB_SLOTS if accounts.get(s, {}).get('logged_in') and accounts[s].get('is_vip') is True),
        None,
    )
    if sub_vip_slot and (not main_logged or main.get('is_vip') is False):
        return sub_vip_slot, 'sub_vip_fallback' if main_logged else 'sub_vip'

    if main_logged:
        sub_logged = any(accounts.get(s, {}).get('logged_in') for s in SUB_SLOTS)
        if sub_logged and main.get('is_vip') is False:
            return 'main', 'both_no_vip'
        return 'main', 'main'

    first_sub_logged = next((s for s in SUB_SLOTS if accounts.get(s, {}).get('logged_in')), None)
    if first_sub_logged:
        return first_sub_logged, 'sub'
    return None, 'none'


def _get_accounts_status(refresh: bool = False) -> Dict[str, Any]:
    accounts = {slot: _get_account_status(slot, refresh) for slot in ACCOUNT_SLOT_ORDER}
    active_slot, active_reason = _select_active_account(accounts)
    for slot in accounts:
        accounts[slot]['effective'] = slot == active_slot
    any_vip = any(a.get('logged_in') and a.get('is_vip') is True for a in accounts.values())
    sub_count = sum(1 for s in SUB_SLOTS if accounts[s].get('has_cookie'))
    return {
        'logged_in': bool(active_slot),
        'active_slot': active_slot,
        'active_label': ACCOUNT_SLOTS[active_slot]['label'] if active_slot else '',
        'active_reason': active_reason,
        'any_vip': any_vip,
        'both_no_vip': active_reason == 'both_no_vip',
        'max_sub_accounts': MAX_SUB_ACCOUNTS,
        'sub_count': sub_count,
        'can_add_sub': sub_count < MAX_SUB_ACCOUNTS,
        'accounts': accounts,
    }


def _clear_account_cookies(slot: Any) -> None:
    path = _account_cookie_path(slot)
    with cookie_write_lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("", encoding="utf-8")
    _invalidate_account_status(_normalize_slot(slot))


def _save_cookies_to_file(cookies: Dict[str, str], slot: Any = 'main') -> None:
    """把 Cookie 字典整理后写入当前账号对应的 Cookie 文件"""
    slot = _normalize_slot(slot)
    parts = []
    seen = set()
    for name in ('MUSIC_U', '__csrf', 'NMTID', 'MUSIC_A'):
        value = str(cookies.get(name, '')).strip()
        if value:
            parts.append(f"{name}={value}")
            seen.add(name)
    for name, value in cookies.items():
        name = str(name).strip()
        value = str(value).strip()
        if not name or not value or name in seen or name in ('os', 'appver'):
            continue
        parts.append(f"{name}={value}")
        seen.add(name)
    if 'os' not in cookies:
        parts.append('os=pc')
    if 'appver' not in cookies:
        parts.append('appver=8.9.75')
    cookie_text = '; '.join(parts) + ';'
    path = _account_cookie_path(slot)
    with cookie_write_lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(cookie_text + '\n', encoding='utf-8')
    _invalidate_account_status(slot)


def _make_qr_svg_data_uri(content: str) -> str:
    """生成二维码 SVG 的 data URI"""
    import qrcode
    import qrcode.image.svg

    qr = qrcode.QRCode(
        image_factory=qrcode.image.svg.SvgPathImage,
        box_size=10,
        border=2,
    )
    qr.add_data(content)
    qr.make(fit=True)
    img = qr.make_image()
    buf = io.BytesIO()
    img.save(buf)
    encoded = base64.b64encode(buf.getvalue()).decode('ascii')
    return f'data:image/svg+xml;base64,{encoded}'


@app.route('/api/login/status', methods=['GET'])
def login_status():
    """查询当前账号登录状态（兼容旧接口）"""
    try:
        data = _get_accounts_status(refresh=False)
        main = data['accounts']['main']
        cookies = _load_account_cookies('main')
        info = {
            'logged_in': data['logged_in'],
            'active_slot': data['active_slot'],
            'active_label': data['active_label'],
            'active_reason': data['active_reason'],
            'any_vip': data['any_vip'],
            'accounts': data['accounts'],
            'cookie_count': len(cookies),
            'cookie_file': COOKIE_FILE.name,
            'file_exists': COOKIE_FILE.exists(),
            'updated_at': main.get('updated_at'),
        }
        return APIResponse.success(info)
    except Exception as e:
        api_service.logger.error(f"获取登录状态异常: {e}")
        return APIResponse.error(f"获取登录状态失败: {str(e)}", 500)


@app.route('/api/accounts/status', methods=['GET'])
def accounts_status():
    """查询主账号、子账号登录状态与 VIP 状态"""
    try:
        refresh = str(request.args.get('refresh', '')).strip().lower() in ('1', 'true', 'yes', 'on')
        data = _get_accounts_status(refresh=refresh)
        return APIResponse.success(data)
    except Exception as e:
        api_service.logger.error(f"获取账号状态异常: {e}")
        return APIResponse.error(f"获取账号状态失败: {str(e)}", 500)


@app.route('/api/login/qr', methods=['GET', 'POST'])
def login_qr_create():
    """生成网易云音乐扫码登录二维码"""
    try:
        manager = QRLoginManager()
        key = manager.generate_qr_key()
        if not key:
            return APIResponse.error("生成二维码失败，请稍后重试", 500)
        qr_image = _make_qr_svg_data_uri(f'https://music.163.com/login?codekey={key}')
        return APIResponse.success({
            'key': key,
            'qr_image': qr_image,
            'expires_in': 180,
        }, "二维码生成成功")
    except Exception as e:
        api_service.logger.error(f"生成登录二维码异常: {e}")
        return APIResponse.error("生成二维码失败，请检查网络后重试", 502)


@app.route('/api/login/qr/status', methods=['GET'])
def login_qr_check():
    """轮询扫码状态，登录成功后按 slot 将 Cookie 写入主账号或子账号文件"""
    key = request.args.get('key', '').strip()
    slot = _normalize_slot(request.args.get('slot'))
    if not key:
        return APIResponse.error("缺少 key 参数", 400)
    try:
        manager = QRLoginManager()
        code, cookies = manager.check_qr_login(key)

        if code == 803:
            music_u = (cookies or {}).get('MUSIC_U')
            if not music_u:
                return APIResponse.error("登录成功但未获取到 MUSIC_U", 500)
            _save_cookies_to_file({'MUSIC_U': music_u}, slot=slot)
            return APIResponse.success({
                'status': 'success',
                'logged_in': True,
                'slot': slot,
                'slot_label': _slot_label(slot),
                'cookie_file': _slot_relpath(slot),
                'message': f'登录成功，{_slot_label(slot)} Cookie 已写入 {_slot_relpath(slot)}',
            }, "登录成功")
        if code == 800:
            return APIResponse.success({'status': 'expired', 'logged_in': False})
        if code == 801:
            return APIResponse.success({'status': 'waiting', 'logged_in': False})
        if code == 802:
            return APIResponse.success({'status': 'scanned', 'logged_in': False})
        return APIResponse.success({'status': 'error', 'code': code, 'logged_in': False})
    except Exception as e:
        api_service.logger.error(f"检查扫码状态异常: {e}")
        return APIResponse.error("检查扫码状态失败，请稍后重试", 502)


@app.route('/api/login/cookie', methods=['POST'])
def login_cookie_import():
    """手动导入 Cookie 并按 slot 写入主账号或子账号文件"""
    try:
        data = request.get_json(silent=True) or request.form.to_dict() or {}
        slot = _normalize_slot(data.get('slot'))
        raw = str(data.get('cookie', '')).strip()
        mode = str(data.get('mode', 'auto')).strip().lower()
        raw = re.sub(r'^\s*cookie\s*:\s*', '', raw, flags=re.I).strip()
        if not raw:
            return APIResponse.error("Cookie 内容不能为空", 400)

        if mode == 'music_u' or (mode == 'auto' and '=' not in raw):
            cookies = {'MUSIC_U': raw.strip().strip('"\'')}
        else:
            cookies = parse_cookie_string(raw)

        cleaned: Dict[str, str] = {}
        for key, value in cookies.items():
            key = str(key).strip()
            value = str(value).strip().strip('"\'')
            if key and value and '\n' not in value and '\r' not in value:
                cleaned[key] = value

        if not cleaned.get('MUSIC_U'):
            return APIResponse.error("未识别到 MUSIC_U，请粘贴完整 Cookie 或仅粘贴 MUSIC_U 的值", 400)

        _save_cookies_to_file(cleaned, slot=slot)
        return APIResponse.success({
            'logged_in': True,
            'slot': slot,
            'slot_label': _slot_label(slot),
            'cookie_file': _slot_relpath(slot),
            'cookie_count': len(cleaned) + 2,
            'message': f'Cookie 已保存到{_slot_label(slot)}（{_slot_relpath(slot)}）',
        }, "Cookie 导入成功")
    except Exception as e:
        api_service.logger.error(f"导入 Cookie 异常: {e}")
        return APIResponse.error("导入 Cookie 失败，请检查内容格式", 500)


@app.route('/api/login/captcha/sent', methods=['POST'])
def login_captcha_sent():
    """发送手机登录验证码"""
    data = request.get_json(silent=True) or request.form.to_dict() or {}
    phone = re.sub(r'\D', '', str(data.get('phone', '')))
    country = re.sub(r'\D', '', str(data.get('countrycode', '86'))) or '86'
    if not re.fullmatch(r'\d{6,15}', phone):
        return APIResponse.error("请输入正确的手机号", 400)

    now = time.time()
    rate_key = f"{country}:{phone}"
    with sms_send_lock:
        last = sms_send_times.get(rate_key, 0)
        if now - last < SMS_COOLDOWN_SECONDS:
            wait = int(SMS_COOLDOWN_SECONDS - (now - last)) + 1
            return APIResponse.error(f"发送太频繁，请 {wait} 秒后再试", 429)
        sms_send_times[rate_key] = now

    try:
        manager = SMSLoginManager()
        manager.send_captcha(phone, country)
        return APIResponse.success({
            'phone': phone,
            'countrycode': country,
            'cooldown': SMS_COOLDOWN_SECONDS,
        }, "验证码已发送")
    except APIException as e:
        with sms_send_lock:
            sms_send_times.pop(rate_key, None)
        api_service.logger.warning(f"发送验证码失败: {e}")
        return APIResponse.error(str(e), 400)
    except Exception as e:
        with sms_send_lock:
            sms_send_times.pop(rate_key, None)
        api_service.logger.error(f"发送验证码异常: {e}")
        return APIResponse.error("发送验证码失败，请稍后重试", 502)


@app.route('/api/login/cellphone', methods=['POST'])
def login_cellphone():
    """手机号 + 短信验证码登录，成功后按 slot 写入主账号或子账号"""
    data = request.get_json(silent=True) or request.form.to_dict() or {}
    slot = _normalize_slot(data.get('slot'))
    phone = re.sub(r'\D', '', str(data.get('phone', '')))
    country = re.sub(r'\D', '', str(data.get('countrycode', '86'))) or '86'
    captcha = re.sub(r'\D', '', str(data.get('captcha', '')))
    if not re.fullmatch(r'\d{6,15}', phone):
        return APIResponse.error("请输入正确的手机号", 400)
    if not re.fullmatch(r'\d{4,8}', captcha):
        return APIResponse.error("请输入正确的验证码", 400)

    try:
        manager = SMSLoginManager()
        info = manager.login_with_captcha(phone, captcha, country)
        _save_cookies_to_file(info['cookies'], slot=slot)
        with sms_send_lock:
            sms_send_times.pop(f"{country}:{phone}", None)
        return APIResponse.success({
            'logged_in': True,
            'slot': slot,
            'slot_label': _slot_label(slot),
            'cookie_file': _slot_relpath(slot),
            'nickname': info.get('nickname', ''),
            'userId': info.get('userId', ''),
            'message': f'登录成功，{_slot_label(slot)} Cookie 已写入 {_slot_relpath(slot)}',
        }, "登录成功")
    except APIException as e:
        api_service.logger.warning(f"手机验证码登录失败: {e}")
        return APIResponse.error(str(e), 400)
    except Exception as e:
        api_service.logger.error(f"手机验证码登录异常: {e}")
        return APIResponse.error("登录失败，请稍后重试", 502)


@app.route('/api/login/logout', methods=['POST'])
def login_logout():
    """清除指定账号（默认主账号）的登录 Cookie"""
    try:
        data = request.get_json(silent=True) or request.form.to_dict() or {}
        slot = _normalize_slot(data.get('slot'))
        _clear_account_cookies(slot)
        return APIResponse.success({
            'logged_in': False,
            'slot': slot,
            'slot_label': _slot_label(slot),
            'message': f'已清除{_slot_label(slot)} Cookie',
        }, f"已清除{_slot_label(slot)} Cookie")
    except Exception as e:
        api_service.logger.error(f"清除 Cookie 异常: {e}")
        return APIResponse.error(f"清除 Cookie 失败: {str(e)}", 500)


@app.route('/health', methods=['GET'])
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
        api_service.logger.error(f"健康检查失败: {e}")
        return APIResponse.error(f"健康检查失败: {str(e)}", 500)


@app.route('/song', methods=['GET', 'POST'])
@app.route('/Song_V1', methods=['GET', 'POST'])  # 向后兼容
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
        api_service.logger.error(f"API调用失败: {e}")
        return APIResponse.error(f"API调用失败: {str(e)}", 500)
    except Exception as e:
        api_service.logger.error(f"获取歌曲信息异常: {e}\n{traceback.format_exc()}")
        return APIResponse.error(f"服务器错误: {str(e)}", 500)


@app.route('/search', methods=['GET', 'POST'])
@app.route('/Search', methods=['GET', 'POST'])  # 向后兼容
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
        api_service.logger.error(f"搜索音乐异常: {e}\n{traceback.format_exc()}")
        return APIResponse.error(f"搜索失败: {str(e)}", 500)


@app.route('/playlist', methods=['GET', 'POST'])
@app.route('/Playlist', methods=['GET', 'POST'])  # 向后兼容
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
        api_service.logger.error(f"获取歌单异常: {e}\n{traceback.format_exc()}")
        return APIResponse.error(f"获取歌单失败: {str(e)}", 500)


@app.route('/playlist/download', methods=['POST'])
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
        api_service.logger.error(f"创建歌单批量下载任务失败: {e}\n{traceback.format_exc()}")
        return APIResponse.error(f"创建批量下载任务失败: {str(e)}", 500)


@app.route('/playlist/download/status', methods=['GET'])
def get_playlist_download_status():
    """查询歌单批量下载任务进度"""
    task_id = request.args.get('task_id')
    if not task_id:
        return APIResponse.error("缺少 task_id 参数", 400)
    task = _get_task(task_id)
    if not task:
        return APIResponse.error("任务不存在", 404)
    return APIResponse.success(task, "获取任务进度成功")


@app.route('/playlist/download/cancel', methods=['POST'])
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


@app.route('/api/netease/my/playlists', methods=['GET'])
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
            resp = requests.get(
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
        api_service.logger.error(f"获取网易云我的歌单失败: {e}\n{traceback.format_exc()}")
        return APIResponse.error(f"获取网易云我的歌单失败: {e}", 502)

@app.route('/album', methods=['GET', 'POST'])
@app.route('/Album', methods=['GET', 'POST'])  # 向后兼容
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
        api_service.logger.error(f"获取专辑异常: {e}\n{traceback.format_exc()}")
        return APIResponse.error(f"获取专辑失败: {str(e)}", 500)


@app.route('/download', methods=['GET', 'POST'])
@app.route('/Download', methods=['GET', 'POST'])  # 向后兼容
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
        
        # 生成安全文件名
        safe_name = f"{music_info['name']} [{quality}]"
        safe_name = ''.join(c for c in safe_name if c not in r'<>:"/\|?*')
        filename = f"{safe_name}.{music_info['file_type']}"
        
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
                api_service.logger.error(f"下载异常: {e}")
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
                api_service.logger.error(f"发送文件失败: {e}")
                return APIResponse.error(f"文件发送失败: {str(e)}", 500)
            
    except Exception as e:
        api_service.logger.error(f"下载音乐异常: {e}\n{traceback.format_exc()}")
        return APIResponse.error(f"下载异常: {str(e)}", 500)


@app.route('/api/info', methods=['GET'])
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
        api_service.logger.error(f"获取API信息异常: {e}")
        return APIResponse.error(f"获取API信息失败: {str(e)}", 500)


def start_api_server():
    """启动API服务器"""
    try:
        print("\n" + "="*60)
        print("🚀 网易云音乐API服务启动中...")
        print("="*60)
        print(f"📡 服务地址: http://{config.host}:{config.port}")
        print(f"📁 下载目录: {api_service.downloads_path.absolute()}")
        cache_info = get_cache_backend_info()
        cache_desc = (
            f"MySQL ({cache_info['mysql']['host']}:{cache_info['mysql']['port']}/{cache_info['mysql']['database']})"
            if cache_info.get('backend') == 'mysql'
            else f"SQLite ({cache_info.get('sqlite_path', '')})"
        )
        print(f"🗄️ 缓存后端: {cache_desc}")
        if cache_info.get('fallback_from_mysql'):
            print(f"⚠️ MySQL 连接失败已回退 SQLite: {cache_info.get('mysql_fallback_reason', '')}")
        print(f"📋 日志级别: {config.log_level}")
        print("\n📚 API端点:")
        print(f"  ├─ GET  /health        - 健康检查")
        print(f"  ├─ POST /song          - 获取歌曲信息")
        print(f"  ├─ POST /search        - 搜索音乐")
        print(f"  ├─ POST /playlist      - 获取歌单详情")
        print(f"  ├─ POST /album         - 获取专辑详情")
        print(f"  ├─ POST /download      - 下载音乐")
        print(f"  └─ GET  /api/info      - API信息")
        print("\n🎵 支持的音质:")
        print(f"  standard, exhigh, lossless, hires, sky, jyeffect, jymaster, vivid, dolby")
        print("="*60)
        print(f"⏰ 启动时间: {time.strftime('%Y-%m-%d %H:%M:%S')}")
        print("🌟 服务已就绪，等待请求...\n")

        # 启动后台缓存过期/超量定时清理线程
        start_cache_cleanup()

        # 启动Flask应用
        app.run(
            host=config.host,
            port=config.port,
            debug=config.debug,
            threaded=True
        )
        
    except KeyboardInterrupt:
        print("\n\n👋 服务已停止")
    except Exception as e:
        api_service.logger.error(f"启动服务失败: {e}")
        print(f"❌ 启动失败: {e}")
        sys.exit(1)


if __name__ == '__main__':
    start_api_server()

