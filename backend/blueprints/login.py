from __future__ import annotations

import hmac
import re
import time
from typing import Dict

from flask import Blueprint, redirect, render_template, request, session, url_for

from music_api import APIException, QRLoginManager, SMSLoginManager, parse_cookie_string
from services import (
    APIResponse,
    APP_VERSION,
    COOKIE_FILE,
    SMS_COOLDOWN_SECONDS,
    WEB_ACCESS_ENABLED,
    WEB_ACCESS_PASSWORD,
    _clear_account_cookies,
    _get_accounts_status,
    _load_account_cookies,
    _make_qr_svg_data_uri,
    _normalize_slot,
    _safe_next_url,
    _save_cookies_to_file,
    _slot_label,
    _slot_relpath,
    api_service,
    sms_send_lock,
    sms_send_times,
)

bp = Blueprint('login', __name__)


@bp.route('/web-login', methods=['GET', 'POST'])
def web_login():
    """网页访问保护登录页"""
    if not WEB_ACCESS_ENABLED:
        return redirect(url_for('pages.index'))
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


@bp.route('/web-logout', methods=['GET', 'POST'])
def web_logout():
    """退出网页访问保护"""
    session.pop('web_authenticated', None)
    if not WEB_ACCESS_ENABLED:
        return redirect(url_for('pages.index'))
    return redirect(url_for('login.web_login'))


@bp.route('/api/login/status', methods=['GET'])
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
        api_service.logger.exception(f"获取登录状态异常: {e}")
        return APIResponse.error(f"获取登录状态失败: {str(e)}", 500)


@bp.route('/api/accounts/status', methods=['GET'])
def accounts_status():
    """查询主账号、子账号登录状态与 VIP 状态"""
    try:
        refresh = str(request.args.get('refresh', '')).strip().lower() in ('1', 'true', 'yes', 'on')
        data = _get_accounts_status(refresh=refresh)
        return APIResponse.success(data)
    except Exception as e:
        api_service.logger.exception(f"获取账号状态异常: {e}")
        return APIResponse.error(f"获取账号状态失败: {str(e)}", 500)


@bp.route('/api/login/qr', methods=['GET', 'POST'])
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
        api_service.logger.exception(f"生成登录二维码异常: {e}")
        return APIResponse.error("生成二维码失败，请检查网络后重试", 502)


@bp.route('/api/login/qr/status', methods=['GET'])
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
        api_service.logger.exception(f"检查扫码状态异常: {e}")
        return APIResponse.error("检查扫码状态失败，请稍后重试", 502)


@bp.route('/api/login/cookie', methods=['POST'])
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
        api_service.logger.exception(f"导入 Cookie 异常: {e}")
        return APIResponse.error("导入 Cookie 失败，请检查内容格式", 500)


@bp.route('/api/login/captcha/sent', methods=['POST'])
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
        api_service.logger.exception(f"发送验证码异常: {e}")
        return APIResponse.error("发送验证码失败，请稍后重试", 502)


@bp.route('/api/login/cellphone', methods=['POST'])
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
        api_service.logger.exception(f"手机验证码登录异常: {e}")
        return APIResponse.error("登录失败，请稍后重试", 502)


@bp.route('/api/login/logout', methods=['POST'])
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
        api_service.logger.exception(f"清除 Cookie 异常: {e}")
        return APIResponse.error(f"清除 Cookie 失败: {str(e)}", 500)
