"""HTTP 连接池工具测试：连接复用与不持久化响应 Cookie。"""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest

from http_session import NoCookieJar, create_session


@pytest.fixture()
def keepalive_server():
    """启动本地 HTTP/1.1 服务，记录客户端连接端口和收到的 Cookie 头。"""
    ports = []
    cookie_headers = []

    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'

        def do_GET(self):
            ports.append(self.client_address[1])
            cookie_headers.append(self.headers.get('Cookie'))
            body = b'ok'
            self.send_response(200)
            self.send_header('Content-Type', 'text/plain')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Set-Cookie', 'sid=should-not-persist; Path=/')
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format, *args):
            return

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    server.handle_error = lambda request, client_address: None  # 客户端主动断开时忽略测试服务器噪声
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f'http://127.0.0.1:{server.server_address[1]}', ports, cookie_headers
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_create_session_uses_no_cookie_jar_and_pooled_adapter():
    session = create_session(pool_connections=4, pool_maxsize=8)

    assert isinstance(session.cookies, NoCookieJar)
    assert session.get_adapter('http://example.com') is session.get_adapter('https://example.com')


def test_session_reuses_connection_and_ignores_set_cookie(keepalive_server):
    base_url, ports, cookie_headers = keepalive_server
    session = create_session()
    session.trust_env = False  # 测试直连本地回环，避免本机代理环境干扰

    first = session.get(f'{base_url}/one', timeout=5)
    second = session.get(f'{base_url}/two', timeout=5)

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.text == second.text == 'ok'
    assert ports == [ports[0], ports[0]], '两次请求应复用同一条 TCP 连接'
    assert cookie_headers == [None, None], '响应 Set-Cookie 不应被保存并带回下一次请求'
    assert session.cookies.get_dict() == {}

    session.close()
