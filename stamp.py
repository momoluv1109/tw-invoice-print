"""印章圖檔:讀進來、存一份到 data/,並轉成印表機要的點陣資料。

只用 Tk 內建的 PhotoImage 讀圖(PNG、GIF),不需要另外安裝套件。
"""
import os
import shutil

EXTENSIONS = (".png", ".gif")
FILE_TYPES = [("印章圖檔", "*.png *.gif"), ("所有檔案", "*.*")]
BASENAME = "stamp"          # 存在 data/ 裡的檔名(副檔名照原檔)


def bgr_rows(rows):
    """rows:由上往下、每列是 "#rrggbb" 字串的清單。
    回傳 Windows DIB 要的 24 位元資料:由下往上排、BGR 順序、每列補到 4 的倍數。"""
    out = bytearray()
    for row in reversed(rows):
        line = bytearray()
        for color in row:
            value = color.lstrip("#")
            if len(value) == 12:            # Tk 有時給 16 位元一色的 #rrrrggggbbbb
                value = value[0:2] + value[4:6] + value[8:10]
            r, g, b = int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)
            line += bytes((b, g, r))
        line += b"\0" * (-len(line) % 4)
        out += line
    return bytes(out)


def save_copy(source, data_dir):
    """把使用者選的圖複製到 data/stamp.png(或 .gif),回傳新的路徑。原本的舊印章會被換掉。"""
    ext = os.path.splitext(source)[1].lower()
    if ext not in EXTENSIONS:
        raise ValueError("印章圖檔請用 PNG 或 GIF")
    os.makedirs(data_dir, exist_ok=True)
    target = os.path.join(data_dir, BASENAME + ext)
    if os.path.abspath(source) != os.path.abspath(target):
        shutil.copyfile(source, target)
    for other in EXTENSIONS:
        old = os.path.join(data_dir, BASENAME + other)
        if other != ext and os.path.exists(old):
            os.remove(old)
    return target


def find(data_dir):
    """data/ 裡已經存好的印章圖檔;沒有就回傳空字串。"""
    for ext in EXTENSIONS:
        path = os.path.join(data_dir, BASENAME + ext)
        if os.path.exists(path):
            return path
    return ""


def load_photo(master, path):
    """用 Tk 讀圖。讀不到時丟出 tkinter.TclError。"""
    import tkinter as tk
    return tk.PhotoImage(master=master, file=path)


def printable(photo):
    """把 Tk 的圖轉成 invoice_core.stamp_item 要的格式。透明的地方當成白色,印表機不會上墨。"""
    data = photo.tk.call(photo.name, "data", "-background", "white")
    rows = [photo.tk.splitlist(row) for row in photo.tk.splitlist(data)]
    return {"width": photo.width(), "height": photo.height(), "bgr": bgr_rows(rows)}
