import time
import hashlib
import re
import requests

CLIENT_VERSION = "2.20240726.00.00"
DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)


def extract_sapisid(cookie_str: str) -> str:
    for part in cookie_str.split(";"):
        k, _, v = part.strip().partition("=")
        if k.strip() in ("SAPISID", "__Secure-3PAPISID"):
            return v.strip()
    raise ValueError("SAPISID or __Secure-3PAPISID not found in cookies")


def sapisidhash(sapisid: str) -> str:
    ts = str(int(time.time()))
    origin = "https://www.youtube.com"
    raw = f"{ts} {sapisid} {origin}"
    digest = hashlib.sha1(raw.encode()).hexdigest()
    return f"SAPISIDHASH {ts}_{digest}"


def resolve_channel_id(target: str, proxy_url: str = None) -> str:
    target = target.strip()

    if re.fullmatch(r"UC[a-zA-Z0-9_-]{22}", target):
        return target

    if target.startswith("@"):
        url = f"https://www.youtube.com/{target}"
    elif target.startswith("http"):
        url = target
    else:
        url = f"https://www.youtube.com/@{target}"

    proxies = {"http": proxy_url, "https": proxy_url} if proxy_url else None

    r = requests.get(
        url,
        headers={"User-Agent": DEFAULT_UA, "Accept-Language": "en-US,en;q=0.9"},
        proxies=proxies,
        timeout=20,
    )
    r.raise_for_status()

    m = re.search(r'"channelId":"(UC[a-zA-Z0-9_-]{22})"', r.text)
    if not m:
        raise ValueError("Could not resolve Channel ID from URL/handle")
    return m.group(1)


def subscribe_account(account: dict, channel_id: str, proxy_url: str = None):
    cookie = account["cookie"]
    ua = account.get("user_agent") or DEFAULT_UA
    authuser = str(account.get("authuser", "0"))

    sapisid = extract_sapisid(cookie)
    auth = sapisidhash(sapisid)

    headers = {
        "Cookie": cookie,
        "Authorization": auth,
        "X-Goog-AuthUser": authuser,
        "X-Origin": "https://www.youtube.com",
        "Origin": "https://www.youtube.com",
        "Referer": f"https://www.youtube.com/channel/{channel_id}",
        "User-Agent": ua,
        "Content-Type": "application/json",
        "X-YouTube-Client-Name": "1",
        "X-YouTube-Client-Version": CLIENT_VERSION,
    }

    body = {
        "context": {
            "client": {
                "clientName": "WEB",
                "clientVersion": CLIENT_VERSION,
                "hl": "en",
                "gl": "US",
            }
        },
        "channelIds": [channel_id],
    }

    proxies = {"http": proxy_url, "https": proxy_url} if proxy_url else None

    r = requests.post(
        "https://www.youtube.com/youtubei/v1/subscription/subscribe?prettyPrint=false",
        headers=headers,
        json=body,
        proxies=proxies,
        timeout=20,
    )

    ok = r.status_code == 200
    return ok, r.status_code, r.text[:250]
