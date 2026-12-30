"""应用共享状态、服务实例与账号/缓存辅助函数。

Blueprint 和 main.py 都从这里导入配置、APIResponse、api_service 与账号辅助函数。
"""

from __future__ import annotations

import base64
import io
import logging
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from flask import request, url_for

# 项目根目录（backend 的上一级），保证从任意工作目录运行时路径一致
BASE_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from music_api import (  # noqa: E402
    NeteaseAPI,
    load_cookies,
    fetch_account_info,
    get_api_session,
)
from music_downloader import MusicDownloader  # noqa: E402


def _read_app_version() -> str:
    """从根目录 VERSION 读取唯一版本号，缺失或为空时回退为 unknown。"""
    try:
        version = (BASE_DIR / 'VERSION').read_text(encoding='utf-8').strip()
        if version:
            return version
        logging.getLogger(__name__).warning('VERSION 文件为空，版本号回退为 unknown')
    except OSError as exc:
        logging.getLogger(__name__).warning('读取 VERSION 失败，版本号回退为 unknown: %s', exc)
    return 'unknown'
APP_VERSION = _read_app_version()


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
                logger.warning(f"无法创建日志文件: {e}", exc_info=True)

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
            self.logger.exception(f"读取账号 Cookie 异常: {e}")
            try:
                return load_cookies(str(ACCOUNT_SLOTS['main']['path']))
            except Exception as fallback_exc:
                self.logger.exception(f"回退读取主账号 Cookie 失败: {fallback_exc}")
                return {}

    def _extract_music_id(self, id_or_url: str) -> str:
        """提取音乐ID"""
        try:
            # 处理短链接
            if '163cn.tv' in id_or_url:
                with get_api_session().get(id_or_url, allow_redirects=False, timeout=10) as response:
                    id_or_url = response.headers.get('Location', id_or_url)

            # 处理网易云链接
            if 'music.163.com' in id_or_url:
                index = id_or_url.find('id=') + 3
                if index > 2:
                    return id_or_url[index:].split('&')[0]

            # 直接返回ID
            return str(id_or_url).strip()

        except Exception as e:
            self.logger.exception(f"提取音乐ID失败: {e}")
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
            self.logger.exception(f"获取请求数据失败: {e}")
            return {}


# 创建共享配置和服务实例
config = APIConfig()
api_service = MusicAPIService(config)


# ============ 网页访问保护 ============
# 本地直接运行 python backend/main.py 默认关闭；Dockerfile 中设置 WEB_ACCESS_ENABLED=1 默认开启
WEB_ACCESS_ENABLED = os.environ.get('WEB_ACCESS_ENABLED', '').strip().lower() in ('1', 'true', 'yes', 'on')
WEB_ACCESS_PASSWORD = os.environ.get('WEB_ACCESS_PASSWORD', '').strip()
if WEB_ACCESS_PASSWORD:
    WEB_ACCESS_ENABLED = True
if WEB_ACCESS_ENABLED and not WEB_ACCESS_PASSWORD:
    WEB_ACCESS_PASSWORD = 'netease-url'


def _safe_next_url(target: Optional[str]) -> str:
    """只允许跳转回站内路径，避免开放重定向"""
    if target and target.startswith('/') and not target.startswith('//') and not target.startswith('/web-login'):
        return target
    return url_for('pages.index')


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
        api_service.logger.exception(f"迁移旧子账号 Cookie 失败: {_e}")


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


def _is_refresh_request(data: Any = None) -> bool:
    """判断是否请求绕过缓存强制刷新（refresh=1/true/force）。"""
    try:
        # 同时兼容普通 dict、request.args / request.form（MultiDict）以及直接传入的字符串值
        value = data.get('refresh') if hasattr(data, 'get') else data
    except Exception as exc:
        logging.getLogger('music_api').debug('解析 refresh 参数失败: %s', exc, exc_info=True)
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
    except Exception as exc:
        logging.getLogger('music_api').warning('读取缓存账号标识失败，回退 anonymous: %s', exc, exc_info=True)
    return 'anonymous'
