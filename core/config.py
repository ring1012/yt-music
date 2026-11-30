import os
import sys
from cachetools import TTLCache

CACHE_TTL = 3600
cache = TTLCache(maxsize=1000, ttl=CACHE_TTL)
POST_CACHE = TTLCache(maxsize=1000, ttl=5)

# 所有路径都相对于项目根目录（core/config.py 的上级目录），不写死机器路径
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DENO_PATH = os.path.join(BASE_DIR, 'deno')
COOKIE_FILE = os.path.join(BASE_DIR, 'youtube.txt')

# yt-dlp 由 requirements.txt 的 yt-dlp[default] 安装，用当前解释器以模块方式调用，不需要写路径
YT_DLP_CMD = [sys.executable, '-m', 'yt_dlp']

DEBUG = True
#DEBUG = os.environ.get('YT_DEBUG', '').lower() in ('1', 'true', 'yes')

SALT = "不要盗链！"
NO_LINK = "5LiN6KaB55uX6ZO+fg=="

CACHE_SVC = "https://yt.hutang.cloudns.be"
YOUTUBE_BASE = "https://www.youtube.com/results"
MUSIC_SEARCH_URL = "https://music.youtube.com/youtubei/v1/search?prettyPrint=false"

SAMPLE_PAYLOAD = """{"context":{"client":{"hl":"en","gl":"SG","remoteHost":"202.6.40.167","deviceMake":"Apple","deviceModel":"","visitorData":"Cgs4QXVOYVV4OUp0TSj28rfABjIKCgJDThIEGgAgSA%3D%3D","userAgent":"Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/135.0.0.0 Safari/537.36,gzip(gfe)","clientName":"WEB_REMIX","clientVersion":"1.20250423.01.00","osName":"Macintosh","osVersion":"10_15_7","originalUrl":"https://music.youtube.com/search?q=%E5%91%A8%E6%9D%B0%E4%BC%A6","platform":"DESKTOP","clientFormFactor":"UNKNOWN_FORM_FACTOR"}},"query":"__KEYWORD__","params":"EgWKAQIIAWoSEAMQBBAJEA4QChAFEBEQEBAV"}"""
