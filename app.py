import requests
from flask import Flask, request, Response
import core.config as config
import core.utils as utils
from api.youtube import youtube_bp
from api.ai import ai_bp

app = Flask(__name__)

# Register Blueprints
app.register_blueprint(youtube_bp, url_prefix='/youtube')
app.register_blueprint(ai_bp)

@app.route('/', defaults={'path': ''}, methods=['POST']) 
@app.route('/<path:path>', methods=['POST'])
def catch_all_post(path):
    incoming_body = request.json or {}
    incoming_query = dict(request.args)

    userInput = None
    for c in incoming_body.get('contents', []):
        if c.get('role') == 'user' and c.get('parts'):
            text = c['parts'][0].get('text')
            if text:
                userInput = text
                break
    if userInput is None:
        for c in incoming_body.get('messages', []):
            if c.get('role') == 'user' and c.get('content'):
                text = c.get('content')
                if text:
                    userInput = text
                    break

    google_headers = {
        k: v for k, v in request.headers.items() if k.lower() not in ['host', 'content-length']
    }

    if userInput and "现在" in userInput:
        print("命中关键词：现在 → 不缓存，直接请求 AI API")
        realHost = incoming_body.pop('real', None)
        resp = utils.call_real_api(realHost, path, incoming_query, incoming_body, google_headers)
        excluded_headers = ['content-encoding', 'transfer-encoding', 'connection']
        response_headers = [(name, value) for name, value in resp.raw.headers.items()
                            if name.lower() not in excluded_headers]

        return Response(resp.content, resp.status_code, response_headers)

    config.POST_CACHE[userInput] = {
        "body": incoming_body,
        "query": incoming_query,
        "headers": google_headers
    }

    ai_cdn_url = f"{config.CACHE_SVC}/ai/{path}?userInput={userInput}"
    resp = requests.get(ai_cdn_url, timeout=60)
    excluded_headers = ['content-encoding', 'transfer-encoding', 'connection']
    response_headers = [(name, value) for name, value in resp.raw.headers.items()
                        if name.lower() not in excluded_headers]

    return Response(resp.content, resp.status_code, response_headers)

if __name__ == '__main__':
    app.run(host='::', port=8000)
