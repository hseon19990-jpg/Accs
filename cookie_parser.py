import json
from innertube import extract_sapisid, DEFAULT_UA

IMPORTANT_COOKIES = {
    "SID", "HSID", "SSID", "APISID", "SAPISID",
    "__Secure-1PSID", "__Secure-3PSID",
    "__Secure-1PAPISID", "__Secure-3PAPISID",
    "__Secure-1PSIDTS", "__Secure-3PSIDTS",
    "LOGIN_INFO", "PREF", "VISITOR_INFO1_LIVE", "YSC",
}


def _parse_netscape_line(line: str):
    line = line.rstrip("\n")
    if not line.strip():
        return None
    if line.startswith("#HttpOnly_"):
        line = line[len("#HttpOnly_"):]
    elif line.startswith("#"):
        return None

    parts = line.split("\t")
    if len(parts) < 7:
        return None
    domain, _flag, _path, _secure, _exp, name, value = parts[:7]
    if "youtube.com" in domain or "google.com" in domain:
        return name.strip(), value.strip()
    return None


def _parse_raw_cookie_string(text: str):
    pairs = {}
    for part in text.split(";"):
        k, sep, v = part.strip().partition("=")
        if sep and k.strip():
            pairs[k.strip()] = v.strip()
    return pairs


def _dict_to_account(pairs: dict, user_agent: str = None, authuser: str = "0"):
    if not pairs:
        raise ValueError("لا توجد كوكيز صالحة")

    ordered = []
    for k in IMPORTANT_COOKIES:
        if k in pairs:
            ordered.append(f"{k}={pairs[k]}")
    for k, v in pairs.items():
        if k not in IMPORTANT_COOKIES:
            ordered.append(f"{k}={v}")

    cookie_str = "; ".join(ordered)
    extract_sapisid(cookie_str)

    return {
        "cookie": cookie_str,
        "user_agent": user_agent or DEFAULT_UA,
        "authuser": str(authuser),
    }


def parse_cookies_input(raw_text: str):
    text = (raw_text or "").strip()
    if not text:
        raise ValueError("النص فارغ")

    if text.startswith("[") or text.startswith("{"):
        try:
            data = json.loads(text)
            items = data if isinstance(data, list) else [data]
            accounts = []
            for item in items:
                if isinstance(item, dict) and "cookie" in item:
                    c = item["cookie"]
                    extract_sapisid(c)
                    accounts.append({
                        "cookie": c,
                        "user_agent": item.get("user_agent") or DEFAULT_UA,
                        "authuser": str(item.get("authuser", "0")),
                    })
                else:
                    accounts.append(_dict_to_account(item))
            if accounts:
                return accounts
        except json.JSONDecodeError:
            pass

    if "# Netscape" in text or "\t" in text:
        pairs = {}
        for line in text.splitlines():
            res = _parse_netscape_line(line)
            if res:
                name, value = res
                pairs[name] = value
        if pairs:
            return [_dict_to_account(pairs)]

    pairs = _parse_raw_cookie_string(text)
    if pairs:
        return [_dict_to_account(pairs)]

    raise ValueError("صيغة الكوكيز غير معروفة (استخدم نص عادي، JSON، أو ملف cookies.txt)")
