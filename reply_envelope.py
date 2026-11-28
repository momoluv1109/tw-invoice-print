"""回郵信封:附在發票裡、讓客戶寄支票回來的橫式信封(郵局的國內掛號信封)。不含任何視窗或印表機程式碼。

收件人是自己公司,和現在蓋的回郵章一樣;右下角多印回郵批號的條碼,下面是號碼。
回郵批號是 民國年 3 碼 + 當年流水號 4 碼(例如 1150237),和 ERP 收票、出貨資訊整理用的是同一個號碼,
支票寄回來時掃一下條碼就知道是哪一封。

位置都用信封橫放時的座標,單位 pt,原點在紙張左上角:x 往右,y 往下。
預設位置是從掃描的空白信封量出來的,第一次請先用白紙試印。
"""
import datetime
import re

import code128
import envelope
import organization as org

MM = 72 / 25.4
KAI, LATIN = envelope.KAI, envelope.LATIN
# 回郵信封就是「信封 DL」大小,固定用驅動程式內建的 DL(代號 27),不用自訂大小,也不能換。
# 印表機實際給的紙不是 220×110 時,win_print 會在印之前擋下來。
PAPER_NUM = 27
PAGE_MM = (220.0, 110.0)                # 信封 DL 橫放:寬 220、高 110 公厘
PRINTER_SETTING, FLIP_SETTING = "reply_printer", "reply_flip"

# 收件人:自己公司。電話照回郵章上的。
RECIPIENT_TEL = org.sender_tels()       # {簡稱: 電話},印在回郵信封的收件人下面
RECIPIENTS = tuple(envelope.SENDER_NAMES)       # 可以當收件人的自己公司;沒電話的也能選
ZIP = envelope.SENDER_ZIP
ADDRESS_LINES = org.address_lines()

BATCH = re.compile(r"\d{7}")
YEAR_DIGITS, SEQ_DIGITS = 3, 4
MAX_COPIES = 50
# 條碼:一個模組 0.165 公厘(約 6.5 mil),600 dpi 的印表機是 4 個點;條碼含前後留白約 18 × 5.5 公厘。
# 再小一般掃描器就不好讀了。
MODULE_MM = 0.165
BAR_HEIGHT_MM = 5.5
DIGITS_GAP_MM = 3.0                     # 號碼的基線在條碼下緣下面多遠
BATCH_FIELD = "batch"


def _field(label, x_mm, y_mm, size, font, fit_mm=0.0, sample=""):
    return {"label": label, "x": x_mm * MM, "y": y_mm * MM, "size": size, "font": font, "fit": fit_mm * MM, "sample": sample}


def default_layout():
    """x 是字的起點、y 是基線;條碼那一格的 x 是條碼中線、y 是條碼上緣。
    條碼在右下角,離右邊和下面都還有約 8 公厘,在印表機印得到的範圍內(四邊約 4.2 公厘印不到)。"""
    return {"fields": {
        "zip": _field("郵遞區號", 104.0, 54.2, 18, LATIN),
        "addr1": _field("地址第一行", 104.0, 61.7, 18, KAI),
        "addr2": _field("地址第二行", 111.0, 69.8, 18, KAI),
        "name": _field("公司名稱", 104.0, 77.3, 16, KAI, fit_mm=66.0),
        "tel": _field("電話", 102.5, 83.9, 16, LATIN),
        BATCH_FIELD: _field("條碼與回郵批號", 203.0, 93.5, 8, LATIN, sample="1150000"),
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


# ---------------------------------------------------------------- 回郵批號
def roc_year(date=None):
    return (date or datetime.date.today()).year - 1911


def valid_batch(text):
    return bool(BATCH.fullmatch(text or ""))


def batch_text(year, seq):
    return f"{year:0{YEAR_DIGITS}d}{seq:0{SEQ_DIGITS}d}"


def batch_run(first, count):
    """從 first 開始連號 count 個。超過當年 9999 號時丟出 ValueError。"""
    year, seq = int(first[:YEAR_DIGITS]), int(first[YEAR_DIGITS:])
    if seq + count - 1 >= 10 ** SEQ_DIGITS:
        raise ValueError(f"流水號超過 {10 ** SEQ_DIGITS - 1}")
    return [batch_text(year, seq + k) for k in range(count)]


def next_batch(used, year):
    """今年用過的最大號加一;今年還沒用過時回傳空字串(要自己輸入,接著出貨資訊整理上的號碼)。"""
    seqs = [int(b[YEAR_DIGITS:]) for b in used if valid_batch(b) and int(b[:YEAR_DIGITS]) == year]
    if not seqs or max(seqs) + 1 >= 10 ** SEQ_DIGITS:
        return ""
    return batch_text(year, max(seqs) + 1)


def problems(first, count, recipient, used, year):
    """回傳 (必須修正的錯誤, 僅需提醒的事項)。used 是印過的回郵批號。"""
    errors, warnings = [], []
    if recipient not in RECIPIENTS:     # 電話可以沒填,公司一定要選
        errors.append("請選擇收件公司")
    if not isinstance(count, int) or not 1 <= count <= MAX_COPIES:
        errors.append(f"張數要在 1 到 {MAX_COPIES} 之間")
    if not valid_batch(first):
        errors.append("回郵批號要 7 碼數字:民國年 3 碼 + 流水號 4 碼,例如 1150237")
    if errors:
        return errors, warnings
    try:
        run = batch_run(first, count)
    except ValueError as exc:
        return [str(exc)], warnings
    if int(first[:YEAR_DIGITS]) != year:
        warnings.append(f"回郵批號的年份是 {first[:YEAR_DIGITS]},今年是 {year}")
    used = set(used)
    repeated = [b for b in run if b in used]
    if repeated:
        warnings.append("這些回郵批號印過了:" + "、".join(repeated))
    return errors, warnings


# ---------------------------------------------------------------- 要印的內容
def values_for(recipient, batch):
    """每一格的文字。收件公司沒選時公司名稱和電話是空的。"""
    return {"zip": ZIP, "addr1": ADDRESS_LINES[0], "addr2": ADDRESS_LINES[1],
            "name": envelope.SENDER_NAMES.get(recipient, ""), "tel": RECIPIENT_TEL.get(recipient, ""), BATCH_FIELD: batch}


def _text(fid, text, font, size, x, y, align="left"):
    return {"field": fid, "kind": "text", "text": text, "font": font, "size": size, "x": x, "y": y, "align": align}


def batch_pieces(field, batch):
    """條碼那一格:條碼,下面是號碼。"""
    x, top = field["x"], field["y"]
    height = BAR_HEIGHT_MM * MM
    return [{"field": BATCH_FIELD, "kind": "barcode", "x": x, "y": top, "h": height,
             "modules": code128.modules(batch), "module_mm": MODULE_MM},
            _text(BATCH_FIELD, batch, field["font"], field["size"], x, top + height + DIGITS_GAP_MM * MM, "center")]


def pieces_for(layout, values, measure, samples=False):
    """算出每段字和條碼的位置。measure(字型, 字級, 文字) 回傳寬度(pt)。沒有內容的格子跳過,samples 時畫範例。"""
    pieces = []
    for fid, field in layout["fields"].items():
        text = values.get(fid) or (field["sample"] if samples else "")
        if not text:
            continue
        if fid == BATCH_FIELD:
            pieces += batch_pieces(field, text)
            continue
        size = field["size"]
        if field["fit"] and measure(field["font"], size, text) > field["fit"]:
            size *= field["fit"] / measure(field["font"], size, text)
        pieces.append(_text(fid, text, field["font"], size, field["x"], field["y"]))
    return pieces


def print_items(pieces, page_pt, flip=False):
    """轉成印表機要畫的東西。flip 時整張轉 180 度(信封反著進紙時用)。page_pt 是紙張 (寬, 高)。"""
    width, height = page_pt
    items = []
    for p in pieces:
        if p["kind"] == "barcode":
            item = {key: p[key] for key in ("kind", "x", "y", "h", "modules", "module_mm")}
            if flip:
                item.update(x=width - p["x"], y=height - p["y"] - p["h"], modules=p["modules"][::-1])
        else:
            item = {"text": p["text"], "x": p["x"], "y": p["y"], "font": p["font"], "size": p["size"], "align": p["align"],
                    "pitch": 0.0, "angle": 0}
            if flip:
                # 轉 180 度後字往左寫、基線在字的上方,對齊方式不用改
                item.update(x=width - p["x"], y=height - p["y"], angle=180)
        items.append(item)
    return items


def record_fields(batch, recipient, buyer="", erp_invoice=""):
    """列印紀錄要留下的內容;掃描回郵批號時靠這些找到是寄給誰的。"""
    return {"reply_batch": batch, "recipient": recipient, "buyer": buyer.strip(), "erp_invoice": erp_invoice}
