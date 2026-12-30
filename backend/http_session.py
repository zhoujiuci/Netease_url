"""共享 HTTP 连接池工具。

集中创建不保存响应 Cookie 的 requests.Session，避免多账号/高并发请求互相串 Cookie。
"""

from __future__ import annotations

import requests
from requests.adapters import HTTPAdapter
from requests.cookies import RequestsCookieJar


class NoCookieJar(RequestsCookieJar):
    """不保存服务端 Set-Cookie 的 CookieJar，Cookie 每次按请求显式传入。"""

    def extract_cookies(self, response, request):
        return None


def create_session(pool_connections: int = 8, pool_maxsize: int = 16) -> requests.Session:
    """创建带连接池、不持久化响应 Cookie 的 Session。"""
    session = requests.Session()
    session.cookies = NoCookieJar()
    adapter = HTTPAdapter(pool_connections=pool_connections, pool_maxsize=pool_maxsize)
    session.mount('https://', adapter)
    session.mount('http://', adapter)
    return session
