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

AUTH_COOKIE_NAMES = {
    "SID", "HSID", "SSID", "APISID", "SAPISID", "LOGIN_INFO",
    "__Secure-1PSID", "__Secure-3PSID",
    "__Secure-1PAPISID", "__Secure-3PAPISID",
    "__Secure-1PSIDCC", "__Secure-3PSIDCC",
    "__Secure-1PSIDTS", "__Secure-3PSIDTS",
}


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

        # إجبار واجهة يوتيوب على الإنجليزية
        if name == "PREF":
            value = "hl=en&gl=US&f6=40000000"
            has_pref = True

        is_secure_prefix = name.startswith("__Secure-") or name.startswith("__Host-")
        is_samesite_none = name.startswith("__Secure-3") or name == "LOGIN_INFO"
        is_httponly = name in AUTH_COOKIE_NAMES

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

        if name in AUTH_COOKIE_NAMES:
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


def _new_browser_context(p, account, proxy_url):
    ua = account.get("user_agent") or DEFAULT_UA
    pw_proxy = _build_playwright_proxy(proxy_url)

    launch_kwargs = {
        "headless": True,
        "timeout": 30000,
        "args": [
            "--no-sandbox",
            "--disable-setuid-sandbox",
            "--disable-dev-shm-usage",
            "--disable-gpu",
            "--disable-blink-features=AutomationControlled",
            "--autoplay-policy=no-user-gesture-required",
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
        extra_http_headers={"Accept-Language": "en-US,en;q=0.9"},
    )
    context.add_init_script(
        "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
    )
    context.add_cookies(_cookie_string_to_playwright(account["cookie"]))
    return browser, context


def _dismiss_overlays(page):
    selectors = [
        'button:has-text("Accept all")',
        'button:has-text("Reject all")',
        'button:has-text("Accept")',
        'button:has-text("Reject")',
        'tp-yt-paper-button:has-text("Reject all")',
        'tp-yt-paper-button:has-text("Accept all")',
        'button[aria-label="Close"]',
    ]
    for sel in selectors:
        try:
            loc = page.locator(sel).first
            if loc.is_visible(timeout=1200):
                loc.click()
                time.sleep(0.6)
        except Exception:
            pass


def _check_blocked_or_logged_out(page, account):
    url = page.url or ""
    low_url = url.lower()

    if "accounts.google.com" in low_url or "servicelogin" in low_url:
        return "logged_out_or_redirect_accounts"
    if "google.com/sorry" in low_url or "captcha" in low_url:
        return f"blocked_captcha:{url[:120]}"
    if "consent.youtube.com" in low_url:
        return "consent_page"

    try:
        txt = (page.locator("body").inner_text(timeout=2000) or "")[:600]
    except Exception:
        txt = ""

    if "Sign in to confirm you" in txt or "unusual traffic" in txt or "not a bot" in txt:
        return f"blocked_captcha_text:{txt[:100]}"

    # هل نحن مسجلين دخول؟ إذا ماكو أفاتار ولا زر Sign in موجود؟
    try:
        if page.locator('a[href*="ServiceLogin"], a[href*="accounts.google.com/ServiceLogin"]').count() > 0:
            # إذا شفنا رابط تسجيل الدخول بالهيدر معناها مو مسجل
            if page.locator('#avatar-btn, button[aria-label*="Account"], ytd-topbar-menu-button-renderer').count() == 0:
                return "logged_out_ui"
    except Exception:
        pass

    return None


def _wait_subscribe_ready(page, timeout_s=12):
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            if page.locator('yt-subscribe-button-view-model, ytd-subscribe-button-renderer, #subscribe-button').count() > 0:
                return True
        except Exception:
            pass
        time.sleep(0.6)
    return False


def _get_subscribe_state(page):
    """
    يرجع:
    - "subscribed" إذا الحساب مشترك مسبقاً
    - "not_subscribed" إذا زر الاشتراك موجود جاهز
    - "unknown"
    """
    texts_subscribed = [
        "Subscribed", "Unsubscribe", "مشترك", "تم الاشتراك", "إلغاء الاشتراك"
    ]
    for t in texts_subscribed:
        try:
            if page.locator(f'button:has-text("{t}")').count() > 0:
                return "subscribed"
        except Exception:
            pass
    try:
        if page.locator('button[aria-label*="Unsubscribe"], button[aria-label*="إلغاء الاشتراك"]').count() > 0:
            return "subscribed"
    except Exception:
        pass

    selectors_btn = [
        'yt-subscribe-button-view-model button',
        'ytd-subscribe-button-renderer button',
        '#subscribe-button button',
        'button[aria-label*="Subscribe"]',
        'button[aria-label*="اشتراك"]',
        'button:has-text("Subscribe")',
        'button:has-text("الاشتراك")',
        'button:has-text("اشترك")',
    ]
    for sel in selectors_btn:
        try:
            if page.locator(sel).count() > 0:
                return "not_subscribed"
        except Exception:
            pass
    return "unknown"


def _browser_subscribe(account: dict, channel_id: str, proxy_url: str = None):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser, context = _new_browser_context(p, account, proxy_url)
        try:
            page = context.new_page()
            url = f"https://www.youtube.com/channel/{channel_id}"
            page.goto(url, wait_until="domcontentloaded", timeout=30000)
            time.sleep(random.uniform(2.0, 3.0))

            _dismiss_overlays(page)

            block = _check_blocked_or_logged_out(page, account)
            if block:
                print(f"[SUB DIAG] account={account.get('authuser')} block={block} url={page.url}", flush=True)
                return False, 401, block

            try:
                page.mouse.wheel(0, random.randint(250, 500))
                time.sleep(0.8)
            except Exception:
                pass

            _wait_subscribe_ready(page, timeout_s=12)
            _dismiss_overlays(page)

            state = _get_subscribe_state(page)
            print(f"[SUB DIAG] account={account.get('authuser')} state={state} url={page.url}", flush=True)

            if state == "subscribed":
                return True, 200, "already subscribed"

            if state == "unknown":
                # نجرب نلف حول الصفحة أو ننتظر زيادة
                try:
                    page.evaluate("window.scrollTo(0, 0)")
                    time.sleep(1.5)
                except Exception:
                    pass
                state = _get_subscribe_state(page)
                if state == "subscribed":
                    return True, 200, "already subscribed"

            clicked = False
            selectors = [
                'yt-subscribe-button-view-model button',
                'ytd-subscribe-button-renderer button',
                '#subscribe-button button',
                'button[aria-label*="Subscribe"]',
                'button[aria-label*="اشتراك"]',
                'button:has-text("Subscribe")',
                'button:has-text("الاشتراك")',
                'button:has-text("اشترك")',
            ]
            for sel in selectors:
                try:
                    loc = page.locator(sel).first
                    if loc.is_visible(timeout=2000):
                        loc.click()
                        clicked = True
                        break
                except Exception:
                    pass

            if not clicked:
                try:
                    clicked = page.evaluate("""() => {
                        const c = document.querySelector('yt-subscribe-button-view-model button, ytd-subscribe-button-renderer button, #subscribe-button button');
                        if (c) { c.click(); return true; }
                        return false;
                    }""")
                except Exception:
                    clicked = False

            if not clicked:
                title = ""
                try:
                    title = page.title()
                except Exception:
                    pass
                print(f"[SUB DIAG] not_found title={title} url={page.url}", flush=True)
                return False, 404, f"subscribe button not found | title={title[:40]} | url={page.url[:80]}"

            time.sleep(random.uniform(2.5, 4.0))

            # تحقق بعد الضغط
            state_after = _get_subscribe_state(page)
            print(f"[SUB DIAG] after_click state={state_after}", flush=True)
            if state_after == "subscribed":
                return True, 200, "subscribed via browser"
            return False, 400, f"clicked but state={state_after}"
        finally:
            try:
                browser.close()
            except Exception:
                pass


def _browser_watch(account: dict, video_id: str, proxy_url: str = None, watch_seconds: int = 35):
    from playwright.sync_api import sync_playwright

    watch_seconds = max(35, int(watch_seconds or 0))

    with sync_playwright() as p:
        browser, context = _new_browser_context(p, account, proxy_url)
        try:
            page = context.new_page()
            page.goto(
                f"https://www.youtube.com/watch?v={video_id}",
                wait_until="domcontentloaded",
                timeout=30000,
            )
            time.sleep(random.uniform(2.0, 3.0))
            _dismiss_overlays(page)

            block = _check_blocked_or_logged_out(page, account)
            if block:
                print(f"[WATCH DIAG] account={account.get('authuser')} block={block} url={page.url}", flush=True)
                return False, 401, block

            try:
                page.locator("video").first.wait_for(timeout=12000)
            except Exception:
                return False, 404, "video element not found"

            # تشغيل الفيديو مع صوت منخفض ثم كتم إذا فشل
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
    # بدون رجوع وهمي لطلب API
    try:
        return _browser_watch(account, video_id, proxy_url, watch_seconds)
    except Exception as e:
        print(f"[WATCH ERR] {e}", flush=True)
        return False, 500, f"browser_error: {e}"


def subscribe_account(account: dict, channel_id: str, proxy_url: str = None):
    # بدون رجوع وهمي لطلب API
    try:
        return _browser_subscribe(account, channel_id, proxy_url)
    except Exception as e:
        print(f"[SUB ERR] {e}", flush=True)
        return False, 500, f"browser_error: {e}"
