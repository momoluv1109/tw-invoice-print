"""發票計算與版面資料。不含任何視窗或印表機程式碼。"""
import copy
import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

MM = 72 / 25.4              # 1 公厘 = 幾點 (pt)
ROWS = 5
TAX_RATE = Decimal("0.05")
CHINESE_DIGITS = "零壹貳叁肆伍陸柒捌玖"
CHINESE_CELLS = 9           # 發票上的大寫欄位:億仟佰拾萬仟佰拾元
PAGE_W_MM, PAGE_H_MM = 210.0, 120.0            # 手寫三聯式發票
REGISTER_W_MM, REGISTER_H_MM = 76.0, 140.0     # 三聯式收銀機結帳紙(3×5.5 吋,業界通用規格)

# 兩種發票表單。代號會存進版面檔,所以不要改字串。
HANDWRITTEN, REGISTER = "手寫三聯", "收銀機三聯"
FORM_NAMES = {HANDWRITTEN: "手寫三聯式發票(210×120)", REGISTER: "三聯式收銀機結帳紙(76×140)"}

NAME_FONT, NUM_FONT = "新細明體", "Verdana"
MAX_PRICE_PLACES = 4        # 單價最多印到小數第四位
STAMP = "stamp"             # 版面上印章那一格的代號


def parse_number(text):
    """把使用者輸入轉成 Decimal;空白或不是數字時回傳 None。"""
    text = (text or "").replace(",", "").strip()
    if not text:
        return None
    try:
        value = Decimal(text)
    except InvalidOperation:
        return None
    return value if value.is_finite() else None


def round_half_up(value):
    return int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def format_int(value):
    return f"{value:,}"


def format_number(value):
    """3000 -> 3,000;12.50 -> 12.5"""
    return format(value.normalize() if value % 1 else value.quantize(Decimal(1)), ",f")


def round_price(value, places=None):
    """單價四捨五入到 places 位小數;places 是 None 時照輸入,不動。"""
    if value is None or places is None:
        return value
    return value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def format_price(value, places=None):
    """places 是 None 時和 format_number 一樣;有給就固定印幾位小數:85 -> 85.00。"""
    if places is None:
        return format_number(value)
    return format(round_price(value, places), ",f")


def chinese_amount(total):
    """10500 -> 零零零零壹零伍零零"""
    if total < 0 or total >= 10 ** CHINESE_CELLS:
        raise ValueError("金額超出發票大寫欄位")
    return "".join(CHINESE_DIGITS[int(d)] for d in f"{total:0{CHINESE_CELLS}d}")


def valid_tax_id(tax_id):
    """台灣統一編號檢查碼。"""
    if not re.fullmatch(r"\d{8}", tax_id or ""):
        return False
    total = 0
    for digit, weight in zip(tax_id, (1, 2, 1, 2, 1, 2, 4, 1)):
        product = int(digit) * weight
        total += product // 10 + product % 10
    if tax_id[6] == "7":        # 第七碼為 7 時,乘積 28 可視為 1 或 0
        return (total - 9) % 5 == 0 or (total - 10) % 5 == 0
    return total % 5 == 0


def valid_invoice_no(number):
    """統一發票號碼:兩個英文字母加八個數字。"""
    return re.fullmatch(r"[A-Z]{2}\d{8}", number or "") is not None


def compute(rows, totals=None, price_places=None):
    """rows: [(品名, 數量文字, 單位, 單價文字)];回傳每列金額與合計。totals 是 ERP 的合計,有給就照它,不重算。
    price_places:單價取到小數第幾位。金額用取過位數的單價算,印出來的數量乘單價才會等於金額。"""
    amounts = []
    for _, qty, _, price in rows:
        q, p = parse_number(qty), round_price(parse_number(price), price_places)
        amounts.append(round_half_up(q * p) if q is not None and p is not None else None)
    subtotal = sum(a for a in amounts if a is not None)
    tax = round_half_up(subtotal * TAX_RATE)
    return {"amounts": amounts, "subtotal": subtotal, "tax": tax, "total": subtotal + tax, **(totals or {})}


def build_values(buyer, tax_id, month, day, rows, totals=None, price_places=None, show_qty_price=True):
    """產生要印在每一格的文字;空的格子不在結果中。
    show_qty_price 是 False 時數量和單價都不印,只印品名和金額。"""
    result = compute(rows, totals, price_places)
    values = {"buyer": buyer.strip(), "taxid": tax_id.strip()}
    if str(month).strip():
        values["month"] = f"{int(month):02d}"
    if str(day).strip():
        values["day"] = f"{int(day):02d}"
    for i, (name, qty, unit, price) in enumerate(rows, 1):
        q, p, amount = parse_number(qty), parse_number(price), result["amounts"][i - 1]
        values[f"name{i}"] = name.strip()
        if show_qty_price:
            values[f"qty{i}"] = f"{format_number(q)}{unit.strip()}" if q is not None else ""
            values[f"price{i}"] = format_price(p, price_places) if p is not None else ""
        values[f"amt{i}"] = format_int(amount) if amount is not None else ""
    if result["subtotal"] > 0:
        values["subtotal"] = format_int(result["subtotal"])
        values["tax"] = format_int(result["tax"])
        values["total"] = format_int(result["total"])
        values["vmark"] = "V"
        values["chinese"] = chinese_amount(result["total"])
    return {k: v for k, v in values.items() if v}, result


def invoice_problems(buyer, tax_id, month, day, rows, price_places=None):
    """回傳 (必須修正的錯誤, 僅需提醒的事項)。"""
    errors, warnings = [], []
    if not buyer.strip():
        errors.append("請選擇公司或輸入買受人")
    if not tax_id.strip():
        warnings.append("這家公司沒有統一編號")
    elif not valid_tax_id(tax_id.strip()):
        warnings.append(f"統一編號 {tax_id.strip()} 檢查碼不正確")
    try:
        if not 1 <= int(month) <= 12 or not 1 <= int(day) <= 31:
            raise ValueError
    except (TypeError, ValueError):
        errors.append("日期不正確")
    filled = 0
    for i, (name, qty, unit, price) in enumerate(rows, 1):
        if not (name.strip() or qty.strip() or price.strip()):
            continue
        filled += 1
        q, typed = parse_number(qty), parse_number(price)
        p = round_price(typed, price_places)
        if p is not None and p != typed and p > 0:
            warnings.append(f"第 {i} 列單價 {format_number(typed)} 會四捨五入成 {format_price(p, price_places)}")
        if not name.strip():
            errors.append(f"第 {i} 列沒有品名")
        if q is None or q <= 0:
            errors.append(f"第 {i} 列數量不正確")
        if p is None or p <= 0:
            errors.append(f"第 {i} 列單價不正確")
    if not filled:
        errors.append("請至少輸入一個品項")
    elif not errors and compute(rows, price_places=price_places)["total"] >= 10 ** CHINESE_CELLS:
        errors.append("金額超出發票大寫欄位")
    return errors, warnings


# ---------------------------------------------------------------- 版面

def _field(label, x, y, font, size, align="left", pitch=0.0, col=None, row=None, sample=""):
    return {"label": label, "x": x, "y": y, "font": font, "size": size, "align": align,
            "pitch": pitch, "col": col, "row": row, "sample": sample}


def _stamp_field(x_mm, y_mm, width_mm):
    """印章圖片:x、y 是左上角(pt),w 是寬度(公厘),高度照圖片比例。"""
    field = _field("印章", x_mm * MM, y_mm * MM, NAME_FONT, 10)
    field.update(kind="image", w=width_mm)
    return field


STAMP_WIDTH_RANGE = (10.0, 100.0)   # 印章寬度可以調的範圍(公厘)


# x:文字起點(靠右時為終點),y:文字基線,單位皆為 pt,原點在紙張左上角。
# 預設值是實際印在 210×120 公厘手寫三聯式發票上、對準後存下來的位置。
ROW_BASELINES = (119.4, 135.8, 153.0, 170.0, 187.0)
QTY_SIZES = (9.5, 9.5, 9.5, 10, 10)    # 前三列數量欄位比較窄,字小半號
# 舊版的預設值,統編與大寫的字距算得不準。版面裡還是這些值就代表沒手動調過,改用現在的預設。
OUTDATED_DEFAULTS = {"taxid": {"x": 107.7, "pitch": 15.31}, "month": {"x": 313.1},
                     "chinese": {"x": 86.8, "pitch": 19.58}}


def _handwritten_fields():
    fields = {
        "buyer": _field("買受人", 126.6, 54.5, NAME_FONT, 12, sample="買受人公司全名"),
        "taxid": _field("統一編號", 133.0, 72.0, NUM_FONT, 12, pitch=16.16, sample="12345678"),
        "month": _field("月", 347.0, 72.1, NUM_FONT, 12, col="date", sample="10"),
        "day": _field("日", 377.6, 72.7, NUM_FONT, 12, col="date", sample="22"),
    }
    for i, y in enumerate(ROW_BASELINES, 1):
        name_y = 135.2 if i == 2 else y     # 第二列品名實際對準的位置比其他欄位高一點
        fields[f"name{i}"] = _field(f"品名{i}", 91.8, name_y, NAME_FONT, 11, col="name", row=i, sample=f"品名{i}")
        fields[f"qty{i}"] = _field(f"數量{i}", 227.9, y, NUM_FONT, QTY_SIZES[i - 1], "right", col="qty", row=i, sample="100kg")
        fields[f"price{i}"] = _field(f"單價{i}", 253.8, y, NUM_FONT, 10, col="price", row=i, sample="85")
        fields[f"amt{i}"] = _field(f"金額{i}", 343.9, y, NUM_FONT, 10, "right", col="amt", row=i, sample="8,500")
    fields["subtotal"] = _field("銷售額合計", 343.9, 204.4, NUM_FONT, 10, "right", col="totals", sample="8,500")
    fields["tax"] = _field("營業稅", 343.9, 224.2, NUM_FONT, 10, "right", col="totals", sample="425")
    fields["total"] = _field("總計", 343.9, 242.0, NUM_FONT, 10, "right", col="totals", sample="8,925")
    fields["vmark"] = _field("應稅 V", 181.8, 226.6, NUM_FONT, 11, sample="V")
    fields["chinese"] = _field("大寫金額", 122.1, 262.3, NAME_FONT, 11, pitch=26.36, sample="零零零零零捌玖貳伍")
    # 「營業人蓋用統一發票專用章」那一格在右半邊。估計的位置,請印對位測試頁再拖到框裡。
    fields[STAMP] = _stamp_field(150.0, 38.0, 40.0)
    return fields


# 收銀機結帳紙只有 76 公厘寬(215.4 pt),所以字體小一號、品名欄位往左靠。
# 這裡是估計的起點,不是從實際表單量出來的;請用「對位測試頁」印一張再微調。
REGISTER_ROW_BASELINES = (150.0, 172.0, 194.0, 216.0, 238.0)


def _register_fields():
    fields = {
        "buyer": _field("買受人", 45.0, 70.0, NAME_FONT, 9, sample="買受人公司全名"),
        "taxid": _field("統一編號", 45.0, 92.0, NUM_FONT, 9, pitch=12.0, sample="12345678"),
        "month": _field("月", 110.0, 112.0, NUM_FONT, 9, col="date", sample="10"),
        "day": _field("日", 150.0, 112.0, NUM_FONT, 9, col="date", sample="22"),
    }
    for i, y in enumerate(REGISTER_ROW_BASELINES, 1):
        fields[f"name{i}"] = _field(f"品名{i}", 10.0, y, NAME_FONT, 8, col="name", row=i, sample=f"品名{i}")
        fields[f"qty{i}"] = _field(f"數量{i}", 108.0, y, NUM_FONT, 8, "right", col="qty", row=i, sample="100kg")
        fields[f"price{i}"] = _field(f"單價{i}", 116.0, y, NUM_FONT, 8, col="price", row=i, sample="85")
        fields[f"amt{i}"] = _field(f"金額{i}", 205.0, y, NUM_FONT, 8, "right", col="amt", row=i, sample="8,500")
    fields["subtotal"] = _field("銷售額合計", 205.0, 280.0, NUM_FONT, 8, "right", col="totals", sample="8,500")
    fields["tax"] = _field("營業稅", 205.0, 302.0, NUM_FONT, 8, "right", col="totals", sample="425")
    fields["total"] = _field("總計", 205.0, 324.0, NUM_FONT, 8, "right", col="totals", sample="8,925")
    fields["vmark"] = _field("應稅 V", 55.0, 302.0, NUM_FONT, 9, sample="V")
    fields["chinese"] = _field("大寫金額", 20.0, 356.0, NAME_FONT, 8, pitch=19.0, sample="零零零零零捌玖貳伍")
    fields[STAMP] = _stamp_field(38.0, 100.0, 30.0)
    return fields


# 每種表單的紙張大小與預設位置。順序就是下拉選單的順序。
FORMS = {
    HANDWRITTEN: {"page": (PAGE_W_MM, PAGE_H_MM), "fields": _handwritten_fields},
    REGISTER: {"page": (REGISTER_W_MM, REGISTER_H_MM), "fields": _register_fields},
}


def default_layout(form=HANDWRITTEN):
    """某一種表單的原始版面。沒給 form 就是手寫三聯,舊的呼叫方式不受影響。"""
    if form not in FORMS:
        form = HANDWRITTEN
    width, height = FORMS[form]["page"]
    return {"form": form, "page_w_mm": width, "page_h_mm": height, "fields": FORMS[form]["fields"]()}


def merge_layout(saved):
    """以預設版面為底,套用存檔的位置與字型,避免舊存檔缺欄位。

    存檔沒有 "form" 的就是舊檔,一律當成手寫三聯,不然已經調好的位置會被換掉。
    """
    form = saved.get("form") if isinstance(saved, dict) else None
    layout = default_layout(form if form in FORMS else HANDWRITTEN)
    if not isinstance(saved, dict):
        return layout
    for key in ("page_w_mm", "page_h_mm"):
        if isinstance(saved.get(key), (int, float)) and saved[key] > 0:
            layout[key] = float(saved[key])
    for fid, values in (saved.get("fields") or {}).items():
        if fid in layout["fields"] and isinstance(values, dict):
            # 舊預設值只存在手寫三聯,收銀機版面不必比對。
            outdated = OUTDATED_DEFAULTS.get(fid, {}) if layout["form"] == HANDWRITTEN else {}
            for key in ("x", "y", "size", "pitch"):
                if isinstance(values.get(key), (int, float)) and values[key] != outdated.get(key):
                    layout["fields"][fid][key] = float(values[key])
            if "w" in layout["fields"][fid] and isinstance(values.get("w"), (int, float)):
                low, high = STAMP_WIDTH_RANGE
                layout["fields"][fid]["w"] = min(max(float(values["w"]), low), high)
            if values.get("align") in ("left", "right"):
                layout["fields"][fid]["align"] = values["align"]
            if isinstance(values.get("font"), str) and values["font"]:
                layout["fields"][fid]["font"] = values["font"]
    return layout


def layout_to_save(layout):
    fields = {fid: {k: f[k] for k in ("x", "y", "font", "size", "align", "pitch", "w") if k in f}
              for fid, f in layout["fields"].items()}
    return {"form": layout.get("form", HANDWRITTEN), "page_w_mm": layout["page_w_mm"],
            "page_h_mm": layout["page_h_mm"], "fields": fields}


def group_members(layout, fid, mode):
    """依移動模式回傳會一起移動的格子。"""
    fields = layout["fields"]
    if mode == "all":
        return list(fields)
    field = fields[fid]
    if mode == "col" and field["col"]:
        return [k for k, f in fields.items() if f["col"] == field["col"]]
    if mode == "row" and field["row"]:
        return [k for k, f in fields.items() if f["row"] == field["row"]]
    return [fid]


def print_items(layout, values):
    """轉成印表機要畫的文字清單。印章是圖片,另外由 stamp_item 產生。"""
    items = []
    for fid, field in layout["fields"].items():
        if field.get("kind") == "image":
            continue
        text = values.get(fid, "")
        if text:
            item = copy.copy(field)
            item["text"] = text
            items.append(item)
    return items


def sample_values(layout):
    return {fid: f["sample"] for fid, f in layout["fields"].items() if f["sample"]}


def stamp_size(layout, image_px):
    """印章在紙上的 (寬, 高) pt。image_px 是圖片的 (寬, 高) 像素;沒有圖時當成正方形。"""
    width = layout["fields"][STAMP]["w"] * MM
    if not image_px or not image_px[0]:
        return width, width
    return width, width * image_px[1] / image_px[0]


def stamp_item(layout, image):
    """印表機要畫的印章。image 是 {"width", "height", "bgr"}:像素寬高與由下往上排的 24 位元 BGR 資料(見 stamp.py)。"""
    field = layout["fields"][STAMP]
    width, height = stamp_size(layout, (image["width"], image["height"]))
    return {"kind": "image", "x": field["x"], "y": field["y"], "w": width, "h": height, **image}
