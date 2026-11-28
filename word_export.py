"""匯出 Word 檔。內容為 RTF 格式、存成 .doc,不必啟動 Word 也不需另外安裝套件。"""
import datetime
import os
import re

import invoice_core as core
import print_log

TWIPS_PER_PT = 20
CJK_FONT = "新細明體"
MARGIN_TWIPS = 454              # 與現有發票 Word 檔相同的 0.8 公分邊界
LINE_FACTOR = 1.3               # 固定行高 = 字級 × 此倍數
BASELINE_RATIO = 0.8            # Word 固定行高時,基線約在行高的 80% 處
BOX_PADDING_PT = 6              # 文字方塊略寬於文字,避免換行
LIST_PAGE = (16838, 11906)      # A4 橫向
LIST_MARGIN_TWIPS = 720
LIST_COLUMNS = (("時間", 1700), ("類型", 850), ("發票日期", 750), ("買受人", 2600), ("統一編號", 1000),
                ("品項", 3700), ("銷售額", 900), ("營業稅", 750), ("總計", 950), ("來源/印表機", 2198))
BAD_FILE_CHARS = re.compile(r'[\\/:*?"<>|\r\n\t]')
DATE_IN_NAME = re.compile(r"^(.*?\d{8})(.*)$")      # 檔名裡第一個 8 位數的日期,同名時 -2 加在它後面


def _escape(text):
    """RTF 只能放 ASCII,其餘字元轉成 \\uN? 跳脫。"""
    out = []
    data = text.encode("utf-16-le")
    for i in range(0, len(data), 2):
        code = int.from_bytes(data[i:i + 2], "little")
        ch = chr(code) if code < 128 else ""
        if ch == "\n":
            out.append("\\line ")
        elif ch == "\t":
            out.append("\\tab ")
        elif ch in ("\\", "{", "}"):
            out.append("\\" + ch)
        elif ch:
            out.append(ch)
        else:
            out.append(f"\\u{code if code < 32768 else code - 65536}?")
    return "".join(out)


class _Fonts:
    def __init__(self, names=()):
        self.names = list(dict.fromkeys([CJK_FONT, *names]))

    def table(self):
        entries = []
        for i, name in enumerate(self.names):
            if name.isascii():
                charset, text = 0, name
            else:
                charset, text = 136, "".join(f"\\'{b:02x}" for b in name.encode("cp950", "replace"))
            alt = "{\\*\\falt PMingLiU}" if name == CJK_FONT else ""
            entries.append(f"{{\\f{i}\\fnil\\fcharset{charset} {text}{alt};}}")
        return "{\\fonttbl" + "".join(entries) + "}"

    def run(self, name, size):
        """文字格式:英數用指定字型,中文固定用新細明體。"""
        i = self.names.index(name)
        cjk = self.names.index(CJK_FONT)
        return f"\\f{i}\\hich\\af{i}\\dbch\\af{cjk}\\loch\\f{i}\\fs{round(size * 2)}"


def _document(fonts, body):
    return "{\\rtf1\\ansi\\ansicpg950\\deff0\\deflang1028\\uc1" + fonts.table() + "\\viewkind1\n" + body + "}"


def _text_box(item, z, fonts, advance):
    """一個透明文字方塊,方便之後直接在 Word 裡拖曳,與現有發票檔相同。"""
    text, size = item["text"], item["size"]
    pitch = item.get("pitch") or 0
    line = round(size * LINE_FACTOR, 1)
    spacing = ""
    if pitch:
        width = pitch * len(text) + size
        extra = (pitch - advance(item["font"], size, text[0])) * TWIPS_PER_PT
        if ord(text[0]) > 255:      # Word 會把字距加兩次在中文字上
            extra /= 2
        extra = round(extra)
        spacing = f"\\expnd{round(extra / 5)}\\expndtw{extra}"
    else:
        width = sum(advance(item["font"], size, ch) for ch in text) + BOX_PADDING_PT
    is_right = item.get("align") == "right" and not pitch
    left = max(0, item["x"] - width) if is_right else item["x"]
    right = item["x"] if is_right else item["x"] + width
    top = max(0, item["y"] - BASELINE_RATIO * line)
    props = (("shapeType", 202), ("fFilled", 0), ("fLine", 0), ("dxTextLeft", 0), ("dyTextTop", 0),
             ("dxTextRight", 0), ("dyTextBottom", 0), ("posrelh", 1), ("posrelv", 1))
    prop_text = "".join(f"{{\\sp{{\\sn {name}}}{{\\sv {value}}}}}" for name, value in props)
    tw = TWIPS_PER_PT
    return ("{\\shp{\\*\\shpinst"
            f"\\shpleft{round(left * tw)}\\shptop{round(top * tw)}"
            f"\\shpright{round(right * tw)}\\shpbottom{round((top + line + 1) * tw)}"
            f"\\shpfhdr0\\shpbxpage\\shpbxignore\\shpbypage\\shpbyignore\\shpwr3\\shpwrk0\\shpfblwtxt0\\shpz{z}"
            f"{prop_text}"
            f"{{\\shptxt \\pard\\plain\\q{'r' if is_right else 'l'}\\sl-{round(line * tw)}\\slmult0"
            f"{{{fonts.run(item['font'], size)}{spacing} {_escape(text)}}}\\par}}"
            "}}\n")


def invoice_copy(record, advance):
    """把當時實際列印的內容與位置做成一頁 Word 副本。"""
    items = record["items"]
    fonts = _Fonts(item["font"] for item in items)
    width_mm, height_mm = record["page_mm"]
    w = round(width_mm * core.MM * TWIPS_PER_PT)
    h = round(height_mm * core.MM * TWIPS_PER_PT)
    m = MARGIN_TWIPS
    page = (f"\\paperw{w}\\paperh{h}\\margl{m}\\margr{m}\\margt{m}\\margb{m}\n"
            f"\\sectd\\pgwsxn{w}\\pghsxn{h}\\marglsxn{m}\\margrsxn{m}\\margtsxn{m}\\margbsxn{m}\n")
    boxes = "".join(_text_box(item, z, fonts, advance) for z, item in enumerate(items, 1))
    return _document(fonts, page + "\\pard\\plain\n" + boxes + "\\par\n")


def _table_row(cells, fonts, bold=False, header=False):
    border = "".join(f"\\clbrdr{side}\\brdrs\\brdrw10" for side in "tlbr")
    position = 0
    defs = []
    for _, width in LIST_COLUMNS:
        position += width
        defs.append(f"{border}\\cellx{position}")
    style = fonts.run(CJK_FONT, 9) + ("\\b" if bold else "")
    body = "".join(f"\\pard\\plain\\intbl\\ql{{{style} {_escape(str(cell))}}}\\cell\n" for cell in cells)
    return "\\trowd\\trgaph50\\trleft0" + ("\\trhdr" if header else "") + "".join(defs) + "\n" + body + "\\row\n"


def log_list(records, exported_at):
    """發票紀錄清單,每筆一列,含時間。"""
    fonts = _Fonts()
    w, h = LIST_PAGE
    m = LIST_MARGIN_TWIPS
    body = [f"\\paperw{w}\\paperh{h}\\margl{m}\\margr{m}\\margt{m}\\margb{m}\\landscape\n"
            f"\\sectd\\lndscpsxn\\pgwsxn{w}\\pghsxn{h}\\marglsxn{m}\\margrsxn{m}\\margtsxn{m}\\margbsxn{m}\n",
            f"\\pard\\plain{{{fonts.run(CJK_FONT, 14)}\\b {_escape('發票紀錄')}}}\\par\n",
            f"\\pard\\plain{{{fonts.run(CJK_FONT, 9)} {_escape(f'匯出時間:{exported_at},共 {len(records)} 筆')}}}\\par\n",
            _table_row([title for title, _ in LIST_COLUMNS], fonts, bold=True, header=True)]
    for r in records:
        result = r.get("printer") or print_log.source_text(r)
        if r.get("status") != "sent":
            result = f"{result}\n{print_log.status_text(r)}"
        body.append(_table_row([r.get("time", ""), print_log.kind_text(r), print_log.date_text(r), r.get("buyer", ""),
                                r.get("taxid", ""), print_log.rows_text(r, "\n"), r.get("subtotal", ""),
                                r.get("tax", ""), r.get("total", ""), result], fonts))
    body.append("\\pard\\plain\\par\n")
    return _document(fonts, "".join(body))


def write(path, content):
    with open(path, "w", encoding="ascii", newline="") as f:
        f.write(content)


def clean_file_name(text):
    """去掉 Windows 檔名不能用的字元。"""
    return BAD_FILE_CHARS.sub("", text).strip()


def invoice_date(record):
    """發票日期。紀錄只存月、日,年份取離列印時間最近的那一年,所以 12/31 的發票隔年 1 月才匯出也對。"""
    month, day = print_log.month_day(record)
    printed = datetime.date.fromisoformat(record["time"][:10])
    dates = []
    for year in (printed.year - 1, printed.year, printed.year + 1):
        try:
            dates.append(datetime.date(year, month, day))
        except ValueError:          # 2/29
            pass
    return min(dates, key=lambda d: abs((d - printed).days)) if dates else printed


def name_stem(record):
    """照現有 Word 發票的檔名習慣:簡稱 + 發票日期,兩列以上加 (N行)。
    例如 德澤20261005、全泰20261021(3行)。不含副檔名。"""
    name = clean_file_name(record.get("abbr") or record.get("buyer") or "") or "發票"
    rows = len(record.get("rows") or [])
    return f"{name}{invoice_date(record):%Y%m%d}" + (f"({rows}行)" if rows >= 2 else "")


def unique_stem(stem, ext, taken):
    """taken(檔名) 為真表示已經有這個檔名。同名時照現有習慣在日期後面加 -2、-3,例如 福成20260804-2.doc。"""
    if not taken(stem + ext):
        return stem
    match = DATE_IN_NAME.match(stem)
    head, tail = (match[1], match[2]) if match else (stem, "")
    n = 2
    while taken(f"{head}-{n}{tail}{ext}"):
        n += 1
    return f"{head}-{n}{tail}"


def unique_names(folder, files):
    """files 是 [(檔名, 副檔名)]。回傳不和資料夾裡的檔案、也不彼此重複的檔名,順序不變。"""
    chosen, result = set(), []
    for stem, ext in files:
        def taken(name):
            return name.lower() in chosen or bool(folder and os.path.exists(os.path.join(folder, name)))
        stem = unique_stem(stem, ext, taken)
        chosen.add((stem + ext).lower())
        result.append((stem, ext))
    return result
