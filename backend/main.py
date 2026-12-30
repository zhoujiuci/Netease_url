"""网易云音乐API服务入口：组装 Flask 应用并注册 Blueprint。"""

from __future__ import annotations

import os
import secrets
import sys
import time
from datetime import timedelta
from pathlib import Path

from flask import Flask, Response, g, redirect, request, session, url_for

BACKEND_DIR = Path(__file__).resolve().parent
BASE_DIR = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from cache_store import get_cache_backend_info, start_cache_cleanup  # noqa: E402
from blueprints.cache import bp as cache_bp  # noqa: E402
from blueprints.download import bp as download_bp  # noqa: E402
from blueprints.login import bp as login_bp  # noqa: E402
from blueprints.music import bp as music_bp  # noqa: E402
from blueprints.pages import bp as pages_bp  # noqa: E402
from services import (  # noqa: E402
    APIResponse,
    WEB_ACCESS_ENABLED,
    api_service,
    config,
)

# 创建Flask应用
app = Flask(
    __name__,
    template_folder=str(BASE_DIR / 'templates'),
    static_folder=str(BASE_DIR / 'static'),
)
app.secret_key = os.environ.get('WEB_SECRET_KEY') or secrets.token_hex(32)
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE='Lax',
    PERMANENT_SESSION_LIFETIME=timedelta(days=7),
)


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
    return redirect(url_for('login.web_login', next=target))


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
    api_service.logger.exception(f"服务器内部错误: {e}")
    return APIResponse.error("服务器内部错误", 500)

# 注册 Blueprint 路由
app.register_blueprint(pages_bp)
app.register_blueprint(login_bp)
app.register_blueprint(cache_bp)
app.register_blueprint(music_bp)
app.register_blueprint(download_bp)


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
        api_service.logger.exception(f"启动服务失败: {e}")
        print(f"❌ 启动失败: {e}")
        sys.exit(1)


if __name__ == '__main__':
    start_api_server()

