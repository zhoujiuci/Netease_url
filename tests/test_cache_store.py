"""cache_store 核心行为测试：TTL、LRU 清理、refresh 绕过与账号槽位隔离。"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

import cache_store


@pytest.fixture()
def isolated_cache(tmp_path, monkeypatch):
    """每个测试使用独立临时 SQLite 数据库。"""
    db_path = tmp_path / 'cache.db'
    backend = cache_store._SQLiteBackend(db_path)
    monkeypatch.setattr(cache_store, '_backend', backend)
    monkeypatch.setattr(cache_store, 'SQLITE_DB_PATH', db_path)
    monkeypatch.setattr(cache_store, 'CACHE_ROOT', tmp_path)
    monkeypatch.setattr(cache_store, 'IMAGE_CACHE_MAX_BYTES', 1024 * 1024)
    monkeypatch.setattr(cache_store, 'API_CACHE_MAX_BYTES', 1024 * 1024)
    return backend


def test_api_cache_ttl_expiry(isolated_cache, monkeypatch):
    """TTL 内命中缓存，过期后重新回源并刷新缓存。"""
    clock = SimpleNamespace(now=1000.0)
    monkeypatch.setattr(cache_store, 'time', SimpleNamespace(time=lambda: clock.now))

    calls = []

    def fetch():
        calls.append(1)
        return {'version': len(calls)}

    key_parts = {'id': 'ttl-song'}
    first = cache_store.api_cached_fetch('netease_song_url', key_parts, 10, fetch)
    hit = cache_store.api_cached_fetch('netease_song_url', key_parts, 10, fetch)

    assert first == {'version': 1}
    assert hit == {'version': 1}
    assert len(calls) == 1

    clock.now = 1011.0
    refreshed = cache_store.api_cached_fetch('netease_song_url', key_parts, 10, fetch)

    assert refreshed == {'version': 2}
    assert len(calls) == 2


def test_api_cache_lru_cleanup_to_about_90_percent(isolated_cache):
    """超量时按最后访问时间从旧到新淘汰，清理到上限约 90% 以下。"""
    backend = isolated_cache
    for key, accessed_at in (('a', 10.0), ('b', 20.0), ('c', 30.0)):
        backend.set_api(f'api-{key}', 'x' * 400, 400, accessed_at, 1000.0)

    # 让 a 最近被访问，LRU 顺序变为 b -> c -> a
    backend.touch_api('api-a', 40.0)

    result = cache_store._cleanup_table_safe('api_cache', 1000, now=100.0)

    assert result['deleted_lru'] == 1
    assert result['bytes_after'] == 800
    assert backend.stats_table('api_cache') == (2, 800)
    assert backend.get_api('api-b') is None
    assert backend.get_api('api-a') is not None
    assert backend.get_api('api-c') is not None


def test_api_cache_refresh_bypasses_existing_entry(isolated_cache):
    """refresh=True 时不使用未过期旧值，强制回源并写入新值。"""
    calls = []

    def fetch():
        calls.append(1)
        return {'value': len(calls)}

    key_parts = {'id': 'refresh-song'}
    assert cache_store.api_cached_fetch('netease_song_url', key_parts, 600, fetch) == {'value': 1}
    assert cache_store.api_cached_fetch('netease_song_url', key_parts, 600, fetch) == {'value': 1}
    assert len(calls) == 1

    assert cache_store.api_cached_fetch(
        'netease_song_url', key_parts, 600, fetch, refresh=True
    ) == {'value': 2}
    assert len(calls) == 2
    assert cache_store.api_cached_fetch('netease_song_url', key_parts, 600, fetch) == {'value': 2}
    assert len(calls) == 2


def test_api_cache_isolated_by_account_slot(isolated_cache):
    """相同歌单/资源在不同账号槽位下使用不同缓存 key，不互相命中。"""
    calls = {'main': 0, 'sub1': 0}

    def fetch_main():
        calls['main'] += 1
        return {'owner': 'main', 'tracks': ['m1']}

    def fetch_sub():
        calls['sub1'] += 1
        return {'owner': 'sub1', 'tracks': ['s1']}

    main_parts = {'id': 'playlist-1', 'account': 'main:111'}
    sub_parts = {'id': 'playlist-1', 'account': 'sub1:222'}

    assert cache_store._api_key('netease_playlist', main_parts) != cache_store._api_key(
        'netease_playlist', sub_parts
    )

    main_result = cache_store.api_cached_fetch('netease_playlist', main_parts, 300, fetch_main)
    sub_result = cache_store.api_cached_fetch('netease_playlist', sub_parts, 300, fetch_sub)

    assert main_result == {'owner': 'main', 'tracks': ['m1']}
    assert sub_result == {'owner': 'sub1', 'tracks': ['s1']}
    assert calls == {'main': 1, 'sub1': 1}

    assert cache_store.api_cached_fetch('netease_playlist', main_parts, 300, fetch_main) == main_result
    assert calls == {'main': 1, 'sub1': 1}
