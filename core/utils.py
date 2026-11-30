import os
import sys
import subprocess
import shlex
import requests
import re
import zhconv
import time
from threading import Lock
from functools import lru_cache
from urllib.parse import urlparse, urlencode
import core.config as config

cookies = {}  # 全局 cookie 缓存

def log(level, msg):
    if level == 'error':
        print(f"[E] {msg}", file=sys.stderr, flush=True)
    elif level == 'warn':
        print(f"[W] {msg}", file=sys.stderr, flush=True)
    elif level == 'info':
        print(f"[I] {msg}", file=sys.stderr, flush=True)
    elif level == 'debug' and config.DEBUG:
        print(f"[D] {msg}", file=sys.stderr, flush=True)

@lru_cache(maxsize=None)
def _lock_for(vId: str) -> Lock:
    return Lock()

def load_cookies(cookie_file=config.COOKIE_FILE):
    global cookies
    if not os.path.exists(cookie_file):
        log('warn', f"cookie 文件不存在: {cookie_file}")
        return

    try:
        count = 0
        domains = set()
        with open(cookie_file, "r", encoding="utf-8") as f:
            for line in f:
                if not line.strip() or line.startswith("#"):
                    continue
                parts = line.strip().split("\t")
                if len(parts) >= 7:
                    domain = parts[0]
                    name, value = parts[-2], parts[-1]
                    cookies[name] = value
                    domains.add(domain)
                    count += 1
        log('info', f"成功加载 {count} 个 cookie，域名: {domains}")
    except Exception as e:
        log('error', f"读取 cookie 文件失败: {e}")

load_cookies()

def _load_youtube_url(vId: str):
    cmd = (
        *config.YT_DLP_CMD,
        f"--cookies {config.COOKIE_FILE} "
        f"-v "
        f"-f 140/bestaudio "
        f"--retries 5 "
        f"--quiet --no-warnings "
        f"--get-url https://www.youtube.com/watch?v={vId} "
        f"--js-runtimes deno:{config.DENO_PATH} "
        f"--remote-components ejs:github "
    )

    t0 = time.time()
    try:
        process = subprocess.run(shlex.split(cmd), capture_output=True, text=True, timeout=30)
    except FileNotFoundError:
        log('error', f"yt-dlp 未找到，PATH={os.environ.get('PATH', '')}")
        raise
    except Exception as e:
        log('error', f"subprocess.run 异常: {e}")
        raise

    elapsed = time.time() - t0

    url = process.stdout.strip()
    stderr_tail = process.stderr.strip()[-2000:] if process.stderr.strip() else "(empty)"

    log('debug', f"[yt-dlp] vId={vId} elapsed={elapsed:.2f}s returncode={process.returncode}")
    log('debug', f"[yt-dlp] stdout: {url[:200] if url else '(empty)'}")
    log('debug', f"[yt-dlp] stderr (tail 2000): {stderr_tail}")

    if url:
        return url
    else:
        log('error', f"[yt-dlp] URL not found: rc={process.returncode}, stderr={stderr_tail[-500:]}")
        raise ValueError(f"URL not found in yt-dlp output (rc={process.returncode})")

def fetch_youtube_url(vId: str):
    url = config.cache.get(vId)
    if url is not None:
        log('debug', f"[cache] HIT: {vId}")
        return url, True

    lock = _lock_for(vId)
    with lock:
        url = config.cache.get(vId)
        if url is not None:
            log('debug', f"[cache] HIT (double-check): {vId}")
            return url, True

        log('debug', f"[cache] MISS: {vId}")
        url = _load_youtube_url(vId)
        config.cache[vId] = url
        log('debug', f"[cache] SET: {vId}")
        return url, False

def call_real_api(realHost, path, query, body, headers):
    # 默认 Google API
    base = realHost or "https://generativelanguage.googleapis.com"

    # realHost 有值 → 只提取协议 + host
    if realHost:
        parsed = urlparse(realHost)
        if parsed.scheme and parsed.netloc:
            base = f"{parsed.scheme}://{parsed.netloc}"
        else:
            # 没写协议的情况，自动补 https://
            base = f"https://{realHost.strip('/') }"

    target_url = f"{base}/{path}"
    log('debug', f"[ai] real call: {target_url}")
    if query:
        target_url += "?" + urlencode(query)

    resp = requests.post(target_url, headers=headers, json=body, timeout=60)
    return resp

def duration_to_seconds(duration_str):
    """
    Convert duration string (e.g., "3:44", "1:23:45") to total seconds (int).
    """
    if not duration_str:
        return 0
    try:
        parts = list(map(int, duration_str.split(':')))
        seconds = 0
        for i, part in enumerate(reversed(parts)):
            seconds += part * (60 ** i)
        return seconds
    except (ValueError, TypeError):
        return 0

def clean_and_simplify(text):
    """
    Convert text to Simplified Chinese and filter characters based on specified ranges.
    """
    if not text:
        return ""

    # 1. Convert to Simplified Chinese
    text = zhconv.convert(text, 'zh-hans')

    # 2. Filter characters based on the provided regex range
    # Java range: [^\u4e00-\u9fa5\uFF00-\uFFEF\u3000-\u303F\u0020-\u007E\u00A0-\u00FF\u2000-\u206F]
    pattern = r"[^\u4e00-\u9fa5\uff00-\uffef\u3000-\u303f\u0020-\u007e\u00a0-\u00ff\u2000-\u206f]"
    return re.sub(pattern, "", text)
