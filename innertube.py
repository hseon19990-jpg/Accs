import time
import hashlib
import re
import requests

CLIENT_VERSION = "2.20240726.00.00"
TV_CLIENT_VERSION = "7.20240724.10.00"
DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)
CONSENT_COOKIE = "CONSENT=YES+cb.20210328-17-p0.en+FX+123"


def extract_sapisid(cookie_str: str) -> str:
    for part in cookie_str.split(";"):
        k, _, v = part.strip().partition("=")
        if k.strip() in ("SAPISID", "__Secure-3PAPISID", "__Secure-1PAPISID"):
            return v.strip()
    raise ValueError("SAPISID / __Secure-3PAPISID / __Secure-1PAPISID not found")


def extract_visitor_data(cookie_str: str) -> str:
    for part in cookie_str.split(";"):
        k, _, v = part.strip().partition("=")
        if k.strip() == "VISITOR_INFO1_LIVE":
            return v.strip()
    return ""


def sapisidhash(sapisid: str) -> str:
    ts = str(int(time.time()))
    origin = "https://www.youtube.com"
    raw = f"{ts} {sapisid} {origin}"
    digest = hashlib.sha1(raw.encode()).hexdigest()
    return f"SAPISIDHASH {ts}_{digest}"


def _proxies(proxy_url):
    if not proxy_url:
        return None
    return {"http": proxy_url, "https": proxy_url}


def _context(client_name="WEB", visitor_data=""):
    if client_name == "TVHTML5":
        ctx = {
            "client": {
                "clientName": "TVHTML5",
                "clientVersion": TV_CLIENT_VERSION,
                "hl": "en",
                "gl": "US",
            }
        }
    elif client_name == "ANDROID":
        ctx = {
            "client": {
                "clientName": "ANDROID",
                "clientVersion": "19.09.37",
                "androidSdkVersion": 30,
                "hl": "en",
                "gl": "US",
            }
        }
    else:
        ctx = {
            "client": {
                "clientName": "WEB",
                "clientVersion": CLIENT_VERSION,
                "hl": "en",
                "gl": "US",
            }
        }

    if visitor_data:
        ctx["client"]["visitorData"] = visitor_data
    return ctx


def _headers(account, origin, referer, extra=None):
    cookie = account["cookie"]
    ua = account.get("user_agent") or DEFAULT_UA
    authuser = str(account.get("authuser", "0"))
    sapisid = extract_sapisid(cookie)
    visitor = extract_visitor_data(cookie)

    headers = {
        "Cookie": cookie,
        "Authorization": sapisidhash(sapisid),
        "X-Goog-AuthUser": authuser,
        "X-Origin": origin,
        "Origin": origin,
        "Referer": referer,
        "User-Agent": ua,
        "Accept-Encoding": "gzip, deflate",
        "X-YouTube-Client-Name": "1",
        "X-YouTube-Client-Version": CLIENT_VERSION,
    }

    if visitor:
        headers["X-Goog-Visitor-Id"] = visitor

    if extra:
        headers.update(extra)
    return headers


def _resolve_once(url: str, query: str, proxy_url: str = None):
    proxies = _proxies(proxy_url)

    # 0) إذا الرابط نفسه يحتوي على /channel/UC...
    m_direct = re.search(r"/channel/(UC[a-zA-Z0-9_-]{22})", url)
    if m_direct:
        return m_direct.group(1)

    # 1) InnerTube navigation/resolve_url (WEB)
    try:
        r = requests.post(
            "https://www.youtube.com/youtubei/v1/navigation/resolve_url?prettyPrint=false",
            json={
                "context": _context("WEB"),
                "url": url,
            },
            headers={
                "User-Agent": DEFAULT_UA,
                "Content-Type": "application/json",
                "Accept-Encoding": "gzip, deflate",
                "Cookie": CONSENT_COOKIE,
                "X-YouTube-Client-Name": "1",
                "X-YouTube-Client-Version": CLIENT_VERSION,
            },
            proxies=proxies,
            timeout=20,
        )
        if r.status_code == 200:
            data = r.json()
            bid = (
                data.get("endpoint", {})
                .get("browseEndpoint", {})
                .get("browseId", "")
            )
            if bid.startswith("UC"):
                return bid
            m = re.search(r'(UC[a-zA-Z0-9_-]{22})', r.text)
            if m:
                return m.group(1)
    except Exception:
        pass

    # 2) InnerTube search (يرجع channelId من البحث)
    try:
        q = query.lstrip("@") if query.startswith("@") else query
        r = requests.post(
            "https://www.youtube.com/youtubei/v1/search?prettyPrint=false",
            json={
                "context": _context("ANDROID"),
                "query": q,
            },
            headers={
                "User-Agent": DEFAULT_UA,
                "Content-Type": "application/json",
                "Accept-Encoding": "gzip, deflate",
                "Cookie": CONSENT_COOKIE,
            },
            proxies=proxies,
            timeout=20,
        )
        if r.status_code == 200:
            m = re.search(
                r'"channelRenderer".*?"channelId":"(UC[a-zA-Z0-9_-]{22})"',
                r.text,
            )
            if m:
                return m.group(1)
            m = re.search(r'"channelId":"(UC[a-zA-Z0-9_-]{22})"', r.text)
            if m:
                return m.group(1)
    except Exception:
        pass

    # 3) HTML fallback
    try:
        r = requests.get(
            url,
            headers={
                "User-Agent": DEFAULT_UA,
                "Accept-Language": "en-US,en;q=0.9",
                "Accept-Encoding": "gzip, deflate",
                "Cookie": CONSENT_COOKIE,
            },
            proxies=proxies,
            timeout=20,
        )
        if r.status_code == 200:
            m = re.search(r'"channelId":"(UC[a-zA-Z0-9_-]{22})"', r.text)
            if m:
                return m.group(1)
            m = re.search(r'"externalId":"(UC[a-zA-Z0-9_-]{22})"', r.text)
            if m:
                return m.group(1)
    except Exception:
        pass

    return None


def resolve_channel_id(target: str, proxy_url: str = None) -> str:
    target = target.strip()

    if re.fullmatch(r"UC[a-zA-Z0-9_-]{22}", target):
        return target

    if target.startswith("@"):
        url = f"https://www.youtube.com/{target}"
        query = target
    elif target.startswith("http"):
        url = target
        m = re.search(r"@([A-Za-z0-9_.-]+)", target)
        if m:
            query = f"@{m.group(1)}"
        else:
            query = target
    else:
        url = f"https://www.youtube.com/@{target}"
        query = target

    # بدون بروكسي أولاً
    res = _resolve_once(url, query, None)
    if res:
        return res

    # عبر البروكسي إذا متوفر
    if proxy_url:
        res = _resolve_once(url, query, proxy_url)
        if res:
            return res

    raise ValueError(
        "تعذر استخراج Channel ID من الرابط. جرب ترسل @handle أو UC... مباشرة"
    )


def extract_video_id(target: str) -> str:
    target = target.strip()

    if re.fullmatch(r"[A-Za-z0-9_-]{11}", target):
        return target

    patterns = [
        r"(?:v=|/shorts/|youtu\.be/|/embed/)([A-Za-z0-9_-]{11})",
    ]
    for p in patterns:
        m = re.search(p, target)
        if m:
            return m.group(1)

    raise ValueError("لم أتعرف على Video ID من الرابط")


def subscribe_account(account: dict, channel_id: str, proxy_url: str = None):
    visitor = extract_visitor_data(account["cookie"])
    headers = _headers(
        account,
        "https://www.youtube.com",
        f"https://www.youtube.com/channel/{channel_id}",
        {"Content-Type": "application/json"},
    )
    body = {
        "context": _context("WEB", visitor),
        "channelIds": [channel_id],
    }
    r = requests.post(
        "https://www.youtube.com/youtubei/v1/subscription/subscribe?prettyPrint=false",
        headers=headers,
        json=body,
        proxies=_proxies(proxy_url),
        timeout=20,
    )
    return r.status_code == 200, r.status_code, r.text[:250]


def like_video(account: dict, video_id: str, proxy_url: str = None):
    visitor = extract_visitor_data(account["cookie"])
    headers = _headers(
        account,
        "https://www.youtube.com",
        f"https://www.youtube.com/watch?v={video_id}",
        {"Content-Type": "application/json"},
    )
    body = {
        "context": _context("WEB", visitor),
        "target": {"videoId": video_id},
    }
    r = requests.post(
        "https://www.youtube.com/youtubei/v1/like/like?prettyPrint=false",
        headers=headers,
        json=body,
        proxies=_proxies(proxy_url),
        timeout=20,
    )
    return r.status_code == 200, r.status_code, r.text[:250]


def _tracking_url(pt: dict, key: str):
    v = pt.get(key)
    if isinstance(v, dict):
        return v.get("baseUrl")
    if isinstance(v, str):
        return v
    return None


def watch_video(account: dict, video_id: str, proxy_url: str = None, watch_seconds: int = 10):
    visitor = extract_visitor_data(account["cookie"])
    headers = _headers(
        account,
        "https://www.youtube.com",
        f"https://www.youtube.com/watch?v={video_id}",
        {"Content-Type": "application/json"},
    )
    body = {
        "context": _context("WEB", visitor),
        "videoId": video_id,
        "playbackContext": {
            "contentPlaybackContext": {
                "html5Preference": "HTML5_PREF_WANTS"
            }
        },
    }
    r = requests.post(
        "https://www.youtube.com/youtubei/v1/player?prettyPrint=false",
        headers=headers,
        json=body,
        proxies=_proxies(proxy_url),
        timeout=20,
    )

    if r.status_code != 200:
        return False, r.status_code, r.text[:250]

    try:
        data = r.json()
    except Exception:
        return True, 200, "player OK (no json)"

    pt = data.get("playbackTracking", {}) or {}
    playback_url = _tracking_url(pt, "videostatsPlaybackUrl")
    watchtime_url = _tracking_url(pt, "videostatsWatchtimeUrl")

    if not playback_url:
        return True, 200, "player OK but no playbackTracking"

    get_headers = _headers(
        account,
        "https://www.youtube.com",
        f"https://www.youtube.com/watch?v={video_id}",
    )

    try:
        requests.get(
            playback_url,
            headers=get_headers,
            proxies=_proxies(proxy_url),
            timeout=20,
        )
        time.sleep(max(1, int(watch_seconds)))
        if watchtime_url:
            requests.get(
                watchtime_url,
                headers=get_headers,
                proxies=_proxies(proxy_url),
                timeout=20,
            )
    except Exception as e:
        return False, 500, str(e)

    return True, 200, "watch ping sent"
