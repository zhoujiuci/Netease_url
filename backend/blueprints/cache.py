from __future__ import annotations

from flask import Blueprint, Response, request

from cache_store import cache_stats, get_or_fetch_image, is_allowed_image_url
from services import APIResponse, api_service

bp = Blueprint('cache', __name__)


@bp.route('/api/image-cache', methods=['GET'])
def image_cache_proxy():
    """头像/封面图片缓存：首次下载写入缓存数据库，后续直接从缓存返回。"""
    url = request.args.get('url', '')
    source = request.args.get('source', 'netease')
    kind = request.args.get('kind', 'cover')
    if not is_allowed_image_url(url):
        return Response(status=404)
    result = get_or_fetch_image(url, source=source, kind=kind)
    if not result:
        return Response(status=404)
    data, content_type, cache_status = result
    max_age = 7 * 24 * 3600 if str(kind).lower() == 'avatar' else 30 * 24 * 3600
    try:
        resp = Response(data, mimetype=content_type)
    except Exception as exc:
        api_service.logger.exception(f"发送缓存图片失败: {exc}")
        return Response(status=404)
    resp.headers['Cache-Control'] = f'public, max-age={max_age}'
    resp.headers['X-Image-Cache'] = cache_status
    return resp


@bp.route('/api/cache/stats', methods=['GET'])
def cache_stats_view():
    """查看缓存占用情况（默认 SQLite，配置 MySQL 后显示 MySQL；图片上限默认 1GB）。"""
    return APIResponse.success(cache_stats(), "获取缓存状态成功")
