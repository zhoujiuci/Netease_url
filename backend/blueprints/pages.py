from __future__ import annotations

from flask import Blueprint, render_template

from services import APP_VERSION, WEB_ACCESS_ENABLED

bp = Blueprint('pages', __name__)


@bp.route('/')
def index() -> str:
    """首页路由"""
    return render_template('index.html', web_login_enabled=WEB_ACCESS_ENABLED, app_version=APP_VERSION)


@bp.route('/login')
def login_page() -> str:
    """网易云账号登录页"""
    return render_template('login.html', app_version=APP_VERSION)
