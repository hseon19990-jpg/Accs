import os
import json
import base64
from innertube import extract_sapisid

DATA_DIR = os.environ.get("DATA_DIR", ".")
ACCOUNTS_FILE = os.path.join(DATA_DIR, "accounts.json")
CONFIG_FILE = os.path.join(DATA_DIR, "config.json")

os.makedirs(DATA_DIR, exist_ok=True)


def _load_json(path, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def load_config():
    cfg = _load_json(CONFIG_FILE, {})

    if not cfg.get("proxy_url") and os.environ.get("PROXY_URL"):
        cfg["proxy_url"] = os.environ["PROXY_URL"].strip()

    if "timers" not in cfg or not isinstance(cfg["timers"], dict):
        cfg["timers"] = {}

    if "admins" not in cfg or not isinstance(cfg["admins"], list):
        cfg["admins"] = []

    cfg.setdefault("proxy_url", "")
    return cfg


def save_config(cfg):
    _save_json(CONFIG_FILE, cfg)


def load_admins():
    cfg = load_config()
    out = []
    for x in cfg.get("admins", []):
        try:
            out.append(int(x))
        except Exception:
            pass
    return sorted(set(out))


def save_admins(admins):
    cfg = load_config()
    cfg["admins"] = sorted(set(int(x) for x in admins))
    save_config(cfg)


def add_admin(chat_id):
    admins = load_admins()
    chat_id = int(chat_id)
    if chat_id in admins:
        return False
    admins.append(chat_id)
    save_admins(admins)
    return True


def remove_admin(chat_id):
    admins = load_admins()
    chat_id = int(chat_id)
    if chat_id not in admins:
        return False
    admins.remove(chat_id)
    save_admins(admins)
    return True


def load_accounts():
    accs = _load_json(ACCOUNTS_FILE, [])

    if not accs and os.environ.get("ACCOUNTS_COOKIES_B64"):
        try:
            raw = base64.b64decode(os.environ["ACCOUNTS_COOKIES_B64"]).decode("utf-8")
            accs = json.loads(raw)
        except Exception:
            accs = []

    valid = []
    for a in accs:
        try:
            extract_sapisid(a.get("cookie", ""))
            valid.append(a)
        except Exception:
            pass
    return valid


def save_accounts(accounts):
    _save_json(ACCOUNTS_FILE, accounts)


def account_fingerprint(acc):
    try:
        return extract_sapisid(acc.get("cookie", ""))
    except Exception:
        return None


def add_accounts(new_accounts):
    current = load_accounts()
    existing_fps = {account_fingerprint(a) for a in current if account_fingerprint(a)}

    added = 0
    skipped = 0

    for acc in new_accounts:
        fp = account_fingerprint(acc)
        if not fp or fp in existing_fps:
            skipped += 1
            continue

        if "authuser" not in acc:
            acc["authuser"] = str(len(current))

        current.append(acc)
        existing_fps.add(fp)
        added += 1

    save_accounts(current)
    return added, skipped, len(current)


def clear_accounts():
    save_accounts([])


def export_accounts_b64():
    accs = load_accounts()
    raw = json.dumps(accs, ensure_ascii=False).encode("utf-8")
    return base64.b64encode(raw).decode("utf-8")
