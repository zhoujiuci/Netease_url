"""文件名安全处理工具。

统一处理非法字符，并按 UTF-8 字节限制文件名长度，避免中文/emoji 文件名超过
Linux 文件系统 255 字节限制。上限预留 8 字节给下载器写元数据时生成的
``.tagging`` 临时文件。
"""

from __future__ import annotations

import re

MAX_FILENAME_BYTES = 247  # 255 - len(".tagging")
_INVALID_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')


def sanitize_filename_text(text: object) -> str:
    """替换文件名非法字符并去掉首尾空格/点，空结果回退为 unknown。"""
    cleaned = _INVALID_FILENAME_CHARS.sub('_', str(text or ''))
    return cleaned.strip(' .') or 'unknown'


def truncate_utf8(text: str, max_bytes: int) -> str:
    """按 UTF-8 字节截断字符串，不截断多字节字符。"""
    if max_bytes <= 0:
        return ''
    encoded = text.encode('utf-8')
    if len(encoded) <= max_bytes:
        return text
    truncated = encoded[:max_bytes].decode('utf-8', errors='ignore')
    return truncated.rstrip(' .')


def _normalize_extension(ext: object) -> str:
    """规范化扩展名，返回带前导点的小写扩展名。"""
    value = str(ext or '').strip().strip('.').strip()
    value = _INVALID_FILENAME_CHARS.sub('', value).replace(' ', '')
    return f'.{value.lower()}' if value else ''


def _sanitize_suffix(suffix: object) -> str:
    """清理文件名后缀（如 `` [lossless]``），保留原有前后空格布局。"""
    if not suffix:
        return ''
    cleaned = _INVALID_FILENAME_CHARS.sub('_', str(suffix))
    return cleaned.rstrip(' .')


def build_safe_filename(
    name: object,
    ext: object = '',
    suffix: object = '',
    max_bytes: int = MAX_FILENAME_BYTES,
) -> str:
    """生成安全且不超过 UTF-8 字节上限的文件名。

    Args:
        name: 文件名主体（歌名/歌手等）。
        ext: 扩展名，可带或不带前导点，如 ``flac`` 或 ``.flac``。
        suffix: 需要保留的尾部标记，如 ``" [lossless]"``。
        max_bytes: 文件名字节上限，默认 247（为 ``.tagging`` 预留 8 字节）。
    """
    extension = _normalize_extension(ext)
    safe_suffix = _sanitize_suffix(suffix)
    reserved = safe_suffix + extension
    reserved_bytes = len(reserved.encode('utf-8'))

    # 极端情况：扩展名/后缀本身已经接近上限，优先保证返回安全长度
    if reserved_bytes >= max_bytes:
        safe_suffix = ''
        extension = truncate_utf8(extension, max(0, max_bytes - 1))
        reserved = extension
        reserved_bytes = len(reserved.encode('utf-8'))

    stem_budget = max(1, max_bytes - reserved_bytes)
    stem = sanitize_filename_text(name)
    stem = truncate_utf8(stem, stem_budget).rstrip(' .')
    if not stem:
        stem = truncate_utf8('unknown', stem_budget) or 'u'

    result = f"{stem}{safe_suffix}{extension}"
    # 兜底：确保总字节数绝不超过上限
    while len(result.encode('utf-8')) > max_bytes and len(stem) > 1:
        stem = truncate_utf8(stem, len(stem.encode('utf-8')) - 1).rstrip(' .') or 'u'
        result = f"{stem}{safe_suffix}{extension}"
    return result