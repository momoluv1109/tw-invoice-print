"""自己公司的資料:寄件公司、地址、電話、郵遞區號、信封印表機、信封資料夾。

這些以前寫死在程式裡,換一家公司用就得改程式。現在放在 organization.json,
第一次開啟時會從 organization.sample.json 複製一份,改那一份就好,不會上傳。
"""
import json
import os

APP_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = "organization.json"
SAMPLE_FILE = "organization.sample.json"
DEFAULTS = {
    "senders": [],
    "address": "",
    "address_lines": [],
    "zip": "",
    "envelope_tel": "",
    "own_address_hint": "",
    "envelope_printer": "",
    "mailing_folder": "",
}
_loaded = None


def path(name=CONFIG_FILE):
    return os.path.join(APP_DIR, name)


def load(force=False):
    """讀 organization.json;沒有就從範本複製一份。讀壞了也不會讓程式開不起來。"""
    global _loaded
    if _loaded is not None and not force:
        return _loaded
    data = _read(path())
    if data is None:
        data = _read(path(SAMPLE_FILE)) or {}
        _write_initial(data)
    _loaded = {**DEFAULTS, **{k: v for k, v in data.items() if k in DEFAULTS}}
    return _loaded


def _read(where):
    try:
        with open(where, encoding="utf-8") as f:
            value = json.load(f)
        return value if isinstance(value, dict) else None
    except (OSError, ValueError):
        return None


def _write_initial(data):
    """把範本複製成自己的設定檔。唯讀的資料夾裡失敗也沒關係,照樣用範本的內容。"""
    try:
        with open(path(), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except OSError:
        pass


def senders():
    """[{short, name, tel}],信封上可以選的寄件公司。"""
    found = []
    for row in load().get("senders") or []:
        if isinstance(row, dict) and row.get("name"):
            found.append({"short": str(row.get("short") or row["name"]), "name": str(row["name"]),
                          "tel": str(row.get("tel") or "")})
    return found


def sender_names():
    """{簡稱: 公司全名}"""
    return {row["short"]: row["name"] for row in senders()}


def sender_tels():
    """{簡稱: 電話},回郵信封上收件人的電話。"""
    return {row["short"]: row["tel"] for row in senders() if row["tel"]}


def value(key):
    return load().get(key, DEFAULTS.get(key))


ADDRESS_LINE_COUNT = 2          # 回郵信封上寄件地址固定印兩行


def address_lines():
    """寄件地址拆成幾行(回郵信封用);沒填就用整串地址。一定至少有兩行,沒填的是空字串。"""
    lines = [str(line) for line in (value("address_lines") or []) if str(line).strip()]
    if not lines and value("address"):
        lines = [value("address")]
    return tuple(lines + [""] * (ADDRESS_LINE_COUNT - len(lines)))


def configured():
    """有沒有填過自己公司的資料。沒填時信封分頁會說一聲。"""
    return bool(senders() and value("address"))
