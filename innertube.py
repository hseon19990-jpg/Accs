import os
import time
import random
import hashlib
import re
import requests
from urllib.parse import urlparse, unquote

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

# كوكيز الجلسة الأساسية: لا نلمسها أبداً
CORE_AUTH_COOKIES = {
    "SID", "HSID", "SSID", "APISID", "SAPISID", "LOGIN_INFO",
    "__Secure-1PSID", "__Secure-3PSID",
    "__Secure-1PAPISID", "__Secure-3PAPISID",
}

# كوكيز تدور وتتجدد تلقائياً: نحدّثها فقط إذا غير فارغة
ROTATING_COOKIES = {
    "__Secure-1PSIDTS", "__Secure-3PSIDTS",
    "__Secure-1PSIDCC", "__Secure-3PSIDCC",
}

BLOCKED_DOMAINS = (
    "doubleclick.net",
    "googlesyndication.com",
    "google-analytics.com",
    "googletagmanager.com",
    "googletagservices.com",
    "googleadservices.com",
    "ads.youtube.com",
    "static.doubleclick.net",
    "googleads.g.doubleclick.net",
    "pagead2.googlesyndication.com",
    "youtube.com/pagead/",
    "youtube.com/ptracking",
    "youtube.com/api/stats/ads",
)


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
            timeout=10,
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
            timeout=15,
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
            timeout=15,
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
            timeout=15,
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
        timeout=15,
    )
    return r.status_code == 200, r.status_code, r.text[:250]


def _cookie_string_to_playwright(cookie_str: str):
    cookies = []
    has_pref = False

    for part in cookie_str.split(";"):
        part = part.strip()
        if not part or "=" not in part:
            continue
        name, value = part.split("=", 1)
        name = name.strip()
        value = value.strip()
        if not name:
            continue

        if name == "PREF":
            value = "hl=en&gl=US&f6=40000000"
            has_pref = True

        is_samesite_none = name.startswith("__Secure-3") or name == "LOGIN_INFO"
        is_httponly = name in CORE_AUTH_COOKIES or name in ROTATING_COOKIES

        base = {
            "name": name,
            "value": value,
            "path": "/",
            "secure": True,
            "httpOnly": is_httponly,
            "sameSite": "None" if is_samesite_none else "Lax",
        }

        if name.startswith("__Host-"):
            cookies.append({**base, "domain": "www.youtube.com"})
            continue

        if name in CORE_AUTH_COOKIES or name in ROTATING_COOKIES:
            cookies.append({**base, "domain": ".youtube.com"})
            cookies.append({**base, "domain": ".google.com"})
        else:
            cookies.append({**base, "domain": ".youtube.com"})
            if name in ("VISITOR_INFO1_LIVE", "YSC", "GPS", "PREF"):
                cookies.append({**base, "domain": ".google.com"})

    if not has_pref:
        pref_cookie = {
            "name": "PREF",
            "value": "hl=en&gl=US&f6=40000000",
            "path": "/",
            "secure": True,
            "httpOnly": False,
            "sameSite": "Lax",
        }
        cookies.append({**pref_cookie, "domain": ".youtube.com"})
        cookies.append({**pref_cookie, "domain": ".google.com"})

    return cookies


def _merge_context_cookies_safe(account: dict, context, is_logged_in: bool):
    """
    لا نلمس كوكيز الجلسة الأساسية (CORE_AUTH_COOKIES) إطلاقاً.
    نحدّث فقط كوكيز التدوير (ROTATING_COOKIES) إذا المتصفح مسجل دخول وقيمها غير فارغة.
    """
    if not is_logged_in:
        return

    try:
        old_cookie = account.get("cookie", "")
        pairs = {}
        order = []
        for part in old_cookie.split(";"):
            k, sep, v = part.strip().partition("=")
            if sep and k.strip():
                kk = k.strip()
                if kk not in pairs:
                    order.append(kk)
                pairs[kk] = v.strip()

        changed = False
        for c in context.cookies():
            name = c.get("name", "").strip()
            value = c.get("value", "")
            if not name or not value:
                continue
            if name in ROTATING_COOKIES:
                if pairs.get(name) != value:
                    pairs[name] = value
                    if name not in order:
                        order.append(name)
                    changed = True

        if not changed:
            return

        new_cookie = "; ".join(f"{k}={pairs[k]}" for k in order if k in pairs)
        extract_sapisid(new_cookie)
        account["cookie"] = new_cookie

        try:
            import store
            old_fp = extract_sapisid(old_cookie)
            accs = store.load_accounts()
            for a in accs:
                try:
                    if extract_sapisid(a.get("cookie", "")) == old_fp:
                        a["cookie"] = new_cookie
                        break
                except Exception:
                    continue
            store.save_accounts(accs)
        except Exception:
            pass
    except Exception:
        pass


def _build_playwright_proxy(proxy_url: str):
    if not proxy_url:
        return None
    p = urlparse(proxy_url)
    scheme = p.scheme or "http"
    server = f"{scheme}://{p.hostname}:{p.port}"
    proxy = {"server": server}
    if p.username:
        proxy["username"] = unquote(p.username)
    if p.password:
        proxy["password"] = unquote(p.password)
    return proxy


def _route_handler(route, request, block_media=True):
    try:
        url = (request.url or "").lower()
        rtype = request.resource_type

        if any(d in url for d in BLOCKED_DOMAINS):
            route.abort()
            return

        if rtype in ("image", "font", "beacon"):
            route.abort()
            return

        if block_media and rtype == "media":
            route.abort()
            return

        route.continue_()
    except Exception:
        try:
            route.continue_()
        except Exception:
            pass


def _new_browser_context(p, account, proxy_url, block_media=True):
    ua = account.get("user_agent") or DEFAULT_UA
    pw_proxy = _build_playwright_proxy(proxy_url)

    launch_kwargs = {
        "headless": True,
        "timeout": 25000,
        "ignore_default_args": ["--enable-automation"],
        "args": [
            "--no-sandbox",
            "--disable-setuid-sandbox",
            "--disable-dev-shm-usage",
            "--disable-gpu",
            "--disable-infobars",
            "--disable-blink-features=AutomationControlled",
            "--autoplay-policy=no-user-gesture-required",
            "--disable-background-networking",
            "--disable-sync",
            "--metrics-recording-only",
            "--window-size=1366,768",
        ],
    }
    if pw_proxy:
        launch_kwargs["proxy"] = pw_proxy

    browser = p.chromium.launch(**launch_kwargs)
    context = browser.new_context(
        user_agent=ua,
        viewport={"width": 1366, "height": 768},
        locale="en-US",
        timezone_id="UTC",
        service_workers="block",
        extra_http_headers={"Accept-Language": "en-US,en;q=0.9"},
    )
    context.add_init_script(
        "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
    )
    context.route("**/*", lambda route, request: _route_handler(route, request, block_media=block_media))
    context.add_cookies(_cookie_string_to_playwright(account["cookie"]))
    return browser, context


def _safe_goto(page, url, timeout=20000):
    try:
        page.goto(url, wait_until="commit", timeout=timeout)
        return True, None
    except Exception as e:
        msg = str(e)
        if "Timeout" in msg or "timeout" in msg:
            return False, "proxy_timeout"
        return False, f"goto_error: {msg[:120]}"


def _dismiss_overlays(page):
    selectors = [
        'button:has-text("Accept all")',
        'button:has-text("Reject all")',
        'button:has-text("Accept")',
        'button:has-text("Reject")',
        'tp-yt-paper-button:has-text("Reject all")',
        'tp-yt-paper-button:has-text("Accept all")',
        'button:has-text("قبول الكل")',
        'button:has-text("رفض الكل")',
        'button[aria-label="Close"]',
    ]
    for _ in range(2):
        for sel in selectors:
            try:
                loc = page.locator(sel).first
                if loc.is_visible(timeout=600):
                    loc.click()
                    time.sleep(0.4)
                    break
            except Exception:
                pass
        try:
            page.evaluate("""() => {
                const sels = ['tp-yt-paper-button', 'button'];
                const words = ['accept all', 'reject all', 'قبول الكل', 'رفض الكل', 'accept', 'reject'];
                const root = document.querySelector('ytd-consent-bump-v2-lightbox, tp-yt-paper-dialog');
                if (!root) return;
                for (const el of root.querySelectorAll(sels.join(','))) {
                    const t = (el.innerText || '').trim().toLowerCase();
                    if (words.some(w => t.includes(w))) { el.click(); break; }
                }
            }""")
        except Exception:
            pass


def _check_blocked_or_logged_out(page):
    url = (page.url or "").lower()
    if "accounts.google.com" in url or "servicelogin" in url:
        return "logged_out_redirect_accounts"
    if "google.com/sorry" in url or "captcha" in url:
        return f"blocked_captcha:{page.url[:120]}"
    if "consent.youtube.com" in url:
        return "consent_page"

    try:
        txt = (page.locator("body").inner_text(timeout=1200) or "")[:500]
    except Exception:
        txt = ""
    if "Sign in to confirm you" in txt or "unusual traffic" in txt or "not a bot" in txt:
        return f"blocked_captcha_text:{txt[:80]}"
    return None


def _is_logged_in(page) -> bool:
    try:
        if page.locator(
            '#avatar-btn, ytd-topbar-menu-button-renderer, '
            'button[aria-label*="Account"], button[aria-label*="الحساب"], '
            'ytd-masthead #end button#avatar-btn'
        ).count() > 0:
            return True
    except Exception:
        pass
    return False


def _wait_logged_in(page, timeout_s=10) -> bool:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        if _is_logged_in(page):
            return True
        try:
            page.wait_for_timeout(400)
        except Exception:
            time.sleep(0.4)
    return _is_logged_in(page)


def _get_header_subscribe_button(page):
    selectors = [
        "yt-page-header-view-model yt-subscribe-button-view-model button",
        "ytd-tabbed-page-header yt-subscribe-button-view-model button",
        "ytd-c4-tabbed-header-renderer yt-subscribe-button-view-model button",
        "ytd-channel-header-renderer yt-subscribe-button-view-model button",
        "#page-header yt-subscribe-button-view-model button",
        "#channel-header yt-subscribe-button-view-model button",
        "#page-header ytd-subscribe-button-renderer button",
        "#subscribe-button button",
        "yt-subscribe-button-view-model button",
        "ytd-subscribe-button-renderer button",
        "button[aria-label*='Subscribe']",
        "button[aria-label*='اشتراك']",
    ]
    for sel in selectors:
        try:
            loc = page.locator(sel).first
            if loc.count() > 0:
                return loc
        except Exception:
            continue

    try:
        handle = page.evaluate_handle("""() => {
            const roots = [
                document.querySelector('yt-page-header-view-model'),
                document.querySelector('ytd-tabbed-page-header'),
                document.querySelector('ytd-c4-tabbed-header-renderer'),
                document.querySelector('#page-header'),
                document.querySelector('ytd-channel-header-renderer'),
                document.body
            ].filter(Boolean);
            const words = ['subscribe', 'subscribed', 'unsubscribe', 'اشتراك', 'مشترك', 'اشترك'];
            for (const root of roots) {
                for (const b of root.querySelectorAll('button, tp-yt-paper-button')) {
                    const t = ((b.innerText || '') + ' ' + (b.getAttribute('aria-label') || '')).toLowerCase();
                    if (words.some(w => t.includes(w))) return b;
                }
            }
            return null;
        }""")
        element = handle.as_element()
        if element:
            return element
    except Exception:
        pass
    return None


def _get_header_subscribe_state(btn):
    if btn is None:
        return "unknown"
    try:
        txt = (btn.inner_text() or "").strip().lower()
    except Exception:
        txt = ""
    try:
        aria = (btn.get_attribute("aria-label", "") or "").strip().lower()
    except Exception:
        aria = ""
    combined = f"{txt} | {aria}"

    if (
        "unsubscribe" in combined
        or "subscribed" in combined
        or "إلغاء الاشتراك" in combined
        or "الغاء الاشتراك" in combined
        or txt in ("مشترك", "تم الاشتراك", "subscribed", "unsubscribe")
    ):
        return "subscribed"

    if (
        ("subscribe" in combined and "unsubscribe" not in combined)
        or "اشتراك" in combined
        or "اشترك" in combined
    ):
        return "not_subscribed"

    return "unknown"


def _wait_header(page, timeout_s=18):
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        _dismiss_overlays(page)
        block = _check_blocked_or_logged_out(page)
        if block:
            return None, block
        btn = _get_header_subscribe_button(page)
        if btn is not None:
            return btn, None
        try:
            page.wait_for_timeout(500)
        except Exception:
            time.sleep(0.5)
    return None, "header subscribe button not found"


def _browser_subscribe(account: dict, channel_id: str, proxy_url: str = None):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser, context = _new_browser_context(p, account, proxy_url, block_media=True)
        try:
            page = context.new_page()
            url = f"https://www.youtube.com/channel/{channel_id}"
            ok, err = _safe_goto(page, url, timeout=20000)
            if not ok:
                print(f"[SUB DIAG] goto_fail={err} url={url}", flush=True)
                return False, 504, err

            time.sleep(random.uniform(1.0, 1.8))
            _dismiss_overlays(page)

            if not _wait_logged_in(page, timeout_s=10):
                print(f"[SUB DIAG] logged_in=False url={page.url}", flush=True)
                return False, 401, "cookies_expired_or_invalid_reexport_needed"

            block = _check_blocked_or_logged_out(page)
            if block:
                print(f"[SUB DIAG] block={block} url={page.url}", flush=True)
                return False, 403, block

            btn, err = _wait_header(page, timeout_s=18)
            if err:
                title = ""
                try:
                    title = page.title()
                except Exception:
                    pass
                print(f"[SUB DIAG] err={err} url={page.url} title={title[:50]}", flush=True)
                return False, 404, f"{err} | url={page.url[:70]} | title={title[:40]}"

            state = _get_header_subscribe_state(btn)
            print(f"[SUB DIAG] before state={state}", flush=True)

            if state == "subscribed":
                ok2, err2 = _safe_goto(page, url, timeout=15000)
                if ok2:
                    time.sleep(1.0)
                    _dismiss_overlays(page)
                    _wait_logged_in(page, timeout_s=6)
                    btn2, _ = _wait_header(page, timeout_s=10)
                    state2 = _get_header_subscribe_state(btn2)
                    if state2 == "subscribed":
                        _merge_context_cookies_safe(account, context, True)
                        return True, 200, "already subscribed (verified)"
                return False, 409, "state_unknown_after_reload"

            try:
                btn = _get_header_subscribe_button(page)
                if btn is not None:
                    btn.click(timeout=3000)
            except Exception as e:
                return False, 500, f"click failed: {e}"

            time.sleep(random.uniform(2.0, 3.0))
            _dismiss_overlays(page)

            try:
                dialog_text = page.evaluate("""() => {
                    const d = document.querySelector('tp-yt-paper-dialog, yt-confirm-dialog-renderer, ytd-consent-bump-v2-lightbox');
                    return d ? (d.innerText || '').slice(0, 200) : '';
                }""")
                if dialog_text and any(w in dialog_text.lower() for w in ("verify", "captcha", "robot", "sign in", "تحقق", "روبوت")):
                    print(f"[SUB DIAG] verify dialog: {dialog_text[:100]}", flush=True)
                    return False, 403, f"verify_dialog: {dialog_text[:100]}"
            except Exception:
                pass

            ok3, err3 = _safe_goto(page, url, timeout=15000)
            if not ok3:
                return False, 504, f"reload_fail: {err3}"

            time.sleep(random.uniform(1.0, 1.8))
            _dismiss_overlays(page)

            if not _wait_logged_in(page, timeout_s=6):
                return False, 401, "logged_out_after_reload"

            block = _check_blocked_or_logged_out(page)
            if block:
                return False, 403, block

            btn_after, _ = _wait_header(page, timeout_s=10)
            state_after = _get_header_subscribe_state(btn_after)
            _merge_context_cookies_safe(account, context, True)
            print(f"[SUB DIAG] after reload state={state_after}", flush=True)

            if state_after == "subscribed":
                return True, 200, "subscribed (verified after reload)"

            return False, 429, f"shadow_blocked (reverted to {state_after})"
        finally:
            try:
                browser.close()
            except Exception:
                pass


def _browser_watch(account: dict, video_id: str, proxy_url: str = None, watch_seconds: int = 35):
    from playwright.sync_api import sync_playwright

    watch_seconds = max(35, int(watch_seconds or 0))

    with sync_playwright() as p:
        browser, context = _new_browser_context(p, account, proxy_url, block_media=False)
        try:
            page = context.new_page()
            url = f"https://www.youtube.com/watch?v={video_id}"
            ok, err = _safe_goto(page, url, timeout=20000)
            if not ok:
                print(f"[WATCH DIAG] goto_fail={err} url={url}", flush=True)
                return False, 504, err

            time.sleep(random.uniform(1.2, 2.0))
            _dismiss_overlays(page)

            if not _wait_logged_in(page, timeout_s=10):
                print(f"[WATCH DIAG] logged_in=False url={page.url}", flush=True)
                return False, 401, "cookies_expired_or_invalid_reexport_needed"

            block = _check_blocked_or_logged_out(page)
            if block:
                print(f"[WATCH DIAG] block={block} url={page.url}", flush=True)
                return False, 403, block

            try:
                page.locator("video").first.wait_for(timeout=12000)
            except Exception:
                return False, 404, "video element not found"

            try:
                page.evaluate("""() => {
                    const v = document.querySelector('video');
                    if (v) {
                        v.muted = false;
                        v.volume = 0.08;
                        const pr = v.play();
                        if (pr && pr.catch) {
                            pr.catch(() => { v.muted = true; v.play().catch(()=>{}); });
                        }
                    }
                }""")
            except Exception:
                pass

            try:
                page.locator('button.ytp-large-play-button').first.click(timeout=1500)
            except Exception:
                pass

            started_at = time.time()
            max_time = 0
            last_log = 0

            while time.time() - started_at < watch_seconds:
                try:
                    st = page.evaluate("""() => {
                        const v = document.querySelector('video');
                        if (!v) return {t:0, paused:true, ended:false};
                        if (v.paused) { v.play().catch(()=>{}); }
                        return {t: v.currentTime || 0, paused: v.paused, ended: v.ended};
                    }""")
                    t = float(st.get("t", 0) or 0)
                    max_time = max(max_time, t)
                    if max_time - last_log >= 10:
                        last_log = max_time
                        print(f"[WATCH DIAG] progress={max_time:.1f}s", flush=True)
                except Exception:
                    pass
                time.sleep(1.5)

            _merge_context_cookies_safe(account, context, True)
            print(f"[WATCH DIAG] done max_time={max_time:.1f}s", flush=True)

            if max_time >= 5:
                return True, 200, f"watched {int(max_time)}s (logged-in browser)"
            return False, 200, f"video did not advance (max={max_time:.1f}s)"
        finally:
            try:
                browser.close()
            except Exception:
                pass


def watch_video(account: dict, video_id: str, proxy_url: str = None, watch_seconds: int = 35):
    try:
        return _browser_watch(account, video_id, proxy_url, watch_seconds)
    except Exception as e:
        print(f"[WATCH ERR] {e}", flush=True)
        return False, 500, f"browser_error: {e}"


def subscribe_account(account: dict, channel_id: str, proxy_url: str = None):
    try:
        return _browser_subscribe(account, channel_id, proxy_url)
    except Exception as e:
        print(f"[SUB ERR] {e}", flush=True)
        return False, 500, f"browser_error: {e}"
