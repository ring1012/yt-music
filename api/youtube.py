import hashlib
import requests
from flask import Blueprint, request, jsonify, Response, stream_with_context
from urllib.parse import quote_plus
import core.config as config
import core.utils as utils
import json
from ytmusicapi import YTMusic
import time
import uuid

youtube_bp = Blueprint('youtube', __name__)

@youtube_bp.route('/get_youtube_url', methods=['GET'])
def get_youtube_url():
    vId = request.args.get('vId')
    if not vId:
        return jsonify({'error': 'Missing vId parameter'}), 400

    try:
        url, cached = utils.fetch_youtube_url(vId)
        return jsonify({'url': url, 'cached': cached}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@youtube_bp.route('/audio/play/<vId>.m4a', methods=['GET', 'HEAD'])
def play_audio(vId):
    try:
        t0 = time.time()

        url, cached = utils.fetch_youtube_url(vId)
        utils.log('debug', f"[play_audio] vId={vId} cached={cached} client_ip={request.remote_addr} method={request.method}")
        utils.log('debug', f"range={request.headers.get('Range')}")

        upstream_headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36',
            'Referer': 'https://www.youtube.com/',
            'Origin': 'https://www.youtube.com',
        }
        client_range = request.headers.get('Range')
        if client_range:
            upstream_headers['Range'] = client_range

        max_retries = 3
        r = None
        for attempt in range(1, max_retries + 1):
            if r:
                r.close()
            r = requests.get(url, stream=True, headers=upstream_headers, cookies=utils.cookies, timeout=60)
            upstream_elapsed = time.time() - t0
            utils.log('debug', f"[play_audio] attempt={attempt} status={r.status_code} elapsed={upstream_elapsed:.2f}s")

            if r.status_code == 200 or r.status_code == 206:
                break
            if r.status_code == 403 and attempt < max_retries:
                utils.log('warn', f"[play_audio] 收到 403，等待 2s 后 retry {attempt}/{max_retries}")
                time.sleep(2)
                continue
            utils.log('error', f"[play_audio] YouTube CDN 返回 {r.status_code}，放弃重试")
            break

        if r.status_code not in (200, 206):
            body_preview = r.content[:500] if r.content else "(empty)"
            utils.log('error', f"[play_audio] 非 200/206: status={r.status_code} body={body_preview}")
            return jsonify({
                'error': f'YouTube 返回状态码 {r.status_code}',
                'url_preview': url[:150] + "..." if len(url) > 150 else url,
                'upstream_status': r.status_code,
                'upstream_headers': dict(r.headers),
                'body_preview': body_preview.decode('utf-8', errors='replace') if isinstance(body_preview, bytes) else body_preview
            }), 502

        if request.method == 'HEAD':
            resp = Response(status=r.status_code)
            for h in ('Content-Type', 'Content-Length', 'Content-Range', 'Accept-Ranges', 'ETag', 'Last-Modified'):
                if h in r.headers:
                    resp.headers[h] = r.headers[h]
            resp.headers['Access-Control-Allow-Origin'] = '*'
            utils.log('warn',resp.headers['Content-Length'])
            return resp

        def generate():
            try:
                for chunk in r.iter_content(chunk_size=8192):
                    if chunk:
                        yield chunk
            finally:
                r.close()

        resp = Response(stream_with_context(generate()), status=r.status_code)
        if 'Content-Type' in r.headers:
            resp.headers['Content-Type'] = r.headers['Content-Type']
        for h in ('Content-Length', 'Content-Range', 'Accept-Ranges', 'ETag', 'Last-Modified'):
            if h in r.headers:
                resp.headers[h] = r.headers[h]
        utils.log('info',resp.headers['Content-Length'])
        resp.headers['Access-Control-Allow-Origin'] = '*'
        return resp
    except Exception as e:
        utils.log('error', f"[play_audio] Exception: {e}")
        return jsonify({'error': str(e)}), 500


@youtube_bp.route('/song/v2/play', methods=['GET', 'HEAD'])
def play_audio_v2():
    vId = request.args.get('id')
    if not vId:
        utils.log('warn', "[play_audio_v2] Missing id parameter")
        return jsonify({'error': 'Missing id parameter'}), 400

    utils.log('debug', f"[play_audio_v2] vId={vId} client_ip={request.remote_addr} method={request.method}")
    utils.log('debug', f"range={request.headers.get('Range')}")
    r1_headers = {}
    for k, v in request.headers.items():
        k_lower = k.lower()
        if k_lower.startswith('x-r1-'):
            r1_headers[k_lower] = v

    sorted_keys = sorted(r1_headers.keys())
    concat_values = "".join([r1_headers[k] for k in sorted_keys])

    string_to_sign = concat_values + config.SALT
    server_sign = hashlib.sha256(string_to_sign.encode('utf-8')).hexdigest()

    client_sign = request.headers.get("sign")
    if not client_sign or server_sign != client_sign:
        utils.log('warn', f"[play_audio_v2] Unauthorized vId={vId} client_sign={client_sign}")
        return jsonify({'error': 'Unauthorized'}), 401

    return play_audio(vId)


def _get_youtube_search_headers():
    return {
        "accept-language": "zh-CN,zh;q=0.9,en-US;q=0.8,en;q=0.7",
        "device-memory": "8",
        "sec-ch-dpr": "1.5",
        "sec-ch-ua": '"Chromium";v="146", "Not-A.Brand";v="24", "Google Chrome";v="146"',
        "sec-ch-ua-arch": '"x86"',
        "sec-ch-ua-bitness": '"64"',
        "sec-ch-ua-form-factors": '"Desktop"',
        "sec-ch-ua-full-version": '"146.0.7680.153"',
        "sec-ch-ua-full-version-list": '"Chromium";v="146.0.7680.153", "Not-A.Brand";v="24.0.0.0", "Google Chrome";v="146.0.7680.153"',
        "sec-ch-ua-mobile": "?0",
        "sec-ch-ua-model": '""',
        "sec-ch-ua-platform": '"Windows"',
        "sec-ch-ua-platform-version": '"19.0.0"',
        "sec-ch-ua-wow64": "?0",
        "sec-ch-viewport-width": "919",
        "upgrade-insecure-requests": "1",
        "user-agent": request.headers.get(
            "User-Agent",
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36"
        )
    }

@youtube_bp.route('/search/audio', methods=['GET'])
def youtube_search_proxy():
    keyword = request.args.get('keyword', '')
    suffix = request.args.get('suffix', '')
    search_query = f"{keyword} {suffix}".strip()

    url = f"{config.YOUTUBE_BASE}?search_query={quote_plus(search_query)}"

    headers = _get_youtube_search_headers()

    resp = requests.get(url, headers=headers, stream=True)

    excluded_headers = ['content-encoding', 'transfer-encoding', 'connection']
    response_headers = [(k, v) for k, v in resp.headers.items() if k.lower() not in excluded_headers]

    return Response(resp.content, status=resp.status_code, headers=response_headers)

@youtube_bp.route('/audio/v2/search', methods=['GET'])
def youtube_audio_search_v2():
    keyword = request.args.get('keyword', '').strip()
    suffix = request.args.get('suffix', '').strip()
    if not keyword:
        return jsonify({"count": 0, "musicinfo": []}), 200, {"x-r1-provider": "youtube", "x-r1-seed": config.NO_LINK}

    search_query = f"{keyword} {suffix}".strip()
    url = f"{config.YOUTUBE_BASE}?search_query={quote_plus(search_query)}"

    headers = _get_youtube_search_headers()

    retries = 3
    resp = None
    while retries > 0:
        try:
            resp = requests.get(url, headers=headers, timeout=15)
            resp.raise_for_status()
            break
        except Exception as e:
            retries -= 1
            if retries == 0:
                return jsonify({"error": str(e)}), 500
            time.sleep(1)

    try:
        html = resp.text

        # Extract ytInitialData
        start_marker = "var ytInitialData ="
        end_marker = "</script>"
        
        start_idx = html.find(start_marker)
        if start_idx == -1:
            return jsonify({"count": 0, "musicinfo": []}), 200, {"x-r1-provider": "youtube", "x-r1-seed": config.NO_LINK}
        
        start_idx += len(start_marker)
        end_idx = html.find(end_marker, start_idx)
        if end_idx == -1:
            return jsonify({"count": 0, "musicinfo": []}), 200, {"x-r1-provider": "youtube", "x-r1-seed": config.NO_LINK}

        yt_data_json = html[start_idx:end_idx].strip()
        if yt_data_json.endswith(";"):
            yt_data_json = yt_data_json[:-1]

        data = json.loads(yt_data_json)

        try:
            # Navigate to video list node
            contents = data.get("contents", {}).get("twoColumnSearchResultsRenderer", {}).get("primaryContents", {}).get("sectionListRenderer", {}).get("contents", [])
            if not contents:
                return jsonify({"count": 0, "musicinfo": []}), 200, {"x-r1-provider": "youtube", "x-r1-seed": config.NO_LINK}
            
            section = contents[0].get("itemSectionRenderer", {}).get("contents", [])
            
            music_info_list = []
            
            # Determine base URL for playback links
            edge_host = request.headers.get('real-edge-host')
            if edge_host:
                edge_host = edge_host.strip()
                base_url = edge_host if edge_host.startswith('http') else f"https://{edge_host}"
                base_url = base_url.rstrip('/')
            else:
                base_url = request.host_url.rstrip('/')

            for item in section:
                if "videoRenderer" not in item:
                    continue
                
                renderer = item["videoRenderer"]
                video_id = renderer.get("videoId", "")
                if not video_id:
                    continue
                
                # Title
                title_runs = renderer.get("title", {}).get("runs", [])
                title = utils.clean_and_simplify(title_runs[0].get("text", "")) if title_runs else ""
                
                # Artist (Channel Name)
                owner_runs = renderer.get("ownerText", {}).get("runs", [])
                artist = utils.clean_and_simplify(owner_runs[0].get("text", "")) if owner_runs else ""
                
                # Duration
                duration_str = renderer.get("lengthText", {}).get("simpleText", "")
                
                # Thumbnail
                thumbnails = renderer.get("thumbnail", {}).get("thumbnails", [])
                img_url = thumbnails[-1].get("url", "") if thumbnails else ""
                
                music_info_list.append({
                    "id": video_id,
                    "title": title,
                    "duration": utils.duration_to_seconds(duration_str),
                    "album": "",
                    "artist": artist,
                    "imgUrl": img_url,
                    "url": f"{base_url}/youtube/song/v2/play?id={video_id}"
                })

            result = {"count": len(music_info_list), "musicinfo": music_info_list}
            return jsonify(result), 200, {"x-r1-provider": "youtube", "x-r1-seed": config.NO_LINK}

        except Exception as e:
            utils.log('warn', f"[search] Parsing error: {e}")
            return jsonify({"count": 0, "musicinfo": []}), 200, {"x-r1-provider": "youtube", "x-r1-seed": config.NO_LINK}

    except Exception as e:
        return jsonify({"error": str(e)}), 500

@youtube_bp.route("/search/music", methods=["GET"])
def youtube_music_proxy():
    keyword = request.args.get("keyword", "").strip()
    if not keyword:
        return {"error": "keyword is required"}, 400

    payload = config.SAMPLE_PAYLOAD.replace("__KEYWORD__", keyword)

    headers = {
        "Content-Type": "application/json",
        "User-Agent": request.headers.get("User-Agent", "Mozilla/5.0")
    }

    resp = requests.post(config.MUSIC_SEARCH_URL, headers=headers, data=payload)

    excluded_headers = ['content-encoding', 'transfer-encoding', 'connection']
    response_headers = [(k, v) for k, v in resp.headers.items() if k.lower() not in excluded_headers]

    return Response(resp.content, status=resp.status_code, headers=response_headers)

@youtube_bp.route("/music/v2/search", methods=["GET"])
def youtube_music_search_v2():

    keyword = request.args.get("keyword", "").strip()
    if not keyword:
        return jsonify({"count": 0, "musicinfo": []}), 200, {"x-r1-provider": "youtube", "x-r1-seed": config.NO_LINK}

    results = []
    retries = 3
    while retries > 0:
        try:
            yt = YTMusic(language="en", location="HK")
            # Using search with songs filter
            results = yt.search(keyword, filter="songs", limit=80)
            break
        except Exception as e:
            retries -= 1
            if retries == 0:
                utils.log('error', f"[music/v2/search] YTMusic search error: {e}")
                return jsonify({"count": 0, "musicinfo": []}), 400, {"x-r1-provider": "youtube", "x-r1-seed": config.NO_LINK}
            time.sleep(1)

    try:
        music_info_list = []
        
        # Determine base URL for playback links
        edge_host = request.headers.get('real-edge-host')
        if edge_host:
            edge_host = edge_host.strip()
            base_url = edge_host if edge_host.startswith('http') else f"https://{edge_host}"
            base_url = base_url.rstrip('/')
        else:
            base_url = request.host_url.rstrip('/')

        for item in results:
            if item.get('resultType') != 'song':
                continue
                
            video_id = item.get('videoId')
            if not video_id:
                continue
            
            # Map the clean_and_simplify function to title, album and artist
            title = utils.clean_and_simplify(item.get('title', ''))
            
            album_info = item.get('album')
            album_name = utils.clean_and_simplify(album_info.get('name', '')) if album_info else ""
            
            artists = item.get('artists', [])
            artist_name = utils.clean_and_simplify(artists[0].get('name', '')) if artists else "Unknown"
            
            thumbnails = item.get('thumbnails', [])
            img_url = thumbnails[-1].get('url', '') if thumbnails else ""
            
            # Prefer duration_seconds if available, fallback to parsing duration string
            duration_sec = item.get('duration_seconds')
            if duration_sec is None:
                duration_sec = utils.duration_to_seconds(item.get('duration', ''))
            
            music_info_list.append({
                "id": video_id,
                "title": title,
                "duration": duration_sec,
                "album": album_name,
                "artist": artist_name,
                "imgUrl": img_url,
                "url": f"{base_url}/youtube/song/v2/play?id={video_id}&lyricsType=youtube"
            })

        result = {"count": len(music_info_list), "musicinfo": music_info_list}
        return jsonify(result), 200, {"x-r1-provider": "youtube", "x-r1-seed": config.NO_LINK}

    except Exception as e:
        utils.log('error', f"[music/v2/search] Exception: {e}")
        return jsonify({"count": 0, "musicinfo": []}), 400, {"x-r1-provider": "youtube", "x-r1-seed": config.NO_LINK}

@youtube_bp.route("/music/getlyric", methods=["GET"])
def youtube_music_get_lyric():
    video_id = request.args.get("videoId")
    if not video_id:
        return jsonify({"code": 400, "msg": "videoId is required"}), 400

    # 1. Get watch playlist to find lyrics browseId
    playlist = None
    retries = 3
    yt = None
    while retries > 0:
        try:
            if yt is None:
                yt = YTMusic(language="zh_CN")
            playlist = yt.get_watch_playlist(video_id)
            break
        except Exception as e:
            yt = None  # 失败了清空，下次重试会重新 new
            retries -= 1
            if retries == 0:
                utils.log('error', f"[getlyric] get_watch_playlist error: {e}")
                return jsonify({"code": 500, "msg": str(e)}), 500
            time.sleep(1)

    lyrics_id = playlist.get('lyrics')
    if not lyrics_id:
        return jsonify({"code": 500, "msg": "找不到歌词"}), 500

    # 2. Get actual lyrics with timestamps
    lyrics_data = None
    retries = 3
    # 这里不需要重置 yt，除非第二次请求也失败
    while retries > 0:
        try:
            if yt is None:
                yt = YTMusic(language="zh_CN")
            lyrics_data = yt.get_lyrics(lyrics_id, True)
            break
        except Exception as e:
            yt = None  # 失败了清空，下次重试会重新 new
            retries -= 1
            if retries == 0:
                utils.log('error', f"[getlyric] get_lyrics error: {e}")
                return jsonify({"code": 500, "msg": str(e)}), 500
            time.sleep(1)

    try:
        raw_lyrics = lyrics_data.get('lyrics', [])
        
        if not isinstance(raw_lyrics, list) or not raw_lyrics:
            return jsonify({"code": 500, "msg": "找不到歌词"}), 500

        lrc_list = []
        for line in raw_lyrics:
            # Mapping LyricLine(text, start_time, end_time, id) to desired format
            # Using getattr for potential object attributes, fallback to dict get
            text = getattr(line, 'text', '') if not isinstance(line, dict) else line.get('text', '')
            start_time = getattr(line, 'start_time', 0) if not isinstance(line, dict) else line.get('start_time', 0)
            
            lrc_list.append({
                "lineLyric": text,
                "time": str(start_time / 1000.0)
            })

        response = {
            "code": 200,
            "msg": "success",
            "reqId": uuid.uuid4().hex,
            "data": {
                "lrclist": lrc_list
            },
            "profileId": "site",
            "curTime": int(time.time() * 1000),
            "success": True
        }
        return jsonify(response), 200

    except Exception as e:
        utils.log('error', f"[getlyric] Exception: {e}")
        return jsonify({"code": 500, "msg": str(e)}), 500
