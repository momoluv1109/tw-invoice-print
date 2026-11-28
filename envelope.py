"""直式中式信封:版面、每個字的位置、從舊信封帶入內容。不含任何視窗或印表機程式碼。

位置都用信封直放時的座標,單位 pt,原點在左上角:u 往右,v 往下。
印的時候和 Word 檔一樣是橫向的紙(219×105 公厘),中文躺著印,信封轉正後才是直的。
地址裡的數字和英文字母和中文一樣正著印、一個字一格(像 Word 信封裡打全形數字);
電話的數字和英文則順著直行方向躺著。預設值是從現有 Word 信封量出來的。
"""
import datetime
import re

import organization as org


WIDTH_PT, HEIGHT_PT = 297.7, 620.9      # 直放時的寬、高
LONG_MM, SHORT_MM = 219.0, 105.0        # 印表機上的紙
# 預設用驅動程式內建的「信封 DL」(220×110 公厘)。自訂大小有些驅動程式會不出聲地換成 A4,
# 內容就會整個位移;內建的信封大小每一台都認得。信封實際 218×100,多出來的寬度落在印不到的邊界內。
# settings.json 的 "envelope_paper" 可以換成別的代號,設成 null 則改回自訂 219×105。
PAPER_NUM = 27
PAPER_SETTING = "envelope_paper"
KAI, LATIN = "標楷體", "Verdana"
COLUMN, ACROSS = "column", "across"     # 直行;轉正後橫著寫的字(郵遞區號、內容物、收)
BASELINE_FROM_TOP = 0.86                # 中文字的基線離字框頂端多遠(字高的比例)
LATIN_MIDDLE = 0.36                     # 數字中線離基線多遠(字高的比例)
CONTENT_PREFIX = "內容物:"
CONTENT_LINE_PT, CONTENT_INDENT_PT = 12.0, 32.0
MAX_CONTENT_LINES = 4
# 自己公司的資料在 organization.json,不寫死在程式裡,換一家公司用也不必改程式
SENDER_NAMES = org.sender_names()       # {簡稱: 公司全名}
SENDER_ADDRESS = org.value("address")
SENDER_TEL = org.value("envelope_tel")
SENDER_ZIP = org.value("zip")
ZIP_HEAD, ZIP_DIGITS = 3, 6
WIDE_CHAR = re.compile(r"[^\x00-\x7f]")
LEADING_ZIP = re.compile(r"^\s*(\d{3,6})\s*")
NUMBER_IN_BRACKETS = re.compile(r"[((][^()()]*\d[^()()]*[))]")
LABELLED_NUMBER = re.compile(r"^[((]?\s*([^\d::()()]+?)\s*(?:[::]\s*\S.*|\d.*)$")
UNFILLED_LABEL = re.compile(r"[::]\s*$")
HAS_DIGIT = re.compile(r"\d")
UPRIGHT_ASCII = re.compile(r"[0-9A-Za-z]")


def _field(label, kind, x, y, size, font=KAI, latin=None, pitch=0.0, fit=0.0, sample="", upright_digits=False):
    """upright_digits:直行裡的數字和英文字母正著印、一個字一格,不躺著(地址用;電話照舊躺著)。"""
    return {"label": label, "kind": kind, "x": x, "y": y, "size": size, "font": font, "latin": latin or font,
            "pitch": pitch, "fit": fit, "sample": sample, "upright_digits": upright_digits}


def default_layout():
    """fit 是這一格最長能佔多少 pt,字太多時自動縮小。COLUMN 的 x 是這行的中線,ACROSS 的 x 是起點、y 是基線。"""
    return {"fields": {
        "zip1": _field("郵遞區號前3碼", ACROSS, 134.0, 37.5, 18, LATIN, pitch=22.7, sample="100"),
        "zip2": _field("郵遞區號後3碼", ACROSS, 207.8, 37.5, 18, LATIN, pitch=22.7, sample="001"),
        "address": _field("地址", COLUMN, 246.7, 141.8, 18, fit=459, sample="收件地址", upright_digits=True),
        "tel": _field("電話", COLUMN, 217.2, 183.0, 14, latin=LATIN, fit=420, sample="TEL: 02-12345678"),
        "to": _field("收件人", COLUMN, 174.4, 141.8, 18, fit=459, sample="採購部門"),
        "name": _field("公司名稱", COLUMN, 141.1, 103.4, 28, fit=360, sample="收件公司名稱"),
        "shou": _field("收", ACROSS, 142.7, 495.0, 28, sample="收"),
        "sender": _field("寄件公司", COLUMN, 91.3, 280.7, 16, fit=320, sample="寄件公司"),
        "sender_addr": _field("寄件地址", COLUMN, 69.3, 308.7, 14, fit=300, sample=SENDER_ADDRESS, upright_digits=True),
        "sender_tel": _field("寄件電話", COLUMN, 46.0, 280.7, 14, latin=LATIN, fit=330, sample=SENDER_TEL),
        "sender_zip1": _field("寄件郵遞區號前3碼", ACROSS, 10.7, 577.0, 18, LATIN, pitch=13.4, sample="236"),
        "sender_zip2": _field("寄件郵遞區號後3碼", ACROSS, 68.0, 577.0, 18, LATIN, pitch=13.4, sample="029"),
        "contents": _field("內容物", ACROSS, 131.5, 567.0, 8, fit=155, sample=f"{CONTENT_PREFIX}出貨發票"),
    }}


def merge_layout(saved):
    """以預設版面為底,套用存檔的位置,避免舊存檔缺欄位。"""
    layout = default_layout()
    fields = saved.get("fields") if isinstance(saved, dict) else None
    for fid, values in (fields or {}).items():
        if fid in layout["fields"] and isinstance(values, dict):
            for key in ("x", "y"):
                if isinstance(values.get(key), (int, float)):
                    layout["fields"][fid][key] = float(values[key])
    return layout


def layout_to_save(layout):
    return {"fields": {fid: {"x": f["x"], "y": f["y"]} for fid, f in layout["fields"].items()}}


# ---------------------------------------------------------------- 要印的內容
def split_zip(text):
    digits = re.sub(r"\D", "", text or "")[:ZIP_DIGITS]
    return digits[:ZIP_HEAD], digits[ZIP_HEAD:]


def values_for(data):
    """表單的資料變成每一格的文字。"""
    zip1, zip2 = split_zip(data.get("zip"))
    lines = [line.strip() for line in data.get("contents", []) if line.strip()]
    if lines:
        lines[0] = CONTENT_PREFIX + re.sub(rf"^{CONTENT_PREFIX}", "", lines[0])
    tel = (data.get("tel") or "").strip()
    sender_zip1, sender_zip2 = split_zip(SENDER_ZIP)
    return {"zip1": zip1, "zip2": zip2, "address": (data.get("address") or "").strip(),
            "tel": f"TEL: {tel}" if tel else "", "to": (data.get("to") or "").strip(), "name": (data.get("name") or "").strip(),
            "shou": "收" if (data.get("name") or "").strip() else "", "contents": lines,
            "sender": SENDER_NAMES.get(data.get("sender"), ""), "sender_addr": SENDER_ADDRESS, "sender_tel": SENDER_TEL,
            "sender_zip1": sender_zip1, "sender_zip2": sender_zip2}


def _piece(fid, text, font, size, u, v, upright):
    return {"field": fid, "text": text, "font": font, "size": size, "u": u, "v": v, "upright": upright}


def _runs(text):
    """切成一段段:中文一個字一段,連續的半形字一段。"""
    runs, ascii_run = [], ""
    for ch in text:
        if WIDE_CHAR.match(ch):
            if ascii_run:
                runs.append(ascii_run)
                ascii_run = ""
            runs.append(ch)
        else:
            ascii_run += ch
    return runs + [ascii_run] if ascii_run else runs


def upright_text(text):
    """半形數字和英文字母換成全形,直行裡就會和中文一樣正著、一格一個字。- ( ) 這類符號照舊躺著,直行裡才是直的。"""
    return UPRIGHT_ASCII.sub(lambda m: chr(ord(m[0]) + 0xFEE0), text)


def _column_pieces(fid, field, text, measure):
    if field.get("upright_digits"):
        text = upright_text(text)
    runs = _runs(text)

    def length(size):
        return sum(size if WIDE_CHAR.match(run) else measure(field["latin"], size, run) for run in runs)

    size = field["size"]
    if field["fit"] and length(size) > field["fit"]:
        size *= field["fit"] / length(size)
    pieces, v = [], field["y"]
    for run in runs:
        if WIDE_CHAR.match(run):
            pieces.append(_piece(fid, run, field["font"], size, field["x"] - size / 2, v + size * BASELINE_FROM_TOP, True))
            v += size
        else:
            pieces.append(_piece(fid, run, field["latin"], size, field["x"] - size * LATIN_MIDDLE, v, False))
            v += measure(field["latin"], size, run)
    return pieces


def _across_pieces(fid, field, text, measure, u, v):
    size = field["size"]
    if field["pitch"]:
        return [_piece(fid, ch, field["font"], size, u + i * field["pitch"], v, True) for i, ch in enumerate(text)]
    width = measure(field["font"], size, text)
    if field["fit"] and width > field["fit"]:
        size *= field["fit"] / width
    return [_piece(fid, text, field["font"], size, u, v, True)]


def pieces_for(layout, values, measure, samples=False):
    """算出每段字的位置。measure(字型, 字級, 文字) 回傳寬度(pt)。沒有內容的格子跳過,samples 時畫範例。"""
    pieces = []
    for fid, field in layout["fields"].items():
        text = values.get(fid) or (field["sample"] if samples else "")
        if not text:
            continue
        if fid == "contents":
            lines = [text] if isinstance(text, str) else text
            for i, line in enumerate(lines):
                pieces += _across_pieces(fid, field, line, measure, field["x"] + (CONTENT_INDENT_PT if i else 0),
                                         field["y"] + i * CONTENT_LINE_PT)
        elif field["kind"] == COLUMN:
            pieces += _column_pieces(fid, field, text, measure)
        else:
            pieces += _across_pieces(fid, field, text, measure, field["x"], field["y"])
    return pieces


def print_items(pieces):
    """轉成印表機要畫的文字:橫向的紙,x 是信封的 v,y 從信封右邊算起。直立的字要轉 90 度。"""
    return [{"text": p["text"], "x": p["v"], "y": WIDTH_PT - p["u"], "font": p["font"], "size": p["size"], "align": "left",
             "pitch": 0.0, "angle": 90 if p["upright"] else 0} for p in pieces]


def problems(data):
    """回傳 (必須修正的錯誤, 僅需提醒的事項)。"""
    errors, warnings = [], []
    if not (data.get("name") or "").strip():
        errors.append("請輸入收件公司")
    if not (data.get("address") or "").strip():
        errors.append("請輸入地址")
    if data.get("sender") not in SENDER_NAMES:
        errors.append("請選擇寄件公司")
    digits = re.sub(r"\D", "", data.get("zip") or "")
    if len(digits) != ZIP_DIGITS:
        warnings.append(f"郵遞區號是 {len(digits)} 碼,新信封有 {ZIP_DIGITS} 格" if digits else "沒有郵遞區號")
    lines = [line for line in data.get("contents", []) if line.strip()]
    unfilled = [line.strip() for line in lines if UNFILLED_LABEL.search(line)]
    if unfilled:
        warnings.append("內容物還沒填:" + "、".join(unfilled))
    if len(lines) > MAX_CONTENT_LINES:
        warnings.append(f"內容物有 {len(lines)} 行,信封上放得下 {MAX_CONTENT_LINES} 行")
    return errors, warnings


# ---------------------------------------------------------------- 帶入資料
def carried_line(line):
    """上一封的內容物帶到這一封:單號、批號是上一次的,只留下標題讓人填。回傳 None 表示不帶。"""
    line = line.strip()
    if not HAS_DIGIT.search(line):
        return line
    without = NUMBER_IN_BRACKETS.sub("", line).strip()
    if without and not HAS_DIGIT.search(without):
        return without
    match = LABELLED_NUMBER.match(line)
    if not match or "月" in match.group(1):
        return None
    return f"{match.group(1)}:"


def invoice_line(date, old=""):
    """這次的發票那一行。上次有打星號就照舊。"""
    return f"{date}出貨發票" + ("*" if old.rstrip().endswith("*") else "")


def next_contents(old_lines, date):
    """依上一封的內容物排出這一封的:第一行是這次的發票,其他固定會附的照舊。"""
    first = next((line for line in old_lines if "發票" in line), "")
    rest = (carried_line(line) for line in old_lines if line is not first and "發票" not in line)
    return [invoice_line(date, first)] + [line for line in rest if line]


def from_row(row, date):
    """從一封舊信封帶入。"""
    return {"zip": row["zip"], "address": row["address"], "tel": row["tel"], "to": row["to"], "name": row["name"],
            "sender": row["sender"], "contents": next_contents(row["contents"], date)}


def from_company(company, date):
    """沒有舊信封時,用公司清單的資料。"""
    address = company.get("bill_addr") or company.get("ship_addr") or company.get("reg_addr") or ""
    match = LEADING_ZIP.match(address)
    return {"zip": match.group(1) if match else "", "address": LEADING_ZIP.sub("", address), "tel": company.get("phone") or "",
            "to": company.get("contact") or "", "name": company["name"], "sender": "", "contents": [invoice_line(date)]}


def date_text(year, month, day):
    """內容物上的日期;月日不合理時用今天。"""
    try:
        return datetime.date(int(year), int(month), int(day)).strftime("%Y%m%d")
    except (TypeError, ValueError):
        return datetime.date.today().strftime("%Y%m%d")


def replace_date(lines, old, new):
    """發票日期改了,內容物跟著改。只換程式自己填上去的日期,人打的不動。"""
    return [line.replace(old, new) if old and old in line else line for line in lines]


def fill_note(company, chosen, reason):
    """帶入後要告訴使用者的事。"""
    notes = [reason] if reason else []
    if chosen is None and company:
        notes.append("沒有舊信封,資料來自公司清單,請確認")
    elif chosen and any(HAS_DIGIT.search(line) and "發票" not in line for line in chosen["contents"]):
        notes.append("上一封的單號不會帶過來,請填這次的")
    return ";".join(notes)


def paper_number(settings, key=PAPER_SETTING, default=PAPER_NUM):
    """信封要用的內建紙張代號;None 表示用自訂大小。設定沒有或不合理時用 default。"""
    if key not in settings:
        return default
    value = settings[key]
    if value is None:
        return None
    if isinstance(value, int) and not isinstance(value, bool) and 0 < value < 2 ** 15:
        return value
    return default


def record_fields(data):
    """列印紀錄要留下的內容,下次帶入時用。"""
    lines = [line.strip() for line in data.get("contents", []) if line.strip()]
    return {"envelope": {key: (data.get(key) or "").strip() for key in ("zip", "address", "tel", "to", "name", "sender")} | {"contents": lines},
            "buyer": (data.get("name") or "").strip(), "page_mm": [LONG_MM, SHORT_MM]}

