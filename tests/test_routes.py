"""Flask 路由回归测试：模板拆分、/health 白名单、参数校验与蓝图注册。"""

from __future__ import annotations

import importlib

import pytest

import main as main_module
import services

login_routes = importlib.import_module('blueprints.login')
cache_routes = importlib.import_module('blueprints.cache')
music_routes = importlib.import_module('blueprints.music')


@pytest.fixture()
def app(monkeypatch):
    monkeypatch.setattr(main_module, 'WEB_ACCESS_ENABLED', False)
    main_module.app.config.update(TESTING=True)
    # 避免 /health 或其他路由读取本机真实 Cookie 后访问外网
    monkeypatch.setattr(services.api_service, '_get_cookies', lambda: {})
    return main_module.app


@pytest.fixture()
def client(app):
    return app.test_client()


def test_templates_use_external_css_and_js(client):
    index_resp = client.get('/')
    assert index_resp.status_code == 200
    index_html = index_resp.get_data(as_text=True)
    assert '/static/css/index.css' in index_html
    assert '/static/js/index.js' in index_html
    assert '/static/js/theme-init.js' in index_html
    assert '/static/bootstrap.min.css' in index_html
    assert '/static/APlayer.min.css' in index_html
    assert '/static/vendor/glass-hq/styles.css' in index_html
    assert '/static/css/tokens.css' in index_html
    assert '/static/favicon.svg' in index_html
    assert '/static/jquery.min.js' in index_html
    assert '/static/APlayer.min.js' in index_html
    assert '/static/bootstrap.bundle.min.js' in index_html
    assert '../static/' not in index_html
    assert '<style' not in index_html
    assert '<script>' not in index_html
    assert f'v{services.APP_VERSION}' in index_html

    login_resp = client.get('/login')
    assert login_resp.status_code == 200
    login_html = login_resp.get_data(as_text=True)
    assert '/static/css/login.css' in login_html
    assert '/static/js/login.js' in login_html
    assert '/static/js/theme-init.js' in login_html
    assert '/static/bootstrap.min.css' in login_html
    assert '/static/vendor/glass-hq/styles.css' in login_html
    assert '/static/css/tokens.css' in login_html
    assert '/static/favicon.svg' in login_html
    assert '../static/' not in login_html
    assert '<style' not in login_html
    assert '<script>' not in login_html
    assert f'v{services.APP_VERSION}' in login_html

    for asset in (
        '/static/css/tokens.css',
        '/static/favicon.svg',
        '/static/css/index.css',
        '/static/css/login.css',
        '/static/js/theme-init.js',
        '/static/js/index.js',
        '/static/js/login.js',
    ):
        asset_resp = client.get(asset)
        assert asset_resp.status_code == 200, asset
        assert asset_resp.data, asset


def test_health_is_whitelisted_when_web_access_enabled(app, monkeypatch):
    monkeypatch.setattr(main_module, 'WEB_ACCESS_ENABLED', True)
    monkeypatch.setattr(login_routes, 'WEB_ACCESS_ENABLED', True)
    monkeypatch.setattr(login_routes, 'WEB_ACCESS_PASSWORD', 'secret')
    client = app.test_client()

    health = client.get('/health')
    assert health.status_code == 200
    payload = health.get_json()
    assert payload['success'] is True
    assert payload['data']['service'] == 'running'
    assert payload['data']['version'] == services.APP_VERSION

    # 其他 API 和页面仍然需要网页访问验证
    assert client.get('/api/info').status_code == 401
    assert client.get('/api/cache/stats').status_code == 401
    page = client.get('/')
    assert page.status_code == 302
    assert '/web-login' in page.headers['Location']
    assert client.get('/static/css/index.css').status_code == 200


def test_web_access_login_flow(app, monkeypatch):
    monkeypatch.setattr(main_module, 'WEB_ACCESS_ENABLED', True)
    monkeypatch.setattr(login_routes, 'WEB_ACCESS_ENABLED', True)
    monkeypatch.setattr(login_routes, 'WEB_ACCESS_PASSWORD', 'secret')
    client = app.test_client()

    assert client.get('/api/info').status_code == 401
    assert client.post('/web-login', data={'password': 'wrong'}).status_code == 401
    web_login_page = client.get('/web-login')
    assert web_login_page.status_code == 200
    assert '/static/css/tokens.css' in web_login_page.get_data(as_text=True)
    assert '/static/favicon.svg' in web_login_page.get_data(as_text=True)

    login_resp = client.post('/web-login', data={'password': 'secret', 'next': '/'})
    assert login_resp.status_code == 302
    assert client.get('/health').status_code == 200
    assert client.get('/api/info').status_code == 200

    logout_resp = client.get('/web-logout')
    assert logout_resp.status_code == 302
    assert client.get('/api/info').status_code == 401


def test_public_endpoint_parameter_validation(client):
    song = client.get('/song')
    assert song.status_code == 400
    assert song.get_json()['success'] is False

    bad_level = client.get('/song?id=123&level=unknown')
    assert bad_level.status_code == 400
    assert '无效的音质参数' in bad_level.get_json()['message']

    bad_type = client.get('/song?id=123&type=unknown')
    assert bad_type.status_code == 400
    assert '无效的类型参数' in bad_type.get_json()['message']

    search = client.post('/search', json={})
    assert search.status_code == 400

    playlist = client.post('/playlist', json={})
    assert playlist.status_code == 400

    album = client.post('/album', json={})
    assert album.status_code == 400

    download = client.post('/download', json={})
    assert download.status_code == 400

    batch = client.post('/playlist/download', json={})
    assert batch.status_code == 400

    qr_status = client.get('/api/login/qr/status')
    assert qr_status.status_code == 400

    cellphone = client.post('/api/login/cellphone', json={'phone': '123', 'captcha': '1'})
    assert cellphone.status_code == 400


def test_search_route_uses_mocked_cache_result(client, monkeypatch):
    def fake_cached_fetch(namespace, key_parts, ttl, fetch, refresh=False, allow_stale=True):
        return [{'id': 1, 'name': '测试歌曲', 'artists': '测试歌手'}]

    monkeypatch.setattr(music_routes, 'api_cached_fetch', fake_cached_fetch)
    monkeypatch.setattr(music_routes, '_netease_cache_identity', lambda: 'anonymous')

    resp = client.post('/search', json={'keyword': '测试'})

    assert resp.status_code == 200
    payload = resp.get_json()
    assert payload['success'] is True
    assert payload['data'][0]['artist_string'] == '测试歌手'


def test_cache_stats_and_image_proxy(client, monkeypatch):
    stats = client.get('/api/cache/stats')
    assert stats.status_code == 200
    assert stats.get_json()['success'] is True

    bad_image = client.get('/api/image-cache?url=not-a-url')
    assert bad_image.status_code == 404

    monkeypatch.setattr(cache_routes, 'is_allowed_image_url', lambda url: True)
    monkeypatch.setattr(
        cache_routes,
        'get_or_fetch_image',
        lambda url, source='netease', kind='cover': (b'image-bytes', 'image/png', 'HIT'),
    )
    image = client.get('/api/image-cache?url=https://example.com/a.png&kind=cover')
    assert image.status_code == 200
    assert image.data == b'image-bytes'
    assert image.headers['X-Image-Cache'] == 'HIT'
    assert 'max-age=' in image.headers['Cache-Control']


def test_api_info_and_route_registration(client, app):
    info = client.get('/api/info')
    assert info.status_code == 200
    assert '/health' in info.get_json()['data']['endpoints']

    expected = {
        '/': {'GET'},
        '/login': {'GET'},
        '/web-login': {'GET', 'POST'},
        '/web-logout': {'GET', 'POST'},
        '/api/login/status': {'GET'},
        '/api/accounts/status': {'GET'},
        '/api/login/qr': {'GET', 'POST'},
        '/api/login/qr/status': {'GET'},
        '/api/login/cookie': {'POST'},
        '/api/login/captcha/sent': {'POST'},
        '/api/login/cellphone': {'POST'},
        '/api/login/logout': {'POST'},
        '/api/image-cache': {'GET'},
        '/api/cache/stats': {'GET'},
        '/health': {'GET'},
        '/song': {'GET', 'POST'},
        '/Song_V1': {'GET', 'POST'},
        '/search': {'GET', 'POST'},
        '/Search': {'GET', 'POST'},
        '/playlist': {'GET', 'POST'},
        '/Playlist': {'GET', 'POST'},
        '/api/netease/my/playlists': {'GET'},
        '/album': {'GET', 'POST'},
        '/Album': {'GET', 'POST'},
        '/api/info': {'GET'},
        '/playlist/download': {'POST'},
        '/playlist/download/status': {'GET'},
        '/playlist/download/cancel': {'POST'},
        '/download': {'GET', 'POST'},
        '/Download': {'GET', 'POST'},
    }
    actual = {}
    for rule in app.url_map.iter_rules():
        if rule.endpoint == 'static':
            continue
        actual[rule.rule] = set(rule.methods or set()) - {'HEAD', 'OPTIONS'}
    assert actual == expected
