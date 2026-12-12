"""直接透過 Windows GDI 列印,只用 Python 內建模組,不需另外安裝套件。"""
import ctypes
import struct
import sys
from ctypes import wintypes as w

WINDOWS = sys.platform == "win32"
winspool = gdi32 = None     # 第一次用到印表機時才載入,見 _load()

PRINTER_ENUM_LOCAL, PRINTER_ENUM_CONNECTIONS = 2, 4
DM_OUT_BUFFER, DM_IN_BUFFER = 2, 8
DM_ORIENTATION, DM_PAPERSIZE, DM_PAPERLENGTH, DM_PAPERWIDTH = 1, 2, 4, 8
DMPAPER_USER, DMORIENT_PORTRAIT, DMORIENT_LANDSCAPE = 256, 1, 2
# DEVMODEW 內的位移:dmFields,接著 dmOrientation、dmPaperSize、dmPaperLength、dmPaperWidth 各 2 bytes
DM_FIELDS_OFFSET, DM_ORIENTATION_OFFSET = 72, 76
DC_PAPERS, DC_PAPERSIZE, DC_PAPERNAMES = 2, 3, 16
PAPER_NAME_CHARS = 64
# 印表機實際用的紙和要求的差超過這麼多(公厘)就不印。EPSON 自訂 210×120 會回報 210×119.9。
PAPER_TOLERANCE_MM = 2.0
LOGPIXELSX, LOGPIXELSY = 88, 90
PHYSICALWIDTH, PHYSICALHEIGHT, PHYSICALOFFSETX, PHYSICALOFFSETY = 110, 111, 112, 113
TRANSPARENT = 1
TA_LEFT, TA_RIGHT, TA_CENTER, TA_BASELINE = 0, 2, 6, 24
BLACKNESS = 0x00000042
FW_NORMAL, DEFAULT_CHARSET, OUT_TT_ONLY_PRECIS = 400, 1, 7
BI_RGB, DIB_RGB_COLORS, SRCCOPY, HALFTONE = 0, 0, 0x00CC0020, 4


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", w.DWORD), ("biWidth", ctypes.c_long), ("biHeight", ctypes.c_long),
                ("biPlanes", w.WORD), ("biBitCount", w.WORD), ("biCompression", w.DWORD),
                ("biSizeImage", w.DWORD), ("biXPelsPerMeter", ctypes.c_long), ("biYPelsPerMeter", ctypes.c_long),
                ("biClrUsed", w.DWORD), ("biClrImportant", w.DWORD)]


class DOCINFOW(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_int), ("lpszDocName", w.LPCWSTR), ("lpszOutput", w.LPCWSTR),
                ("lpszDatatype", w.LPCWSTR), ("fwType", w.DWORD)]


class PRINTER_INFO_4W(ctypes.Structure):
    _fields_ = [("pPrinterName", w.LPWSTR), ("pServerName", w.LPWSTR), ("Attributes", w.DWORD)]


class PrintError(Exception):
    pass


class PaperMismatch(PrintError):
    """驅動程式沒有用要求的紙張(例如不出聲地換成 A4)。在送出任何東西之前就丟出,所以什麼都不會印。"""

    def __init__(self, printer, requested, actual):
        self.printer, self.requested, self.actual = printer, requested, actual
        super().__init__(
            f"印表機「{printer}」實際會用 {actual[0]:.1f}×{actual[1]:.1f} 公厘的紙,"
            f"不是要求的 {requested[0]:.1f}×{requested[1]:.1f} 公厘。\n"
            "照這樣印位置會整個跑掉,所以這次沒有列印。\n\n"
            "驅動程式可能不接受自訂紙張大小(更新驅動程式後常見)。"
            "請按「紙張…」查看這台印表機支援的內建紙張。")


def _load():
    """載入 Windows 的列印 DLL。模組本身在哪個系統都 import 得進來(測試和查閱版面用),
    真的要列印時才會在這裡說只支援 Windows。"""
    global winspool, gdi32
    if gdi32 is not None:
        return
    if not WINDOWS:
        raise PrintError("列印需要 Windows 的印表機驅動程式,這個系統上不能列印。")
    winspool = ctypes.WinDLL("winspool.drv", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    winspool.EnumPrintersW.argtypes = [w.DWORD, w.LPWSTR, w.DWORD, ctypes.c_void_p, w.DWORD,
                                       ctypes.POINTER(w.DWORD), ctypes.POINTER(w.DWORD)]
    winspool.GetDefaultPrinterW.argtypes = [w.LPWSTR, ctypes.POINTER(w.DWORD)]
    winspool.OpenPrinterW.argtypes = [w.LPWSTR, ctypes.POINTER(w.HANDLE), ctypes.c_void_p]
    winspool.ClosePrinter.argtypes = [w.HANDLE]
    winspool.DocumentPropertiesW.argtypes = [w.HWND, w.HANDLE, w.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, w.DWORD]
    winspool.DocumentPropertiesW.restype = ctypes.c_long
    winspool.DeviceCapabilitiesW.argtypes = [w.LPCWSTR, w.LPCWSTR, w.WORD, ctypes.c_void_p, ctypes.c_void_p]
    winspool.DeviceCapabilitiesW.restype = ctypes.c_int
    gdi32.CreateDCW.argtypes = [w.LPCWSTR, w.LPCWSTR, w.LPCWSTR, ctypes.c_void_p]
    gdi32.CreateDCW.restype = w.HDC
    gdi32.DeleteDC.argtypes = [w.HDC]
    gdi32.StartDocW.argtypes = [w.HDC, ctypes.POINTER(DOCINFOW)]
    gdi32.StartPage.argtypes = [w.HDC]
    gdi32.EndPage.argtypes = [w.HDC]
    gdi32.EndDoc.argtypes = [w.HDC]
    gdi32.AbortDoc.argtypes = [w.HDC]
    gdi32.GetDeviceCaps.argtypes = [w.HDC, ctypes.c_int]
    gdi32.SetBkMode.argtypes = [w.HDC, ctypes.c_int]
    gdi32.SetTextAlign.argtypes = [w.HDC, w.UINT]
    gdi32.TextOutW.argtypes = [w.HDC, ctypes.c_int, ctypes.c_int, w.LPCWSTR, ctypes.c_int]
    gdi32.CreateFontW.argtypes = [ctypes.c_int] * 5 + [w.DWORD] * 8 + [w.LPCWSTR]
    gdi32.CreateFontW.restype = w.HFONT
    gdi32.SelectObject.argtypes = [w.HDC, w.HGDIOBJ]
    gdi32.SelectObject.restype = w.HGDIOBJ
    gdi32.DeleteObject.argtypes = [w.HGDIOBJ]
    gdi32.PatBlt.argtypes = [w.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.DWORD]
    gdi32.SetStretchBltMode.argtypes = [w.HDC, ctypes.c_int]
    gdi32.StretchDIBits.argtypes = [w.HDC] + [ctypes.c_int] * 8 + [ctypes.c_void_p, ctypes.c_void_p, w.UINT, w.DWORD]


def list_printers():
    """安裝的印表機。不是 Windows 時回傳空清單:畫面上的印表機欄位會是空的,
    真的按下列印才會說這個系統不能列印。"""
    if not WINDOWS:
        return []
    _load()
    needed, count = w.DWORD(), w.DWORD()
    flags = PRINTER_ENUM_LOCAL | PRINTER_ENUM_CONNECTIONS
    winspool.EnumPrintersW(flags, None, 4, None, 0, ctypes.byref(needed), ctypes.byref(count))
    if not needed.value:
        return []
    buf = ctypes.create_string_buffer(needed.value)
    if not winspool.EnumPrintersW(flags, None, 4, buf, needed, ctypes.byref(needed), ctypes.byref(count)):
        return []
    info = ctypes.cast(buf, ctypes.POINTER(PRINTER_INFO_4W))
    return [info[i].pPrinterName for i in range(count.value)]


def default_printer():
    if not WINDOWS:
        return ""
    _load()
    size = w.DWORD(0)
    winspool.GetDefaultPrinterW(None, ctypes.byref(size))
    if not size.value:
        return ""
    buf = ctypes.create_unicode_buffer(size.value)
    return buf.value if winspool.GetDefaultPrinterW(buf, ctypes.byref(size)) else ""


def paper_sizes(printer):
    """印表機驅動程式內建的紙張:[(代號, 名稱, (寬, 長) 公厘)],尺寸是直放時的。讀不到時丟出 PrintError。"""
    _load()
    count = winspool.DeviceCapabilitiesW(printer, None, DC_PAPERS, None, None)
    if count <= 0:
        raise PrintError(f"讀不到印表機「{printer}」支援的紙張")
    numbers = (w.WORD * count)()
    sizes = (w.POINT * count)()     # 十分之一公厘
    names = ctypes.create_unicode_buffer(PAPER_NAME_CHARS * count)
    if (winspool.DeviceCapabilitiesW(printer, None, DC_PAPERS, numbers, None) != count
            or winspool.DeviceCapabilitiesW(printer, None, DC_PAPERSIZE, sizes, None) != count):
        raise PrintError(f"讀不到印表機「{printer}」支援的紙張")
    got_names = winspool.DeviceCapabilitiesW(printer, None, DC_PAPERNAMES, names, None) == count
    result = []
    for i in range(count):
        name = ""
        if got_names:
            raw = ctypes.wstring_at(ctypes.addressof(names) + i * PAPER_NAME_CHARS * ctypes.sizeof(ctypes.c_wchar), PAPER_NAME_CHARS)
            name = raw.split("\0", 1)[0]
        result.append((numbers[i], name, (sizes[i].x / 10, sizes[i].y / 10)))
    return result


def _requested_mm(printer, width_mm, height_mm, landscape, paper):
    """這次要求的紙,依 DC 的方向 (寬, 高)。用內建紙張時,大小以驅動程式自己說的為準。"""
    if paper is None:
        return width_mm, height_mm
    match = next((size for number, _, size in paper_sizes(printer) if number == paper), None)
    if match is None:
        raise PrintError(f"印表機「{printer}」沒有紙張代號 {paper}。請按「紙張…」查看它支援哪些紙張。")
    return (match[1], match[0]) if landscape else match


def _dc_paper_mm(hdc):
    dpi_x, dpi_y = gdi32.GetDeviceCaps(hdc, LOGPIXELSX), gdi32.GetDeviceCaps(hdc, LOGPIXELSY)
    return (gdi32.GetDeviceCaps(hdc, PHYSICALWIDTH) * 25.4 / dpi_x,
            gdi32.GetDeviceCaps(hdc, PHYSICALHEIGHT) * 25.4 / dpi_y)


def _differs(requested, actual):
    return any(abs(r - a) > PAPER_TOLERANCE_MM for r, a in zip(requested, actual))


def check_paper(printer, width_mm, height_mm, landscape=False, paper=None):
    """不列印,只看這樣要求時印表機實際會用多大的紙。回傳 (要求的, 實際的),都是 (寬, 高) 公厘。"""
    _load()
    requested = _requested_mm(printer, width_mm, height_mm, landscape, paper)
    devmode = _paper_devmode(printer, width_mm, height_mm, landscape, paper)
    hdc = gdi32.CreateDCW("WINSPOOL", printer, None, devmode)
    if not hdc:
        raise PrintError(f"無法連接印表機:{printer}")
    try:
        return requested, _dc_paper_mm(hdc)
    finally:
        gdi32.DeleteDC(hdc)


def _paper_devmode(printer, width_mm, height_mm, landscape=False, paper=None):
    """要求印表機使用紙張大小;驅動程式不接受時回傳 None,改用它的預設值。landscape 時紙直著進、內容橫著印。
    paper 是驅動程式內建的紙張代號(例如信封 DL 是 27)。有給就用內建的,
    因為有些驅動程式(如 HP LaserJet M109)會不出聲地把自訂大小換成 A4。
    驅動程式接不接受都會把值原樣回傳,所以結果要等建立 DC 後再檢查(見 print_page)。"""
    handle = w.HANDLE()
    if not winspool.OpenPrinterW(printer, ctypes.byref(handle), None):
        raise PrintError(f"無法開啟印表機:{printer}")
    try:
        size = winspool.DocumentPropertiesW(None, handle, printer, None, None, 0)
        if size <= 0:
            return None
        devmode = ctypes.create_string_buffer(size)
        if winspool.DocumentPropertiesW(None, handle, printer, devmode, None, DM_OUT_BUFFER) < 0:
            return None
        fields = struct.unpack_from("<I", devmode, DM_FIELDS_OFFSET)[0]
        orientation = DMORIENT_LANDSCAPE if landscape else DMORIENT_PORTRAIT
        if paper is not None:
            # 長、寬的旗標一設就會蓋過紙張代號,所以要清掉;舊的數值也歸零,免得驅動程式不看旗標直接讀。
            fields = (fields | DM_ORIENTATION | DM_PAPERSIZE) & ~(DM_PAPERLENGTH | DM_PAPERWIDTH)
            struct.pack_into("<I", devmode, DM_FIELDS_OFFSET, fields)
            struct.pack_into("<hhhh", devmode, DM_ORIENTATION_OFFSET, orientation, paper, 0, 0)
        else:
            fields |= DM_ORIENTATION | DM_PAPERSIZE | DM_PAPERLENGTH | DM_PAPERWIDTH
            struct.pack_into("<I", devmode, DM_FIELDS_OFFSET, fields)
            length, width = (width_mm, height_mm) if landscape else (height_mm, width_mm)
            struct.pack_into("<hhhh", devmode, DM_ORIENTATION_OFFSET, orientation, DMPAPER_USER,
                             round(length * 10), round(width * 10))
        if winspool.DocumentPropertiesW(None, handle, printer, devmode, devmode, DM_IN_BUFFER | DM_OUT_BUFFER) < 0:
            return None
        return devmode
    finally:
        winspool.ClosePrinter(handle)


def print_page(printer, items, width_mm, height_mm, doc_name="發票", output=None, landscape=False, paper=None):
    """印一頁。回傳印表機實際使用的紙張大小 (寬, 高) 公厘。
    印表機實際的紙和要求的不同時丟出 PaperMismatch,而且是在開始列印之前,所以不會印出位置錯的東西。"""
    return print_pages(printer, [items], width_mm, height_mm, doc_name, output, landscape, paper)


def print_pages(printer, pages, width_mm, height_mm, doc_name="發票", output=None, landscape=False, paper=None):
    """同一個列印工作印好幾頁,pages 是每一頁要畫的東西。其他和 print_page 一樣。"""
    _load()
    requested = _requested_mm(printer, width_mm, height_mm, landscape, paper)
    devmode = _paper_devmode(printer, width_mm, height_mm, landscape, paper)
    hdc = gdi32.CreateDCW("WINSPOOL", printer, None, devmode)
    if not hdc:
        raise PrintError(f"無法連接印表機:{printer}")
    started = False
    try:
        dpi_x, dpi_y = gdi32.GetDeviceCaps(hdc, LOGPIXELSX), gdi32.GetDeviceCaps(hdc, LOGPIXELSY)
        off_x, off_y = gdi32.GetDeviceCaps(hdc, PHYSICALOFFSETX), gdi32.GetDeviceCaps(hdc, PHYSICALOFFSETY)
        paper = _dc_paper_mm(hdc)
        if _differs(requested, paper):
            raise PaperMismatch(printer, requested, paper)
        info = DOCINFOW(ctypes.sizeof(DOCINFOW), doc_name, output, None, 0)
        if gdi32.StartDocW(hdc, ctypes.byref(info)) <= 0:
            raise PrintError("印表機無法開始列印工作")
        started = True
        for items in pages:
            if gdi32.StartPage(hdc) <= 0:
                raise PrintError("印表機無法開始新頁")
            gdi32.SetBkMode(hdc, TRANSPARENT)
            for item in items:
                if item.get("kind") == "barcode":
                    _draw_barcode(hdc, item, dpi_x, dpi_y, off_x, off_y)
                elif item.get("kind") == "image":
                    _draw_image(hdc, item, dpi_x, dpi_y, off_x, off_y)
                else:
                    _draw_item(hdc, item, dpi_x, dpi_y, off_x, off_y)
            if gdi32.EndPage(hdc) <= 0:
                raise PrintError("印表機無法完成此頁")
        if gdi32.EndDoc(hdc) <= 0:
            raise PrintError("印表機無法完成列印工作")
        started = False
        return paper
    finally:
        if started:
            gdi32.AbortDoc(hdc)
        gdi32.DeleteDC(hdc)


def _draw_item(hdc, item, dpi_x, dpi_y, off_x, off_y):
    tenths = round(item.get("angle", 0) * 10)     # 逆時針轉幾度,信封上的字才用得到
    font = gdi32.CreateFontW(-round(item["size"] * dpi_y / 72), 0, tenths, tenths, FW_NORMAL, 0, 0, 0,
                             DEFAULT_CHARSET, OUT_TT_ONLY_PRECIS, 0, 0, 0, item["font"])
    if not font:
        raise PrintError(f"找不到字型:{item['font']}")
    old = gdi32.SelectObject(hdc, font)
    try:
        y = round(item["y"] * dpi_y / 72) - off_y
        text, pitch = item["text"], item.get("pitch") or 0
        if pitch:
            # 統一編號與大寫金額:每個字各佔一格
            gdi32.SetTextAlign(hdc, TA_LEFT | TA_BASELINE)
            for i, ch in enumerate(text):
                x = round((item["x"] + i * pitch) * dpi_x / 72) - off_x
                gdi32.TextOutW(hdc, x, y, ch, 1)
        else:
            align = {"right": TA_RIGHT, "center": TA_CENTER}.get(item["align"], TA_LEFT)
            gdi32.SetTextAlign(hdc, align | TA_BASELINE)
            x = round(item["x"] * dpi_x / 72) - off_x
            gdi32.TextOutW(hdc, x, y, text, len(text))
    finally:
        gdi32.SelectObject(hdc, old)
        gdi32.DeleteObject(font)


def bar_runs(modules):
    """'1' 是黑條、'0' 是空白;回傳每一條黑條的 (起點, 寬度),單位是模組。"""
    runs, start = [], None
    for i, bit in enumerate(modules + "0"):
        if bit == "1" and start is None:
            start = i
        elif bit != "1" and start is not None:
            runs.append((start, i - start))
            start = None
    return runs


def _draw_barcode(hdc, item, dpi_x, dpi_y, off_x, off_y):
    """條碼。x 是條碼的中線、y 是上緣、h 是高度,單位 pt。
    每個模組取整數個印表機點,黑條才會一樣寬,掃描器讀得準;所以實際寬度和 module_mm 會差一點。"""
    module = max(1, round(item["module_mm"] * dpi_x / 25.4))
    left = round(item["x"] * dpi_x / 72) - off_x - module * len(item["modules"]) // 2
    top = round(item["y"] * dpi_y / 72) - off_y
    height = round(item["h"] * dpi_y / 72)
    for start, width in bar_runs(item["modules"]):
        if not gdi32.PatBlt(hdc, left + start * module, top, width * module, height, BLACKNESS):
            raise PrintError("印表機無法畫條碼")


def _draw_image(hdc, item, dpi_x, dpi_y, off_x, off_y):
    """印章圖片。x、y 是左上角,w、h 是印出來的大小,單位 pt;bgr 是由下往上排的 24 位元資料。"""
    header = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), item["width"], item["height"], 1, 24, BI_RGB,
                              len(item["bgr"]), 0, 0, 0, 0)
    bits = ctypes.create_string_buffer(item["bgr"], len(item["bgr"]))
    gdi32.SetStretchBltMode(hdc, HALFTONE)
    left, top = round(item["x"] * dpi_x / 72) - off_x, round(item["y"] * dpi_y / 72) - off_y
    width, height = round(item["w"] * dpi_x / 72), round(item["h"] * dpi_y / 72)
    lines = gdi32.StretchDIBits(hdc, left, top, width, height, 0, 0, item["width"], item["height"],
                                bits, ctypes.byref(header), DIB_RGB_COLORS, SRCCOPY)
    if lines == 0:
        raise PrintError("印表機無法印出印章圖片")


if __name__ == "__main__":
    # 診斷用:python win_print.py "HP LaserJet M109-M112" 列出內建紙張;不給名稱就列出所有印表機。
    import sys
    if len(sys.argv) < 2:
        print("\n".join(list_printers()))
    else:
        for number, name, (width, length) in paper_sizes(sys.argv[1]):
            print(f"{number:>5}  {width:6.1f} × {length:6.1f} 公厘  {name}")
