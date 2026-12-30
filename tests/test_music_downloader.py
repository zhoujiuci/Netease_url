"""下载器测试：本地 HTTP 下载、内存下载、进度查询与异常日志。"""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest

import music_downloader
from music_downloader import MusicDownloader, MusicInfo

AUDIO_BYTES = b'ID3' + b'\x00' * 1024 + b'test-audio-payload'


@pytest.fixture()
def local_server():
    """提供音频成功响应与 500 响应，测试下载器不访问真实外网。"""

    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'

        def do_GET(self):
            if self.path.startswith('/audio.mp3'):
                body = AUDIO_BYTES
                self.send_response(200)
                self.send_header('Content-Type', 'audio/mpeg')
            elif self.path.startswith('/fail'):
                body = b'server error'
                self.send_response(500)
                self.send_header('Content-Type', 'text/plain')
            else:
                body = b'not found'
                self.send_response(404)
                self.send_header('Content-Type', 'text/plain')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format, *args):
            return

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    server.handle_error = lambda request, client_address: None  # 客户端主动断开时忽略测试服务器噪声
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f'http://127.0.0.1:{server.server_address[1]}'
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def _make_info(download_url: str, **overrides) -> MusicInfo:
    values = {
        'id': 1001,
        'name': '测试歌曲',
        'artists': '测试歌手',
        'album': '测试专辑',
        'pic_url': '',
        'duration': 30,
        'track_number': 1,
        'download_url': download_url,
        'file_type': 'mp3',
        'file_size': len(AUDIO_BYTES),
        'quality': 'lossless',
        'lyric': '',
        'tlyric': '',
    }
    values.update(overrides)
    return MusicInfo(**values)


@pytest.fixture()
def downloader(tmp_path, monkeypatch):
    import shutil

    # 不让测试环境依赖 ffmpeg，也不真正执行元数据写入
    monkeypatch.setattr(shutil, 'which', lambda name: None)
    instance = MusicDownloader(download_dir=str(tmp_path))
    monkeypatch.setattr(instance, '_write_metadata_with_ffmpeg', lambda *args, **kwargs: True)
    return instance


def test_download_music_file_streams_audio_to_disk(downloader, local_server, monkeypatch):
    info = _make_info(f'{local_server}/audio.mp3')
    monkeypatch.setattr(downloader, 'get_music_info', lambda *args, **kwargs: info)

    result = downloader.download_music_file(1001, 'lossless')

    assert result.success is True
    path = Path(result.file_path)
    assert path.parent == downloader.download_dir
    assert path.read_bytes() == AUDIO_BYTES
    assert result.file_size == len(AUDIO_BYTES)


def test_download_music_file_skips_existing_file(downloader, monkeypatch):
    info = _make_info('http://127.0.0.1:9/should-not-request.mp3')
    monkeypatch.setattr(downloader, 'get_music_info', lambda *args, **kwargs: info)
    existing = downloader._build_file_path(info)
    existing.write_bytes(b'existing-file')

    result = downloader.download_music_file(1001, 'lossless')

    assert result.success is True
    assert result.file_path == str(existing)
    assert existing.read_bytes() == b'existing-file'


def test_download_music_to_memory_returns_bytes(downloader, local_server, monkeypatch):
    info = _make_info(f'{local_server}/audio.mp3')
    monkeypatch.setattr(downloader, 'get_music_info', lambda *args, **kwargs: info)

    ok, buffer, returned_info = downloader.download_music_to_memory(1001, 'lossless')

    assert ok is True
    assert buffer.getvalue() == AUDIO_BYTES
    assert returned_info.id == 1001


def test_download_music_file_returns_failure_on_http_error(downloader, local_server, monkeypatch):
    info = _make_info(f'{local_server}/fail')
    monkeypatch.setattr(downloader, 'get_music_info', lambda *args, **kwargs: info)

    result = downloader.download_music_file(1001, 'lossless')

    assert result.success is False
    assert '下载请求失败' in result.error_message


def test_download_progress_and_error_logging(downloader, monkeypatch):
    info = _make_info('http://127.0.0.1:9/audio.mp3', file_size=len(AUDIO_BYTES))
    monkeypatch.setattr(downloader, 'get_music_info', lambda *args, **kwargs: info)
    path = downloader._build_file_path(info)

    path.write_bytes(AUDIO_BYTES[:100])
    partial = downloader.get_download_progress(1001, 'lossless')
    assert partial['completed'] is False
    assert partial['current_size'] == 100
    assert 0 < partial['progress'] < 100

    path.write_bytes(AUDIO_BYTES)
    complete = downloader.get_download_progress(1001, 'lossless')
    assert complete['completed'] is True
    assert complete['progress'] == 100

    logged = []
    monkeypatch.setattr(music_downloader.logger, 'exception', lambda message, *args, **kwargs: logged.append(message))
    monkeypatch.setattr(downloader, 'get_music_info', lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError('boom')))
    failed = downloader.get_download_progress(1001, 'lossless')
    assert failed['error'] == 'boom'
    assert failed['progress'] == 0
    assert failed['completed'] is False
    assert logged == ['查询下载进度失败: music_id=%s quality=%s']


def test_build_file_path_truncates_long_utf8_name(downloader):
    info = _make_info(
        'http://127.0.0.1/audio.flac',
        name='超长歌名' * 120,
        artists='测试歌手',
        file_type='flac',
    )

    path = downloader._build_file_path(info)

    assert len(path.name.encode('utf-8')) <= 247
    assert path.name.endswith('.flac')
