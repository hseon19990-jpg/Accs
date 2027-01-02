import os
import time
import random
import hashlib
import re
import requests

WEB_VERSION = "2.20240726.00.00"
TV_VERSION = "7.20240724.10.00"
DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)
CONSENT_COOKIE = "CONSENT=YES+cb.20210328-17-p0.en+FX+123"

DEFAULT_POT_URL = "http://bgutil-ytdlp-pot-provider.railway.internal:4416"
POT_PROVIDER_URL = (os.environ.get("POT_PROVIDER_URL") or DEFAULT_POT_URL).strip()


def extract_sapisid(cookie_str: str) -> str:
    for part in cookie_str.split(";"):
        k, _, v = part.strip().partition("=")
        if k.strip() in ("SAPISID", "__Secure-3PAPISID", "__Secure-1PAPISID"):
            return v.strip()
    raise ValueError("SAPISID not found in cookies")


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
    return f"SAPISIDHASH {ts}_{hashlib.sha1(raw.encode()).hexdigest()}"


def _proxies(proxy_url):
    if not proxy_url:
        return None
    return {"http": proxy_url, "https": proxy_url}


def get_po_token(visitor_data: str = "", video_id: str = "") -> str:
    if not POT_PROVIDER_URL:
        return ""
    try:
        payload = {"client": "WEB", "visitor_data": visitor_data}
        if video_id:
            payload["video_id"] = video_id
        r = requests.post(
            f"{POT_PROVIDER_URL.rstrip('/')}/get_pot",
            json=payload,
            timeout=15,
        )
        if r.status_code == 200:
            data = r.json()
            return data.get("po_token") or data.get("poToken") or ""
    except Exception:
        pass
    return ""


def _context_web(visitor_data=""):
    ctx = {
        "client": {
            "clientName": "WEB",
            "clientVersion": WEB_VERSION,
            "hl": "en",
            "gl": "US",
        }
    }
    if visitor_data:
        ctx["client"]["visitorData"] = visitor_data
    return ctx


def _context_tv(visitor_data=""):
    ctx = {
        "client": {
            "clientName": "TVHTML5",
            "clientVersion": TV_VERSION,
            "hl": "en",
            "gl": "US",
        }
    }
    if visitor_data:
        ctx["client"]["visitorData"] = visitor_data
    return ctx


def _headers(account, origin, referer, extra=None, client_name="1", client_version=WEB_VERSION):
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
        "X-YouTube-Client-Name": client_name,
        "X-YouTube-Client-Version": client_version,
    }
    if visitor:
        headers["X-Goog-Visitor-Id"] = visitor
    if extra:
        headers.update(extra)
    return headers


def set_subscriptions_public(account: dict, proxy_url: str = None) -> bool:
    visitor = extract_visitor_data(account["cookie"])
    headers = _headers(
        account,
        "https://www.youtube.com",
        "https://www.youtube.com/account",
        {"Content-Type": "application/json"},
    )
    payload = {
        "context": _context_web(visitor),
        "settingItemId": "SUBSCRIPTIONS_PRIVATE",
        "newValue": {"boolValue": False},
    }
    try:
        r = requests.post(
            "https://www.youtube.com/youtubei/v1/account/set_setting?prettyPrint=false",
            headers=headers,
            json=payload,
            proxies=_proxies(proxy_url),
            timeout=20,
        )
        if r.status_code == 200:
            return True
    except Exception:
        pass
    return False


def get_latest_video_id(channel_id: str, account: dict = None, proxy_url: str = None) -> str:
    """جلب آخر فيديو منشور بالقناة عبر InnerTube (مع احتياط RSS)."""
    proxies = _proxies(proxy_url)
    visitor = extract_visitor_data(account["cookie"]) if account else ""

    # 1) InnerTube: تبويب الفيديوهات (Videos tab)
    try:
        headers = {"User-Agent": DEFAULT_UA, "Content-Type": "application/json", "Cookie": CONSENT_COOKIE}
        if account:
            headers = _headers(account, "https://www.youtube.com", f"https://www.youtube.com/channel/{channel_id}", {"Content-Type": "application/json"})
        r = requests.post(
            "https://www.youtube.com/youtubei/v1/browse?prettyPrint=false",
            json={
                "context": _context_web(visitor),
                "browseId": channel_id,
                "params": "EgZ2aWRlb3PyBgQKAjoA",
            },
            headers=headers,
            proxies=proxies,
            timeout=20,
        )
        if r.status_code == 200:
            m = re.search(r'"videoId":"([A-Za-z0-9_-]{11})"', r.text)
            if m:
                return m.group(1)
    except Exception:
        pass

    # 2) احتياط: RSS feed للقناة
    try:
        r = requests.get(
            f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}",
            headers={"User-Agent": DEFAULT_UA, "Cookie": CONSENT_COOKIE},
            proxies=proxies,
            timeout=20,
        )
        if r.status_code == 200:
            m = re.search(r"<yt:videoId>([A-Za-z0-9_-]{11})</yt:videoId>", r.text)
            if m:
                return m.group(1)
    except Exception:
        pass

    return ""


def _resolve_once(url: str, query: str, proxy_url: str = None):
    proxies = _proxies(proxy_url)
    m_direct = re.search(r"/channel/(UC[a-zA-Z0-9_-]{22})", url)
    if m_direct:
        return m_direct.group(1)

    try:
        r = requests.post(
            "https://www.youtube.com/youtubei/v1/navigation/resolve_url?prettyPrint=false",
            json={"context": _context_web(), "url": url},
            headers={
                "User-Agent": DEFAULT_UA,
                "Content-Type": "application/json",
                "Accept-Encoding": "gzip, deflate",
                "Cookie": CONSENT_COOKIE,
                "X-YouTube-Client-Name": "1",
                "X-YouTube-Client-Version": WEB_VERSION,
            },
            proxies=proxies,
            timeout=20,
        )
        if r.status_code == 200:
            bid = r.json().get("endpoint", {}).get("browseEndpoint", {}).get("browseId", "")
            if bid.startswith("UC"):
                return bid
            m = re.search(r'(UC[a-zA-Z0-9_-]{22})', r.text)
            if m:
                return m.group(1)
    except Exception:
        pass

    try:
        q = query.lstrip("@") if query.startswith("@") else query
        r = requests.post(
            "https://www.youtube.com/youtubei/v1/search?prettyPrint=false",
            json={"context": _context_web(), "query": q},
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
            m = re.search(r'"channelId":"(UC[a-zA-Z0-9_-]{22})"', r.text)
            if m:
                return m.group(1)
    except Exception:
        pass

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
        query = f"@{m.group(1)}" if m else target
    else:
        url = f"https://www.youtube.com/@{target}"
        query = target

    res = _resolve_once(url, query, None)
    if res:
        return res
    if proxy_url:
        res = _resolve_once(url, query, proxy_url)
        if res:
            return res
    raise ValueError("تعذر استخراج Channel ID. جرب @handle أو UC...")


def extract_video_id(target: str) -> str:
    target = target.strip()
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", target):
        return target
    m = re.search(r"(?:v=|/shorts/|youtu\.be/|/embed/)([A-Za-z0-9_-]{11})", target)
    if m:
        return m.group(1)
    raise ValueError("لم أتعرف على Video ID")


def _tracking_url(pt: dict, key: str):
    v = pt.get(key)
    if isinstance(v, dict):
        return v.get("baseUrl")
    if isinstance(v, str):
        return v
    return None


def watch_video(account: dict, video_id: str, proxy_url: str = None, watch_seconds: int = 5):
    visitor = extract_visitor_data(account["cookie"])
    po_token = get_po_token(visitor_data=visitor, video_id=video_id)

    headers = _headers(
        account,
        "https://www.youtube.com",
        f"https://www.youtube.com/watch?v={video_id}",
        {"Content-Type": "application/json"},
    )
    body = {
        "context": _context_web(visitor),
        "videoId": video_id,
        "playbackContext": {"contentPlaybackContext": {"html5Preference": "HTML5_PREF_WANTS"}},
    }
    if po_token:
        body["serviceIntegrityDimensions"] = {"poToken": po_token}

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
        return True, 200, "player OK"

    pt = data.get("playbackTracking", {}) or {}
    playback_url = _tracking_url(pt, "videostatsPlaybackUrl")
    watchtime_url = _tracking_url(pt, "videostatsWatchtimeUrl")
    if not playback_url:
        return True, 200, "no playbackTracking"

    get_headers = _headers(
        account,
        "https://www.youtube.com",
        f"https://www.youtube.com/watch?v={video_id}",
    )
    try:
        requests.get(playback_url, headers=get_headers, proxies=_proxies(proxy_url), timeout=20)
        time.sleep(max(1, int(watch_seconds)))
        if watchtime_url:
            requests.get(watchtime_url, headers=get_headers, proxies=_proxies(proxy_url), timeout=20)
    except Exception as e:
        return False, 500, str(e)
    return True, 200, "watch ping sent"


def subscribe_account(account: dict, channel_id: str, proxy_url: str = None):
    # 1) جعل الاشتراكات عامة
    set_subscriptions_public(account, proxy_url)

    # 2) زيارة القناة + مشاهدة آخر فيديو لثواني (محاكاة بشرية)
    latest_video = get_latest_video_id(channel_id, account, proxy_url)
    if latest_video:
        try:
            watch_video(account, latest_video, proxy_url, watch_seconds=random.randint(3, 7))
        except Exception:
            pass
        time.sleep(random.uniform(1.5, 3.5))

    # 3) تنفيذ الاشتراك
    visitor = extract_visitor_data(account["cookie"])
    po_token = get_po_token(visitor_data=visitor)

    headers = _headers(
        account,
        "https://www.youtube.com",
        f"https://www.youtube.com/channel/{channel_id}",
        {"Content-Type": "application/json"},
    )
    body = {
        "context": _context_web(visitor),
        "channelIds": [channel_id],
        "params": "EgIIAhgA",
    }
    if po_token:
        body["serviceIntegrityDimensions"] = {"poToken": po_token}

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
    po_token = get_po_token(visitor_data=visitor, video_id=video_id)

    headers = _headers(
        account,
        "https://www.youtube.com",
        f"https://www.youtube.com/watch?v={video_id}",
        {"Content-Type": "application/json"},
    )
    body = {
        "context": _context_tv(visitor),
        "target": {"videoId": video_id},
    }
    if po_token:
        body["serviceIntegrityDimensions"] = {"poToken": po_token}

    r = requests.post(
        "https://www.youtube.com/youtubei/v1/like/like?prettyPrint=false",
        headers=headers,
        json=body,
        proxies=_proxies(proxy_url),
        timeout=20,
    )
    return r.status_code == 200, r.status_code, r.text[:250]
