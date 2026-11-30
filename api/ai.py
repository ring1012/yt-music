from flask import Blueprint, request, Response
import core.config as config
import core.utils as utils

ai_bp = Blueprint('ai', __name__)

@ai_bp.route('/ai', defaults={'path': ''}, methods=['GET'])
@ai_bp.route('/ai/<path:path>', methods=['GET'])
def proxy_ai(path):
    key = request.args.get("userInput")
    data = config.POST_CACHE.get(key)
    if not data:
        return {"error": "data expired"}, 410

    original_body = data["body"]
    original_query = data["query"]
    cached_headers = data.get("headers", {})
    realHost = original_body.pop('real', None)

    resp = utils.call_real_api(realHost, path, original_query, original_body, cached_headers)
    excluded_headers = ['content-encoding', 'transfer-encoding', 'connection']
    response_headers = [(name, value) for name, value in resp.raw.headers.items()
                        if name.lower() not in excluded_headers]

    return Response(resp.content, resp.status_code, response_headers)
