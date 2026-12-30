"""数据库持久化缓存：API 结果缓存 + 图片缓存。

- 默认使用 SQLite：cache/cache.db（可用 MUSIC_CACHE_DIR 修改缓存根目录）
- 配置 CACHE_MYSQL_HOST / CACHE_MYSQL_USER / CACHE_MYSQL_PASSWORD / CACHE_MYSQL_DATABASE
  后自动切换 MySQL；也可用 CACHE_BACKEND=sqlite|mysql 强制指定
- 图片默认总容量 1GB（IMAGE_CACHE_MAX_MB=1024），API JSON 默认上限 512MB（API_CACHE_MAX_MB=512）
- 过期缓存读取时按未命中处理并回源；回源失败时优先返回旧缓存兜底
- 写入后检查容量，超出上限按最后访问时间清理到约 90%
- 启动时清理一次过期/超量缓存，运行期间按 CACHE_CLEANUP_INTERVAL_SEC（默认 600 秒）定时清理
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import sqlite3
import threading
import time
import weakref
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple
from urllib.parse import quote, urlparse

from http_session import create_session

logger = logging.getLogger('music_api')

BASE_DIR = Path(__file__).resolve().parent.parent
CACHE_ROOT = Path(os.environ.get('MUSIC_CACHE_DIR') or (BASE_DIR / 'cache')).resolve()
SQLITE_DB_PATH = CACHE_ROOT / 'cache.db'


def _env_int(name: str, default: int) -> int:
    try:
        raw = os.environ.get(name)
        if raw is None or str(raw).strip() == '':
            return default
        return int(float(raw))
    except (TypeError, ValueError):
        return default


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or str(raw).strip() == '':
        return default
    return str(raw).strip().lower() not in ('0', 'false', 'no', 'off')


def _env_text(name: str) -> str:
    return str(os.environ.get(name) or '').strip()


# 图片缓存总容量：默认 1GB（可用 IMAGE_CACHE_MAX_MB 覆盖）
IMAGE_CACHE_MAX_MB = max(1, _env_int('IMAGE_CACHE_MAX_MB', 1024))
IMAGE_CACHE_MAX_BYTES = IMAGE_CACHE_MAX_MB * 1024 * 1024
# API JSON 结果缓存总容量限制（默认 512MB），避免歌单 JSON 无限增长
API_CACHE_MAX_MB = max(8, _env_int('API_CACHE_MAX_MB', 512))
API_CACHE_MAX_BYTES = API_CACHE_MAX_MB * 1024 * 1024

# 缓存时长（秒）
TTL_SEARCH = 600                  # 搜索：10 分钟
TTL_SONG_META = 24 * 3600         # 单曲信息/歌词：24 小时
TTL_SONG_URL = 120                # 播放/下载直链：2 分钟（避免过期）
TTL_PLAYLIST = 1800               # 歌单解析：30 分钟
TTL_ALBUM = 6 * 3600              # 专辑解析：6 小时
TTL_MY_PLAYLISTS = 300            # 我的歌单列表：5 分钟（手动刷新绕过）
TTL_AVATAR_IMAGE = 7 * 24 * 3600  # 头像图片：7 天
TTL_COVER_IMAGE = 30 * 24 * 3600  # 封面图片：30 天
IMAGE_FETCH_MAX_BYTES = 20 * 1024 * 1024
_IMAGE_SESSION = create_session(pool_connections=4, pool_maxsize=16)

# 允许缓存/代理的网易云图片域名（按后缀严格匹配，避免 SSRF）
ALLOWED_IMAGE_HOSTS = (
    '.music.126.net',
    '.126.net',
    '.163.com',
)

# ==================== 缓存后端配置 ====================

CACHE_BACKEND_REQUESTED = (_env_text('CACHE_BACKEND') or 'auto').lower()
if CACHE_BACKEND_REQUESTED not in ('auto', 'sqlite', 'mysql'):
    logger.warning('CACHE_BACKEND=%s 无效，按 auto 处理', CACHE_BACKEND_REQUESTED)
    CACHE_BACKEND_REQUESTED = 'auto'

CACHE_MYSQL_CONFIG = {
    'host': _env_text('CACHE_MYSQL_HOST'),
    'port': _env_int('CACHE_MYSQL_PORT', 3306),
    'user': _env_text('CACHE_MYSQL_USER'),
    'password': _env_text('CACHE_MYSQL_PASSWORD'),
    'database': _env_text('CACHE_MYSQL_DATABASE'),
}
_MYSQL_REQUIRED_FIELDS = ('host', 'user', 'password', 'database')
CACHE_MYSQL_MISSING = [key for key in _MYSQL_REQUIRED_FIELDS if not CACHE_MYSQL_CONFIG.get(key)]
CACHE_MYSQL_ANY_CONFIGURED = any(_env_text(f'CACHE_MYSQL_{key.upper()}') for key in _MYSQL_REQUIRED_FIELDS)
CACHE_MYSQL_FALLBACK_SQLITE = _env_bool('CACHE_MYSQL_FALLBACK_SQLITE', True)
CACHE_CLEANUP_INTERVAL_SEC = max(0, _env_int('CACHE_CLEANUP_INTERVAL_SEC', 600))


class CacheFetchError(Exception):
    """回源结果不可用（不应写入缓存，也不应返回旧缓存时抛出）。"""


# ==================== 后端实现 ====================


class _SQLiteBackend:
    kind = 'sqlite'

    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connection(self):
        conn = sqlite3.connect(str(self.db_path), timeout=10.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute('PRAGMA busy_timeout=10000')
            conn.execute('PRAGMA synchronous=NORMAL')
            yield conn
        finally:
            try:
                conn.close()
            except Exception:
                pass

    def _init_schema(self) -> None:
        with self._connection() as conn:
            conn.execute('PRAGMA journal_mode=WAL')
            # auto_vacuum 需要在建表前设置；已有库若已关闭则不会改变，但不影响功能
            try:
                conn.execute('PRAGMA auto_vacuum=INCREMENTAL')
            except Exception:
                pass
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS image_cache (
                    cache_key VARCHAR(64) PRIMARY KEY,
                    source_url TEXT NOT NULL,
                    source VARCHAR(16) NOT NULL,
                    kind VARCHAR(16) NOT NULL,
                    content_type VARCHAR(100) NOT NULL,
                    data BLOB NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    stored_at REAL NOT NULL,
                    expires_at REAL NOT NULL,
                    last_accessed_at REAL NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS api_cache (
                    cache_key VARCHAR(64) PRIMARY KEY,
                    value_json TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    stored_at REAL NOT NULL,
                    expires_at REAL NOT NULL,
                    last_accessed_at REAL NOT NULL
                )
                """
            )
            conn.execute('CREATE INDEX IF NOT EXISTS idx_image_expires ON image_cache(expires_at)')
            conn.execute('CREATE INDEX IF NOT EXISTS idx_image_lru ON image_cache(last_accessed_at)')
            conn.execute('CREATE INDEX IF NOT EXISTS idx_image_size ON image_cache(size_bytes)')
            conn.execute('CREATE INDEX IF NOT EXISTS idx_api_expires ON api_cache(expires_at)')
            conn.execute('CREATE INDEX IF NOT EXISTS idx_api_lru ON api_cache(last_accessed_at)')
            conn.execute('CREATE INDEX IF NOT EXISTS idx_api_size ON api_cache(size_bytes)')

    def get_api(self, key: str) -> Optional[Dict[str, Any]]:
        with self._connection() as conn:
            row = conn.execute(
                'SELECT value_json, stored_at, expires_at, last_accessed_at FROM api_cache WHERE cache_key = ?',
                (key,),
            ).fetchone()
        return dict(row) if row else None

    def set_api(self, key: str, value_json: str, size_bytes: int, stored_at: float, expires_at: float) -> None:
        with self._connection() as conn:
            conn.execute(
                """
                INSERT INTO api_cache (cache_key, value_json, size_bytes, stored_at, expires_at, last_accessed_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET
                    value_json = excluded.value_json,
                    size_bytes = excluded.size_bytes,
                    stored_at = excluded.stored_at,
                    expires_at = excluded.expires_at,
                    last_accessed_at = excluded.last_accessed_at
                """,
                (key, value_json, int(size_bytes), float(stored_at), float(expires_at), float(stored_at)),
            )

    def touch_api(self, key: str, timestamp: float) -> None:
        with self._connection() as conn:
            conn.execute('UPDATE api_cache SET last_accessed_at = ? WHERE cache_key = ?', (float(timestamp), key))

    def get_image(self, key: str) -> Optional[Dict[str, Any]]:
        with self._connection() as conn:
            row = conn.execute(
                'SELECT data, content_type, stored_at, expires_at, last_accessed_at FROM image_cache WHERE cache_key = ?',
                (key,),
            ).fetchone()
        if not row:
            return None
        entry = dict(row)
        raw_data = entry.get('data')
        entry['data'] = bytes(raw_data) if raw_data is not None else b''
        return entry

    def set_image(
        self,
        key: str,
        source_url: str,
        source: str,
        kind: str,
        content_type: str,
        data: bytes,
        stored_at: float,
        expires_at: float,
    ) -> None:
        with self._connection() as conn:
            conn.execute(
                """
                INSERT INTO image_cache (
                    cache_key, source_url, source, kind, content_type,
                    data, size_bytes, stored_at, expires_at, last_accessed_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET
                    source_url = excluded.source_url,
                    source = excluded.source,
                    kind = excluded.kind,
                    content_type = excluded.content_type,
                    data = excluded.data,
                    size_bytes = excluded.size_bytes,
                    stored_at = excluded.stored_at,
                    expires_at = excluded.expires_at,
                    last_accessed_at = excluded.last_accessed_at
                """,
                (
                    key,
                    source_url,
                    source,
                    kind,
                    content_type,
                    sqlite3.Binary(data),
                    len(data),
                    float(stored_at),
                    float(expires_at),
                    float(stored_at),
                ),
            )

    def touch_image(self, key: str, timestamp: float) -> None:
        with self._connection() as conn:
            conn.execute('UPDATE image_cache SET last_accessed_at = ? WHERE cache_key = ?', (float(timestamp), key))

    def stats_table(self, table: str) -> Tuple[int, int]:
        if table not in ('image_cache', 'api_cache'):
            raise ValueError('invalid table')
        with self._connection() as conn:
            row = conn.execute(
                f'SELECT COUNT(*) AS cnt, COALESCE(SUM(size_bytes), 0) AS total FROM {table}'
            ).fetchone()
        return int(row['cnt'] or 0), int(row['total'] or 0)

    def cleanup_table(self, table: str, max_bytes: int, preserve_key: str, now: float) -> Dict[str, Any]:
        if table not in ('image_cache', 'api_cache'):
            raise ValueError('invalid table')
        if max_bytes <= 0:
            return {
                'deleted_expired': 0,
                'deleted_lru': 0,
                'deleted_bytes': 0,
                'bytes_after': 0,
                'vacuumed': False,
            }
        deleted_expired = 0
        deleted_lru = 0
        deleted_bytes = 0
        vacuumed = False
        with self._connection() as conn:
            conn.execute('BEGIN IMMEDIATE')
            try:
                cur = conn.execute(f'DELETE FROM {table} WHERE expires_at <= ?', (float(now),))
                deleted_expired = max(0, int(cur.rowcount or 0))
                row = conn.execute(
                    f'SELECT COALESCE(SUM(size_bytes), 0) AS total FROM {table}'
                ).fetchone()
                total = int(row['total'] or 0)
                if total > max_bytes:
                    target = int(max_bytes * 0.9)
                    rows = conn.execute(
                        f'SELECT cache_key, size_bytes FROM {table} ORDER BY last_accessed_at ASC'
                    ).fetchall()
                    keys = []
                    freed = 0
                    for item in rows:
                        if total <= target:
                            break
                        item_key = item['cache_key']
                        item_size = int(item['size_bytes'] or 0)
                        if preserve_key and item_key == preserve_key:
                            continue
                        keys.append(item_key)
                        total = max(0, total - item_size)
                        freed += item_size
                    for start in range(0, len(keys), 200):
                        batch = keys[start:start + 200]
                        placeholders = ','.join('?' for _ in batch)
                        cur = conn.execute(
                            f'DELETE FROM {table} WHERE cache_key IN ({placeholders})',
                            batch,
                        )
                        deleted_lru += max(0, int(cur.rowcount or 0))
                    deleted_bytes = freed
                conn.execute('COMMIT')
                if deleted_expired or deleted_lru:
                    try:
                        cur = conn.execute('PRAGMA incremental_vacuum(200)')
                        cur.fetchall()
                        vacuumed = True
                    except Exception:
                        pass
            except Exception:
                try:
                    conn.execute('ROLLBACK')
                except Exception:
                    pass
                raise
        return {
            'deleted_expired': deleted_expired,
            'deleted_lru': deleted_lru,
            'deleted_bytes': deleted_bytes,
            'bytes_after': int(total),
            'vacuumed': vacuumed,
        }

    def info(self) -> Dict[str, Any]:
        return {
            'backend': 'sqlite',
            'sqlite_path': str(self.db_path),
            'dir': str(self.db_path.parent),
        }


class _MySQLBackend:
    kind = 'mysql'

    def __init__(self, config: Dict[str, Any]):
        try:
            import pymysql  # type: ignore
        except Exception as exc:  # pragma: no cover - 取决于运行环境是否安装 pymysql
            raise RuntimeError('使用 MySQL 缓存需要安装 pymysql（requirements.txt 已包含）') from exc
        self.pymysql = pymysql
        self.host = config['host']
        self.port = int(config.get('port') or 3306)
        self.user = config['user']
        self.password = config['password']
        self.database = config['database']
        self._init_schema()

    def _connect(self):
        return self.pymysql.connect(
            host=self.host,
            port=self.port,
            user=self.user,
            password=self.password,
            database=self.database,
            charset='utf8mb4',
            cursorclass=self.pymysql.cursors.DictCursor,
            autocommit=True,
            connect_timeout=5,
            read_timeout=60,
            write_timeout=60,
        )

    @contextmanager
    def _cursor(self):
        conn = self._connect()
        try:
            with conn.cursor() as cur:
                yield conn, cur
        finally:
            try:
                conn.close()
            except Exception:
                pass

    def _init_schema(self) -> None:
        with self._cursor() as (conn, cur):
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS image_cache (
                    cache_key VARCHAR(64) NOT NULL PRIMARY KEY,
                    source_url TEXT NOT NULL,
                    source VARCHAR(16) NOT NULL,
                    kind VARCHAR(16) NOT NULL,
                    content_type VARCHAR(100) NOT NULL,
                    data LONGBLOB NOT NULL,
                    size_bytes BIGINT NOT NULL,
                    stored_at DOUBLE NOT NULL,
                    expires_at DOUBLE NOT NULL,
                    last_accessed_at DOUBLE NOT NULL,
                    KEY idx_image_expires (expires_at),
                    KEY idx_image_lru (last_accessed_at),
                    KEY idx_image_size (size_bytes)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS api_cache (
                    cache_key VARCHAR(64) NOT NULL PRIMARY KEY,
                    value_json LONGTEXT NOT NULL,
                    size_bytes BIGINT NOT NULL,
                    stored_at DOUBLE NOT NULL,
                    expires_at DOUBLE NOT NULL,
                    last_accessed_at DOUBLE NOT NULL,
                    KEY idx_api_expires (expires_at),
                    KEY idx_api_lru (last_accessed_at),
                    KEY idx_api_size (size_bytes)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """
            )
            try:
                cur.execute("SHOW VARIABLES LIKE 'max_allowed_packet'")
                row = cur.fetchone()
                if row:
                    raw_packet = row.get('Value') if isinstance(row, dict) else None
                    packet = int(raw_packet) if raw_packet not in (None, '') else 0
                    if 0 < packet < 64 * 1024 * 1024:
                        logger.warning(
                            'MySQL max_allowed_packet=%s 小于推荐值 64M，保存 20MB 图片可能失败，请调大该参数',
                            packet,
                        )
            except Exception:
                pass

    def get_api(self, key: str) -> Optional[Dict[str, Any]]:
        with self._cursor() as (_, cur):
            cur.execute(
                'SELECT value_json, stored_at, expires_at, last_accessed_at FROM api_cache WHERE cache_key = %s',
                (key,),
            )
            row = cur.fetchone()
        if not row:
            return None
        entry = dict(row)
        raw_value = entry.get('value_json')
        if isinstance(raw_value, (bytes, bytearray)):
            entry['value_json'] = raw_value.decode('utf-8', errors='replace')
        return entry

    def set_api(self, key: str, value_json: str, size_bytes: int, stored_at: float, expires_at: float) -> None:
        with self._cursor() as (_, cur):
            cur.execute(
                """
                INSERT INTO api_cache (cache_key, value_json, size_bytes, stored_at, expires_at, last_accessed_at)
                VALUES (%s, %s, %s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE
                    value_json = VALUES(value_json),
                    size_bytes = VALUES(size_bytes),
                    stored_at = VALUES(stored_at),
                    expires_at = VALUES(expires_at),
                    last_accessed_at = VALUES(last_accessed_at)
                """,
                (key, value_json, int(size_bytes), float(stored_at), float(expires_at), float(stored_at)),
            )

    def touch_api(self, key: str, timestamp: float) -> None:
        with self._cursor() as (_, cur):
            cur.execute(
                'UPDATE api_cache SET last_accessed_at = %s WHERE cache_key = %s',
                (float(timestamp), key),
            )

    def get_image(self, key: str) -> Optional[Dict[str, Any]]:
        with self._cursor() as (_, cur):
            cur.execute(
                'SELECT data, content_type, stored_at, expires_at, last_accessed_at FROM image_cache WHERE cache_key = %s',
                (key,),
            )
            row = cur.fetchone()
        if not row:
            return None
        entry = dict(row)
        raw_data = entry.get('data')
        entry['data'] = bytes(raw_data) if raw_data is not None else b''
        return entry

    def set_image(
        self,
        key: str,
        source_url: str,
        source: str,
        kind: str,
        content_type: str,
        data: bytes,
        stored_at: float,
        expires_at: float,
    ) -> None:
        with self._cursor() as (_, cur):
            cur.execute(
                """
                INSERT INTO image_cache (
                    cache_key, source_url, source, kind, content_type,
                    data, size_bytes, stored_at, expires_at, last_accessed_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE
                    source_url = VALUES(source_url),
                    source = VALUES(source),
                    kind = VALUES(kind),
                    content_type = VALUES(content_type),
                    data = VALUES(data),
                    size_bytes = VALUES(size_bytes),
                    stored_at = VALUES(stored_at),
                    expires_at = VALUES(expires_at),
                    last_accessed_at = VALUES(last_accessed_at)
                """,
                (
                    key,
                    source_url,
                    source,
                    kind,
                    content_type,
                    data,
                    len(data),
                    float(stored_at),
                    float(expires_at),
                    float(stored_at),
                ),
            )

    def touch_image(self, key: str, timestamp: float) -> None:
        with self._cursor() as (_, cur):
            cur.execute(
                'UPDATE image_cache SET last_accessed_at = %s WHERE cache_key = %s',
                (float(timestamp), key),
            )

    def stats_table(self, table: str) -> Tuple[int, int]:
        if table not in ('image_cache', 'api_cache'):
            raise ValueError('invalid table')
        with self._cursor() as (_, cur):
            cur.execute(f'SELECT COUNT(*) AS cnt, COALESCE(SUM(size_bytes), 0) AS total FROM {table}')
            row = cur.fetchone() or {}
        return int(row.get('cnt') or 0), int(row.get('total') or 0)

    def cleanup_table(self, table: str, max_bytes: int, preserve_key: str, now: float) -> Dict[str, Any]:
        if table not in ('image_cache', 'api_cache'):
            raise ValueError('invalid table')
        if max_bytes <= 0:
            return {
                'deleted_expired': 0,
                'deleted_lru': 0,
                'deleted_bytes': 0,
                'bytes_after': 0,
                'vacuumed': False,
            }
        deleted_expired = 0
        deleted_lru = 0
        deleted_bytes = 0
        total = 0
        with self._cursor() as (conn, cur):
            try:
                conn.begin()
                cur.execute(f'DELETE FROM {table} WHERE expires_at <= %s', (float(now),))
                deleted_expired = max(0, int(cur.rowcount or 0))
                cur.execute(f'SELECT COALESCE(SUM(size_bytes), 0) AS total FROM {table}')
                row = cur.fetchone() or {}
                total = int(row.get('total') or 0)
                if total > max_bytes:
                    target = int(max_bytes * 0.9)
                    cur.execute(f'SELECT cache_key, size_bytes FROM {table} ORDER BY last_accessed_at ASC')
                    rows = cur.fetchall() or []
                    keys = []
                    freed = 0
                    for item in rows:
                        if total <= target:
                            break
                        item_key = item['cache_key']
                        item_size = int(item['size_bytes'] or 0)
                        if preserve_key and item_key == preserve_key:
                            continue
                        keys.append(item_key)
                        total = max(0, total - item_size)
                        freed += item_size
                    for start in range(0, len(keys), 200):
                        batch = keys[start:start + 200]
                        placeholders = ','.join('%s' for _ in batch)
                        cur.execute(
                            f'DELETE FROM {table} WHERE cache_key IN ({placeholders})',
                            batch,
                        )
                        deleted_lru += max(0, int(cur.rowcount or 0))
                    deleted_bytes = freed
                conn.commit()
            except Exception:
                try:
                    conn.rollback()
                except Exception:
                    pass
                raise
        return {
            'deleted_expired': deleted_expired,
            'deleted_lru': deleted_lru,
            'deleted_bytes': deleted_bytes,
            'bytes_after': int(total),
            'vacuumed': False,
        }

    def info(self) -> Dict[str, Any]:
        return {
            'backend': 'mysql',
            'mysql': {
                'host': self.host,
                'port': self.port,
                'database': self.database,
            },
            'dir': f'mysql://{self.host}:{self.port}/{self.database}',
        }


# ==================== 后端选择与初始化 ====================

_backend: Any = None
_mysql_fallback_reason: str = ''
_cleanup_run_lock = threading.RLock()
_cleanup_thread: Optional[threading.Thread] = None
_cleanup_thread_lock = threading.Lock()
_cleanup_stop_event = threading.Event()
_last_cleanup_at: Optional[float] = None
_last_cleanup_result: Dict[str, Any] = {}


def get_cache_backend_info() -> Dict[str, Any]:
    info: Dict[str, Any] = {
        'backend': getattr(_backend, 'kind', 'unknown'),
        'requested_backend': CACHE_BACKEND_REQUESTED,
        'fallback_from_mysql': bool(_mysql_fallback_reason),
        'cleanup_interval_sec': CACHE_CLEANUP_INTERVAL_SEC,
        'last_cleanup_at': _last_cleanup_at,
    }
    if getattr(_backend, 'kind', '') == 'mysql':
        info['mysql'] = {
            'host': CACHE_MYSQL_CONFIG['host'],
            'port': CACHE_MYSQL_CONFIG['port'],
            'database': CACHE_MYSQL_CONFIG['database'],
        }
    else:
        info['sqlite_path'] = str(SQLITE_DB_PATH)
    if _mysql_fallback_reason:
        info['mysql_fallback_reason'] = _mysql_fallback_reason
    if CACHE_MYSQL_MISSING and CACHE_MYSQL_ANY_CONFIGURED:
        info['mysql_missing_env'] = [f'CACHE_MYSQL_{key.upper()}' for key in CACHE_MYSQL_MISSING]
    return info


def _init_backend() -> None:
    global _backend, _mysql_fallback_reason
    requested = CACHE_BACKEND_REQUESTED
    missing_names = [f'CACHE_MYSQL_{key.upper()}' for key in CACHE_MYSQL_MISSING]

    if requested == 'sqlite':
        _backend = _SQLiteBackend(SQLITE_DB_PATH)
        logger.info('缓存后端：SQLite (%s)', SQLITE_DB_PATH)
        return

    if requested == 'mysql':
        if missing_names:
            raise RuntimeError(f'CACHE_BACKEND=mysql 但缺少 MySQL 配置：{", ".join(missing_names)}')
        try:
            _backend = _MySQLBackend(CACHE_MYSQL_CONFIG)
            logger.info(
                '缓存后端：MySQL (%s:%s/%s)',
                CACHE_MYSQL_CONFIG['host'],
                CACHE_MYSQL_CONFIG['port'],
                CACHE_MYSQL_CONFIG['database'],
            )
            return
        except Exception as exc:
            if not CACHE_MYSQL_FALLBACK_SQLITE:
                raise
            _mysql_fallback_reason = str(exc)
            logger.warning('MySQL 缓存连接失败，已回退 SQLite：%s', exc, exc_info=True)
            _backend = _SQLiteBackend(SQLITE_DB_PATH)
            return

    # auto：四项 MySQL 配置齐全时尝试 MySQL，否则默认 SQLite
    if not missing_names:
        try:
            _backend = _MySQLBackend(CACHE_MYSQL_CONFIG)
            logger.info(
                '缓存后端：MySQL (%s:%s/%s)',
                CACHE_MYSQL_CONFIG['host'],
                CACHE_MYSQL_CONFIG['port'],
                CACHE_MYSQL_CONFIG['database'],
            )
            return
        except Exception as exc:
            if not CACHE_MYSQL_FALLBACK_SQLITE:
                raise
            _mysql_fallback_reason = str(exc)
            logger.warning('MySQL 缓存连接失败，已回退 SQLite：%s', exc, exc_info=True)
    elif CACHE_MYSQL_ANY_CONFIGURED:
        logger.warning(
            'MySQL 缓存配置不完整（缺少 %s），继续使用 SQLite',
            ', '.join(missing_names),
        )
    _backend = _SQLiteBackend(SQLITE_DB_PATH)
    logger.info('缓存后端：SQLite (%s)', SQLITE_DB_PATH)


def _set_g_cache_status(status: str) -> None:
    """把本次请求的缓存状态写入 Flask g，便于响应头 X-Music-Cache 输出。"""
    try:
        from flask import g, has_request_context
        if has_request_context():
            statuses = getattr(g, 'cache_statuses', None)
            if statuses is None:
                statuses = []
                g.cache_statuses = statuses
            if status and status not in statuses:
                statuses.append(status)
    except Exception:
        pass


# ==================== API 结果缓存 ====================


def _api_key(namespace: str, key_parts: Any) -> str:
    payload = {
        'namespace': namespace,
        'key': key_parts,
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def _get_api_entry_safe(key: str) -> Optional[Dict[str, Any]]:
    try:
        entry = _backend.get_api(key)
    except Exception as exc:
        logger.warning('读取 API 缓存失败: %s', exc, exc_info=True)
        return None
    if not entry:
        return None
    value_json = entry.get('value_json')
    if isinstance(value_json, (bytes, bytearray)):
        value_json = value_json.decode('utf-8', errors='replace')
    try:
        value = json.loads(value_json)
    except Exception as exc:
        logger.warning('API 缓存内容损坏，已跳过: %s', exc, exc_info=True)
        return None
    entry['value'] = value
    return entry


def _touch_api_safe(key: str, timestamp: float) -> None:
    try:
        _backend.touch_api(key, timestamp)
    except Exception as exc:
        logger.debug('更新 API 缓存访问时间失败: %s', exc, exc_info=True)


def _set_api_entry_safe(
    key: str,
    value_json: str,
    size_bytes: int,
    stored_at: float,
    expires_at: float,
) -> bool:
    try:
        _backend.set_api(key, value_json, size_bytes, stored_at, expires_at)
        return True
    except Exception as exc:
        logger.warning('写入 API 缓存失败: %s', exc, exc_info=True)
        return False


def _cleanup_table_safe(
    table: str,
    max_bytes: int,
    preserve_key: str = '',
    now: Optional[float] = None,
) -> Dict[str, Any]:
    ts = time.time() if now is None else now
    if max_bytes <= 0:
        return {
            'deleted_expired': 0,
            'deleted_lru': 0,
            'deleted_bytes': 0,
            'bytes_after': 0,
            'vacuumed': False,
        }
    try:
        return _backend.cleanup_table(table, max_bytes, preserve_key, ts)
    except Exception as exc:
        logger.warning('清理缓存失败 %s: %s', table, exc, exc_info=True)
        return {
            'error': str(exc),
            'deleted_expired': 0,
            'deleted_lru': 0,
            'deleted_bytes': 0,
            'bytes_after': 0,
            'vacuumed': False,
        }


def _remember_cleanup(result: Dict[str, Any]) -> None:
    global _last_cleanup_at
    _last_cleanup_at = time.time()
    if isinstance(result, dict):
        _last_cleanup_result.clear()
        _last_cleanup_result.update(result)


def api_cache_cleanup(preserve_key: str = '') -> Dict[str, Any]:
    with _cleanup_run_lock:
        result = _cleanup_table_safe('api_cache', API_CACHE_MAX_BYTES, preserve_key=preserve_key)
        _remember_cleanup({'api_cache': result})
        return result


def run_cache_cleanup(now: Optional[float] = None) -> Dict[str, Any]:
    """清理过期缓存并在超量时按 LRU 降到 90%；启动时和后台定时任务都会调用。"""
    with _cleanup_run_lock:
        ts = time.time() if now is None else now
        image_result = _cleanup_table_safe('image_cache', IMAGE_CACHE_MAX_BYTES, now=ts)
        api_result = _cleanup_table_safe('api_cache', API_CACHE_MAX_BYTES, now=ts)
        summary = {'image_cache': image_result, 'api_cache': api_result}
        _remember_cleanup(summary)
        if (
            image_result.get('deleted_expired')
            or image_result.get('deleted_lru')
            or api_result.get('deleted_expired')
            or api_result.get('deleted_lru')
        ):
            logger.info(
                '缓存清理完成：图片删除过期 %s / 超量 %s，API 删除过期 %s / 超量 %s',
                image_result.get('deleted_expired', 0),
                image_result.get('deleted_lru', 0),
                api_result.get('deleted_expired', 0),
                api_result.get('deleted_lru', 0),
            )
        return summary


def _cache_cleanup_loop() -> None:
    while not _cleanup_stop_event.wait(CACHE_CLEANUP_INTERVAL_SEC):
        try:
            run_cache_cleanup()
        except Exception:
            logger.exception('后台缓存清理异常')


def start_cache_cleanup() -> None:
    """启动后台定时清理线程（同一个进程只启动一次）。"""
    global _cleanup_thread
    if CACHE_CLEANUP_INTERVAL_SEC <= 0:
        logger.info('CACHE_CLEANUP_INTERVAL_SEC=0，后台缓存定时清理已关闭')
        return
    with _cleanup_thread_lock:
        if _cleanup_thread is not None and _cleanup_thread.is_alive():
            return
        _cleanup_stop_event.clear()
        _cleanup_thread = threading.Thread(
            target=_cache_cleanup_loop,
            name='music-cache-cleanup',
            daemon=True,
        )
        _cleanup_thread.start()
        logger.info('后台缓存清理已启动，间隔 %s 秒', CACHE_CLEANUP_INTERVAL_SEC)


def cache_stats() -> Dict[str, Any]:
    image = image_cache_stats()
    api = api_cache_stats()
    return {
        **get_cache_backend_info(),
        'image': image,
        'api': api,
        'last_cleanup': _last_cleanup_result,
    }


def api_cache_stats() -> Dict[str, Any]:
    entries = 0
    total = 0
    storage = ''
    try:
        entries, total = _backend.stats_table('api_cache')
        storage = str(_backend.info().get('dir') or '')
    except Exception as exc:
        logger.warning('获取 API 缓存统计失败: %s', exc, exc_info=True)
    return {
        'backend': getattr(_backend, 'kind', 'unknown'),
        'dir': storage,
        'entries': int(entries),
        'files': int(entries),
        'bytes': int(total),
        'bytes_mb': round(total / (1024 * 1024), 2),
        'max_bytes': API_CACHE_MAX_BYTES,
        'max_mb': API_CACHE_MAX_MB,
    }


def api_cached_fetch(
    namespace: str,
    key_parts: Any,
    ttl: int,
    fetch: Callable[[], Any],
    refresh: bool = False,
    allow_stale: bool = True,
) -> Any:
    """读取 API 缓存；过期/手动刷新时回源，回源失败时在允许范围内返回旧缓存兜底。"""
    key = _api_key(namespace, key_parts)
    now = time.time()
    existing = _get_api_entry_safe(key)

    if existing and not refresh:
        expires_at = float(existing.get('expires_at') or 0)
        if now < expires_at:
            _touch_api_safe(key, now)
            _set_g_cache_status('HIT')
            return existing.get('value')

    try:
        value = fetch()
    except CacheFetchError:
        # 明确的“结果不可用”错误：不写缓存；若有旧缓存且允许兜底则返回旧值
        if existing is not None and allow_stale:
            logger.warning('缓存回源返回不可用结果，使用旧缓存: %s', namespace)
            _touch_api_safe(key, now)
            _set_g_cache_status('STALE')
            return existing.get('value')
        raise
    except Exception as exc:
        if existing is not None and allow_stale:
            logger.warning('API 缓存回源失败，使用旧缓存 %s: %s', namespace, exc, exc_info=True)
            _touch_api_safe(key, now)
            _set_g_cache_status('STALE')
            return existing.get('value')
        raise

    try:
        value_json = json.dumps(value, ensure_ascii=False, separators=(',', ':'), default=str)
    except Exception as exc:
        logger.warning('API 缓存结果序列化失败 %s: %s', namespace, exc, exc_info=True)
        _set_g_cache_status('REFRESH' if refresh else 'MISS')
        return value
    size_bytes = len(value_json.encode('utf-8'))
    expires_at = float(now) + max(0, int(ttl))
    if _set_api_entry_safe(key, value_json, size_bytes, now, expires_at):
        api_cache_cleanup(preserve_key=key)
    _set_g_cache_status('REFRESH' if refresh else 'MISS')
    return value


# ==================== 图片缓存 ====================


def normalize_image_url(url: Any) -> str:
    if not isinstance(url, str):
        return ''
    value = url.strip()
    if not value:
        return ''
    if value.startswith('//'):
        value = 'https:' + value
    elif value.startswith('http://'):
        value = 'https://' + value[len('http://'):]
    return value


def is_allowed_image_url(url: Any) -> bool:
    value = normalize_image_url(url)
    if not value:
        return False
    try:
        parsed = urlparse(value)
    except Exception:
        return False
    if parsed.scheme not in ('http', 'https'):
        return False
    try:
        host = (parsed.hostname or '').lower()
        port = parsed.port
    except ValueError:
        return False
    if not host or port not in (None, 80, 443):
        return False
    if parsed.username or parsed.password:
        return False
    for suffix in ALLOWED_IMAGE_HOSTS:
        base = suffix.lstrip('.')
        if host == base or host.endswith(suffix):
            return True
    return False


def to_cached_image_url(url: Any, source: str = 'netease', kind: str = 'cover') -> Any:
    """把网易云图片地址转成站内图片缓存接口地址；非白名单地址原样返回。"""
    if not isinstance(url, str) or not url.strip():
        return url
    normalized = normalize_image_url(url)
    if not is_allowed_image_url(normalized):
        return url
    if normalized.startswith('/api/image-cache'):
        return normalized
    img_kind = 'avatar' if str(kind or '').lower() == 'avatar' else 'cover'
    return f"/api/image-cache?source=netease&kind={img_kind}&url={quote(normalized, safe='')}"


def rewrite_image_urls(data: Any, source: str = 'netease') -> Any:
    """递归改写接口结果中的头像/封面字段，前端统一走本地图片缓存。"""
    avatar_keys = {'avatar_url', 'avatarUrl', 'avatar'}
    cover_keys = {'coverImgUrl', 'picUrl', 'pic', 'coverImg'}
    if isinstance(data, dict):
        out: Dict[str, Any] = {}
        for key, value in data.items():
            if isinstance(value, str) and key in avatar_keys:
                out[key] = to_cached_image_url(value, source=source, kind='avatar')
            elif isinstance(value, str) and key in cover_keys:
                out[key] = to_cached_image_url(value, source=source, kind='cover')
            else:
                out[key] = rewrite_image_urls(value, source=source)
        return out
    if isinstance(data, list):
        return [rewrite_image_urls(item, source=source) for item in data]
    return data


def _image_key(url: str, source: str, kind: str = 'cover') -> str:
    raw = f'{source}|{kind}|{normalize_image_url(url)}'
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


_image_key_locks_guard = threading.Lock()
# 弱引用锁：只保留正在使用的图片锁，避免不同图片 URL 长期累积锁对象
_image_key_locks: "weakref.WeakValueDictionary[str, threading.Lock]" = weakref.WeakValueDictionary()


def _get_image_key_lock(key: str) -> threading.Lock:
    with _image_key_locks_guard:
        lock = _image_key_locks.get(key)
        if lock is None:
            lock = threading.Lock()
            _image_key_locks[key] = lock
        return lock


def _sniff_image_mime(data: bytes, content_type: str = '') -> Optional[str]:
    if not data:
        return None
    header = (content_type or '').split(';', 1)[0].strip().lower()
    # 不接受 SVG，避免同源脚本风险
    if header == 'image/svg+xml' or b'<svg' in data[:256].lower():
        return None
    if data.startswith(b'\xff\xd8\xff'):
        return 'image/jpeg'
    if data.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'image/png'
    if data.startswith(b'GIF87a') or data.startswith(b'GIF89a'):
        return 'image/gif'
    if len(data) >= 12 and data[:4] == b'RIFF' and data[8:12] == b'WEBP':
        return 'image/webp'
    if data.startswith(b'BM'):
        return 'image/bmp'
    if len(data) >= 12 and b'ftyp' in data[4:12]:
        try:
            brand = data[8:12].decode('ascii', errors='ignore')
            if brand in ('avif', 'avis'):
                return 'image/avif'
        except Exception:
            pass
    # 个别 CDN 返回 application/octet-stream 时，若声明是常见图片类型且数据非空则接受
    if header in ('image/jpeg', 'image/jpg', 'image/png', 'image/gif', 'image/webp', 'image/bmp', 'image/avif'):
        return 'image/jpeg' if header == 'image/jpg' else header
    return None


def _download_image(url: str, source: str = 'netease') -> Optional[Tuple[bytes, str]]:
    normalized = normalize_image_url(url)
    if not is_allowed_image_url(normalized):
        return None
    headers = {
        'User-Agent': (
            'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
            '(KHTML, like Gecko) Chrome/124.0 Safari/537.36'
        ),
        'Referer': 'https://music.163.com/',
        'Accept': 'image/avif,image/webp,image/apng,image/png,image/jpeg,image/*,*/*;q=0.8',
    }
    try:
        with _IMAGE_SESSION.get(normalized, headers=headers, timeout=15, stream=True, allow_redirects=True) as resp:
            if resp.status_code != 200:
                logger.warning('图片下载失败 %s: HTTP %s', normalized[:120], resp.status_code)
                return None
            final_url = resp.url or normalized
            if not is_allowed_image_url(final_url):
                logger.warning('图片重定向到非白名单域名，已拒绝: %s', final_url[:160])
                return None
            content_type = resp.headers.get('Content-Type', '')
            chunks = []
            total = 0
            for chunk in resp.iter_content(chunk_size=64 * 1024):
                if not chunk:
                    continue
                total += len(chunk)
                if total > IMAGE_FETCH_MAX_BYTES:
                    logger.warning('图片体积超过上限，已拒绝: %s', normalized[:120])
                    return None
                chunks.append(chunk)
            data = b''.join(chunks)
        mime = _sniff_image_mime(data, content_type)
        if not mime:
            logger.warning('图片内容校验失败: %s (Content-Type=%s)', normalized[:120], content_type)
            return None
        return data, mime
    except Exception as exc:
        logger.warning('下载图片异常 %s: %s', normalized[:120], exc, exc_info=True)
        return None


def _get_image_entry_safe(key: str) -> Optional[Dict[str, Any]]:
    try:
        entry = _backend.get_image(key)
    except Exception as exc:
        logger.warning('读取图片缓存失败: %s', exc, exc_info=True)
        return None
    if not entry or not entry.get('data'):
        return None
    return entry


def _touch_image_safe(key: str, timestamp: float) -> None:
    try:
        _backend.touch_image(key, timestamp)
    except Exception as exc:
        logger.debug('更新图片缓存访问时间失败: %s', exc, exc_info=True)


def _set_image_entry_safe(
    key: str,
    source_url: str,
    source: str,
    kind: str,
    content_type: str,
    data: bytes,
    stored_at: float,
    expires_at: float,
) -> bool:
    try:
        _backend.set_image(key, source_url, source, kind, content_type, data, stored_at, expires_at)
        return True
    except Exception as exc:
        logger.warning('写入图片缓存失败: %s', exc, exc_info=True)
        return False


def image_cache_cleanup(preserve_key: str = '') -> Dict[str, Any]:
    with _cleanup_run_lock:
        result = _cleanup_table_safe('image_cache', IMAGE_CACHE_MAX_BYTES, preserve_key=preserve_key)
        _remember_cleanup({'image_cache': result})
        return result


def image_cache_stats() -> Dict[str, Any]:
    count = 0
    total = 0
    storage = ''
    try:
        count, total = _backend.stats_table('image_cache')
        storage = str(_backend.info().get('dir') or '')
    except Exception as exc:
        logger.warning('获取图片缓存统计失败: %s', exc, exc_info=True)
    return {
        'backend': getattr(_backend, 'kind', 'unknown'),
        'dir': storage,
        'files': int(count),
        'entries': int(count),
        'bytes': int(total),
        'bytes_mb': round(total / (1024 * 1024), 2),
        'max_bytes': IMAGE_CACHE_MAX_BYTES,
        'max_mb': IMAGE_CACHE_MAX_MB,
    }


def get_or_fetch_image(url: str, source: str = 'netease', kind: str = 'cover') -> Optional[Tuple[bytes, str, str]]:
    """返回 (图片字节, Content-Type, 状态 HIT/MISS/STALE)；失败返回 None。"""
    normalized = normalize_image_url(url)
    if not is_allowed_image_url(normalized):
        return None
    src = 'netease'
    img_kind = 'avatar' if str(kind or '').lower() == 'avatar' else 'cover'
    key = _image_key(normalized, src, img_kind)
    lock = _get_image_key_lock(key)
    with lock:
        now = time.time()
        entry = _get_image_entry_safe(key)
        if entry:
            expires_at = float(entry.get('expires_at') or 0)
            if now < expires_at:
                _touch_image_safe(key, now)
                return entry['data'], str(entry.get('content_type') or 'image/jpeg'), 'HIT'

        fetched = _download_image(normalized, src)
        if not fetched:
            if entry:
                _touch_image_safe(key, now)
                return entry['data'], str(entry.get('content_type') or 'image/jpeg'), 'STALE'
            return None

        data, mime = fetched
        ttl = TTL_AVATAR_IMAGE if img_kind == 'avatar' else TTL_COVER_IMAGE
        expires_at = float(now) + int(ttl)
        if _set_image_entry_safe(key, normalized, src, img_kind, mime, data, now, expires_at):
            image_cache_cleanup(preserve_key=key)
        return data, mime, 'MISS'


# 模块加载时初始化后端并做一次启动清理
_init_backend()
try:
    run_cache_cleanup()
except Exception as _cleanup_error:  # pragma: no cover - 启动清理失败不阻塞服务启动
    logger.exception('缓存启动清理失败')