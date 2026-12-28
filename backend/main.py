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
import traceback
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Dict, Any, Optional, Tuple
from urllib.parse import quote
from flask import Flask, request, send_file, render_template, Response, session, redirect, url_for

# 项目根目录（backend 的上一级），保证从任意工作目录运行时路径一致
BASE_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

try:
    from music_api import (
        NeteaseAPI, APIException, QualityLevel,
        url_v1, name_v1, lyric_v1, search_music,
        playlist_detail, album_detail,
        load_cookies, parse_cookie_string, QRLoginManager, SMSLoginManager,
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
        self.downloader = MusicDownloader()

        # 创建下载目录
        self.downloads_path = Path(config.downloads_dir)
        self.downloads_path.mkdir(exist_ok=True)

        self.logger.info(f"音乐API服务初始化完成，下载目录: {self.downloads_path.absolute()}")
    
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
        """直接从 cookie.txt 读取并解析为 dict"""
        try:
            cookies = load_cookies()
            if not cookies:
                self.logger.warning("cookie.txt 为空或不存在，部分接口（VIP 音质）将不可用")
            return cookies
        except Exception as e:
            self.logger.error(f"读取 cookie.txt 异常: {e}")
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
        return render_template('web_login.html', error='访问密码不正确，请重新输入', next_url=next_url), 401
    if session.get('web_authenticated'):
        return redirect(next_url)
    return render_template('web_login.html', error='', next_url=next_url)


@app.route('/web-logout', methods=['GET', 'POST'])
def web_logout():
    """退出网页访问保护"""
    session.pop('web_authenticated', None)
    if not WEB_ACCESS_ENABLED:
        return redirect(url_for('index'))
    return redirect(url_for('web_login'))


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
        detail = playlist_detail(playlist_id, cookies)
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
                    result = api_service.downloader.download_music_file(int(song_id), quality)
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
    
    # 记录响应信息
    api_service.logger.info(f"响应状态: {response.status_code}")
    return response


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
    return render_template('index.html', web_login_enabled=WEB_ACCESS_ENABLED)


@app.route('/login')
def login_page() -> str:
    """网易云账号登录页"""
    return render_template('login.html')


COOKIE_FILE = BASE_DIR / 'cookie.txt'
cookie_write_lock = threading.Lock()
sms_send_lock = threading.Lock()
sms_send_times: Dict[str, float] = {}
SMS_COOLDOWN_SECONDS = 60


def _save_cookies_to_file(cookies: Dict[str, str]) -> None:
    """把 Cookie 字典整理后写入 cookie.txt"""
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
    with cookie_write_lock:
        COOKIE_FILE.write_text(cookie_text + '\n', encoding='utf-8')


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
    """查询当前 Cookie 登录状态"""
    try:
        cookies = load_cookies(str(COOKIE_FILE))
        exists = COOKIE_FILE.exists()
        updated_at = None
        if exists:
            try:
                updated_at = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(COOKIE_FILE.stat().st_mtime))
            except OSError:
                updated_at = None
        info = {
            'logged_in': 'MUSIC_U' in cookies,
            'cookie_count': len(cookies),
            'cookie_file': COOKIE_FILE.name,
            'file_exists': exists,
            'updated_at': updated_at,
        }
        return APIResponse.success(info)
    except Exception as e:
        api_service.logger.error(f"获取登录状态异常: {e}")
        return APIResponse.error(f"获取登录状态失败: {str(e)}", 500)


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
    """轮询扫码状态，登录成功后将 Cookie 写入 cookie.txt"""
    key = request.args.get('key', '').strip()
    if not key:
        return APIResponse.error("缺少 key 参数", 400)
    try:
        manager = QRLoginManager()
        code, cookies = manager.check_qr_login(key)

        if code == 803:
            music_u = (cookies or {}).get('MUSIC_U')
            if not music_u:
                return APIResponse.error("登录成功但未获取到 MUSIC_U", 500)
            _save_cookies_to_file({'MUSIC_U': music_u})
            return APIResponse.success({
                'status': 'success',
                'logged_in': True,
                'message': '登录成功，Cookie 已写入 cookie.txt',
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
    """手动导入 Cookie 并写入 cookie.txt"""
    try:
        data = request.get_json(silent=True) or request.form.to_dict() or {}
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

        _save_cookies_to_file(cleaned)
        return APIResponse.success({
            'logged_in': True,
            'cookie_count': len(cleaned) + 2,
            'message': 'Cookie 已保存到 cookie.txt',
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
    """手机号 + 短信验证码登录，成功后自动写入 cookie.txt"""
    data = request.get_json(silent=True) or request.form.to_dict() or {}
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
        _save_cookies_to_file(info['cookies'])
        with sms_send_lock:
            sms_send_times.pop(f"{country}:{phone}", None)
        return APIResponse.success({
            'logged_in': True,
            'nickname': info.get('nickname', ''),
            'userId': info.get('userId', ''),
            'message': '登录成功，Cookie 已写入 cookie.txt',
        }, "登录成功")
    except APIException as e:
        api_service.logger.warning(f"手机验证码登录失败: {e}")
        return APIResponse.error(str(e), 400)
    except Exception as e:
        api_service.logger.error(f"手机验证码登录异常: {e}")
        return APIResponse.error("登录失败，请稍后重试", 502)


@app.route('/api/login/logout', methods=['POST'])
def login_logout():
    """清除 cookie.txt 中的登录 Cookie"""
    try:
        with cookie_write_lock:
            COOKIE_FILE.write_text("", encoding="utf-8")
        return APIResponse.success({'logged_in': False}, "已清除 Cookie")
    except Exception as e:
        api_service.logger.error(f"清除 Cookie 异常: {e}")
        return APIResponse.error(f"清除 Cookie 失败: {str(e)}", 500)


@app.route('/health', methods=['GET'])
def health_check():
    """健康检查API"""
    try:
        # 检查 Cookie 状态：直接读 cookie.txt
        cookies = load_cookies()
        cookie_status = 'valid' if cookies else 'invalid'

        health_info = {
            'service': 'running',
            'timestamp': int(time.time()) if 'time' in sys.modules else None,
            'cookie_status': cookie_status,
            'cookie_count': len(cookies),
            'downloads_dir': str(api_service.downloads_path.absolute()),
            'version': '2.0.0'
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
        
        # 根据类型获取不同信息
        if info_type == 'url':
            result = url_v1(music_id, level, cookies)
            if result and result.get('data') and len(result['data']) > 0:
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
            else:
                return APIResponse.error("获取音乐URL失败，可能是版权限制或音质不支持", 404)
        
        elif info_type == 'name':
            result = name_v1(music_id)
            return APIResponse.success(result, "获取歌曲信息成功")
        
        elif info_type == 'lyric':
            result = lyric_v1(music_id, cookies)
            return APIResponse.success(result, "获取歌词成功")
        
        elif info_type == 'json':
            # 获取完整的歌曲信息（用于前端解析）
            song_info = name_v1(music_id)
            url_info = url_v1(music_id, level, cookies)
            lyric_info = lyric_v1(music_id, cookies)
            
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
            
            return APIResponse.success(response_data, "获取歌曲信息成功")
            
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
        result = search_music(keyword, cookies, limit)
        
        # search_music返回的是歌曲列表，需要包装成前端期望的格式
        if result:
            for song in result:
                # 添加艺术家字符串（如果需要）
                if 'artists' in song:
                    song['artist_string'] = song['artists']
        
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
        result = playlist_detail(playlist_id, cookies)
        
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
                'downloads_dir': str(api_service.downloads_path.absolute()),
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
        result = album_detail(album_id, cookies)
        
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
        
        # 获取音乐基本信息
        song_info = name_v1(music_id)
        if not song_info or 'songs' not in song_info or not song_info['songs']:
            return APIResponse.error("未找到音乐信息", 404)
        
        # 获取音乐下载链接
        url_info = url_v1(music_id, quality, cookies)
        if not url_info or 'data' not in url_info or not url_info['data'] or not url_info['data'][0].get('url'):
            return APIResponse.error("无法获取音乐下载链接，可能是版权限制或音质不支持", 404)
        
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
        
        file_path = api_service.downloads_path / filename
        
        # 检查文件是否已存在
        if file_path.exists():
            api_service.logger.info(f"文件已存在: {filename}")
        else:
            # 使用优化后的下载器下载
            try:
                download_result = api_service.downloader.download_music_file(
                    music_id, quality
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
            'version': '2.0.0',
            'description': '提供网易云音乐相关API服务',
            'endpoints': {
                '/health': 'GET - 健康检查',
                '/song': 'GET/POST - 获取歌曲信息',
                '/search': 'GET/POST - 搜索音乐',
                '/playlist': 'GET/POST - 获取歌单详情',
                '/album': 'GET/POST - 获取专辑详情',
                '/download': 'GET/POST - 下载音乐',
                '/api/login/status': 'GET - 查询 Cookie 登录状态',
                '/api/login/qr': 'GET/POST - 生成扫码登录二维码',
                '/api/login/qr/status': 'GET - 轮询扫码状态并保存 Cookie',
                '/api/login/cookie': 'POST - 手动导入 Cookie 并写入 cookie.txt',
                '/api/login/captcha/sent': 'POST - 发送手机登录验证码',
                '/api/login/cellphone': 'POST - 手机号验证码登录并写入 cookie.txt',
                '/api/info': 'GET - API信息'
            },
            'supported_qualities': [
                'standard', 'exhigh', 'lossless', 
                'hires', 'sky', 'jyeffect', 'jymaster', 'vivid', 'dolby'
            ],
            'config': {
                'downloads_dir': str(api_service.downloads_path.absolute()),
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

