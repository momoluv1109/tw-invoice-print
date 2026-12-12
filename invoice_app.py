"""發票列印程式:左邊填資料,右邊拖曳版面,一鍵列印。"""
import ctypes
import datetime
import json
import os
import re
import shutil
import threading
import tkinter as tk
import tkinter.font as tkfont
from tkinter import filedialog, messagebox, simpledialog, ttk

import catalog
import catalog_ui
import company_search
import envelope
import envelope_tab
import erp_link
import invoice_core as core
import organization as org
import mailing
import paper_dialog
import print_log
import reply_envelope
import reply_tab
import stamp
import win_print
import word_dialog
import word_export

APP_DIR = os.path.dirname(os.path.abspath(__file__))
UI_FONT = "Microsoft JhengHei UI"
NUDGE_MM, FINE_NUDGE_MM = 0.5, 0.1
PAGE_MARGIN_PX = 14
COLOR_BOX, COLOR_SELECTED, COLOR_GROUP = "#9db4d0", "#d1343e", "#e8953a"
COLOR_TEXT, COLOR_SAMPLE, COLOR_GRID = "#111111", "#a4adb8", "#eef1f4"
DEFAULT_PROFILE = "預設"
PRICE_HISTORY_INVOICES = 12     # 單價下拉只看最近幾張發票
WORD_DIR_SETTING = "word_dir"   # 匯出 Word 發票的資料夾,選一次就記住
SHIFT_MASK, CONTROL_MASK = 0x0001, 0x0004
DELETE_PREVIEW_ROWS = 5         # 刪除確認視窗最多列出幾筆
ERP_ACCESS_FILE = "erp_api.json"    # ERP 的網址和金鑰,只存在這台電腦
ERP_SETTING = "erpnext"             # settings.json:要不要連 ERPNext。沒設定時,有金鑰才算開著
MAILING_FILE = "mailing_envelopes.json"     # 從信封資料夾讀出來的資料,只存在這台電腦
MAILING_LINKS_FILE = "mailing_links.json"   # 人工指定的對應:信封上的名稱 -> 公司全名
MAILING_LINES = 4               # 畫面上的寄送資料固定幾行
SAMPLES_DIR = "samples"         # 第一次開啟時複製到 data/ 的範例資料
SAMPLES = (("companies.json", "my_companies.json"), ("products.json", "products.json"))
ENVELOPE_LAYOUT_FILE = "envelope_layout.json"   # 信封每一格的位置,只存在這台電腦
REPLY_LAYOUT_FILE = "reply_layout.json"         # 回郵信封每一格的位置
STAMP_SETTING = "stamp"                 # settings.json:要不要印印章
QTY_PRICE_SETTING = "print_qty_price"   # settings.json:要不要印數量和單價
PLACES_SETTING = "price_places"         # settings.json:單價印到小數第幾位;沒設定時照輸入
STAMP_PREVIEW_MAX_PX = 3000             # 印章預覽放大時,中間的圖最大幾像素
NO_PLACES = -1                          # 單價位數還沒選過:照輸入的樣子印


def read_json(path, fallback):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return fallback


def write_json(path, data, indent=1):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=indent)
    os.replace(tmp, path)


class InvoiceViewer(tk.Toplevel):
    """點選紀錄時顯示發票內容,換一列就更新同一個視窗。"""
    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.title("發票內容")
        self.transient(parent)
        self.record = None
        self.items = []
        self.page_mm = (core.PAGE_W_MM, core.PAGE_H_MM)
        self.info = tk.StringVar()
        ttk.Label(self, textvariable=self.info, padding=(8, 8, 8, 4), wraplength=960, justify="left").pack(side="top", fill="x")
        buttons = ttk.Frame(self, padding=8)
        buttons.pack(side="bottom", fill="x")
        self.export_button = ttk.Button(buttons, text="匯出 Word", command=self.export)
        self.export_button.pack(side="left")
        self.open_button = ttk.Button(buttons, text="開啟原本的 Word 檔", command=self.open_file)
        self.open_button.pack(side="left", padx=(6, 0))
        ttk.Button(buttons, text="關閉", command=self.destroy).pack(side="right")
        self.canvas = tk.Canvas(self, background="#c9ced6", highlightthickness=0)
        self.canvas.pack(side="top", fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda _e: self.redraw())

    def show(self, record):
        self.record = record
        full = self.app._ready_for_copy(record)
        self.items = full["items"]
        self.page_mm = full["page_mm"]
        parts = [record.get("time", ""), print_log.source_text(record), print_log.kind_text(record),
                 print_log.status_text(record), record.get("buyer", ""), record.get("file", "")]
        note = "\n位置依目前版面顯示;原本的樣子請按「開啟原本的 Word 檔」。" if record.get("path") else ""
        self.info.set("   ".join(p for p in parts if p) + note)
        self.export_button.configure(state="normal" if print_log.can_export(record) else "disabled")
        self.open_button.configure(state="normal" if record.get("path") else "disabled")
        self.redraw()

    def redraw(self):
        canvas = self.canvas
        canvas.delete("all")
        page_w, page_h = self.page_mm[0] * core.MM, self.page_mm[1] * core.MM
        s = max(0.3, min((canvas.winfo_width() - 2 * PAGE_MARGIN_PX) / page_w,
                         (canvas.winfo_height() - 2 * PAGE_MARGIN_PX) / page_h))
        ox, oy = PAGE_MARGIN_PX, PAGE_MARGIN_PX
        canvas.create_rectangle(ox, oy, ox + page_w * s, oy + page_h * s, fill="white", outline="#6b7682")
        for item in self.items:
            if item.get("kind") == "barcode":
                module = item["module_mm"] * core.MM * s
                left = ox + item["x"] * s - module * len(item["modules"]) / 2
                for start, width in win_print.bar_runs(item["modules"]):
                    canvas.create_rectangle(left + start * module, oy + item["y"] * s, left + (start + width) * module,
                                            oy + (item["y"] + item["h"]) * s, fill=COLOR_TEXT, width=0)
                continue
            font = self.app._font(item["font"], max(6, round(item["size"] * s)))
            x, y = ox + item["x"] * s, oy + item["y"] * s - font.metrics("ascent")
            if item.get("pitch"):
                for i, ch in enumerate(item["text"]):
                    canvas.create_text(x + i * item["pitch"] * s, y, text=ch, anchor="nw", font=font, fill=COLOR_TEXT)
            else:
                anchor = "ne" if item.get("align") == "right" else "nw"
                if item.get("angle"):
                    canvas.create_text(x, oy + item["y"] * s, text=item["text"], anchor="sw", angle=item["angle"], font=font, fill=COLOR_TEXT)
                else:
                    canvas.create_text(x, y, text=item["text"], anchor=anchor, font=font, fill=COLOR_TEXT)

    def export(self):
        return self.app._export_records([self.record], self)

    def open_file(self):
        self.app._open_record_file(self.record, self)


class MailingWindow(tk.Toplevel):
    """信封資料:左邊選的公司的收件資料、對不起來的信封、沒讀進來的檔案。"""
    COMPANY_COLUMNS = (("date", "最近日期", 85), ("count", "封數", 45), ("sender", "開立公司", 70), ("zip", "郵遞區號", 65),
                       ("address", "地址", 260), ("name", "信封上的名稱", 190), ("to", "收件人", 130), ("tel", "電話", 130),
                       ("contents", "最近內容物", 260), ("file", "最近的檔案", 220))
    UNMATCHED_COLUMNS = (("date", "最近日期", 85), ("count", "封數", 45), ("name", "信封上的名稱", 230), ("short", "檔名", 110),
                         ("address", "地址", 260), ("tel", "電話", 130), ("reason", "原因", 330))
    SKIPPED_COLUMNS = (("file", "檔案", 520), ("reason", "原因", 300))

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("信封資料")
        self.transient(app)
        self.geometry("1200x540")
        self.groups = []
        self.unmatched = []
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=8, pady=(8, 0))
        self.company_tab = ttk.Frame(self.notebook, padding=6)
        self.unmatched_tab = ttk.Frame(self.notebook, padding=6)
        self.skipped_tab = ttk.Frame(self.notebook, padding=6)
        for tab in (self.company_tab, self.unmatched_tab, self.skipped_tab):
            self.notebook.add(tab, text="")

        self.heading = tk.StringVar()
        ttk.Label(self.company_tab, textvariable=self.heading).pack(side="top", anchor="w", pady=(0, 4))
        buttons = ttk.Frame(self.company_tab)
        buttons.pack(side="bottom", fill="x", pady=(6, 0))
        ttk.Button(buttons, text="複製地址", command=self.copy_address).pack(side="right")
        ttk.Button(buttons, text="帶到信封", command=self.to_envelope).pack(side="right", padx=(0, 6))
        self.company_tree = self._table(self.company_tab, self.COMPANY_COLUMNS)

        ttk.Label(self.unmatched_tab, text="這些信封對不到清單裡的公司,沒有猜。在主畫面選好公司,回來選一列按右下角就會記住。").pack(
            side="top", anchor="w", pady=(0, 4))
        buttons = ttk.Frame(self.unmatched_tab)
        buttons.pack(side="bottom", fill="x", pady=(6, 0))
        self.link_button = ttk.Button(buttons, text="對應到主畫面選的公司", command=self.link_selected)
        self.link_button.pack(side="right")
        self.unmatched_tree = self._table(self.unmatched_tab, self.UNMATCHED_COLUMNS)
        self.skipped_tree = self._table(self.skipped_tab, self.SKIPPED_COLUMNS)

        bottom = ttk.Frame(self, padding=8)
        bottom.pack(fill="x")
        self.summary = tk.StringVar()
        ttk.Label(bottom, textvariable=self.summary).pack(side="left")
        ttk.Button(bottom, text="重新讀取全部信封", command=lambda: app._refresh_mailing(full=True)).pack(side="right")
        self.refresh()

    def _table(self, parent, columns):
        frame = ttk.Frame(parent)
        frame.pack(side="top", fill="both", expand=True)
        tree = ttk.Treeview(frame, columns=[c[0] for c in columns], show="headings", selectmode="browse")
        for key, title, width in columns:
            tree.heading(key, text=title)
            tree.column(key, width=width, stretch=False, anchor="w")
        down = ttk.Scrollbar(frame, command=tree.yview)
        across = ttk.Scrollbar(frame, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=down.set, xscrollcommand=across.set)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        tree.grid(row=0, column=0, sticky="nsew")
        down.grid(row=0, column=1, sticky="ns")
        across.grid(row=1, column=0, sticky="ew")
        return tree

    def refresh(self):
        book = self.app.mailing_book
        company = self.app.mailing_company
        self.groups = mailing.address_groups(book.envelopes(company))
        self.company_tree.delete(*self.company_tree.get_children())
        for i, group in enumerate(self.groups):
            row = group[0]
            contents = ("(掛號)" if row.get("registered") else "") + mailing.contents_text(row)
            address = row["address"] + ("" if row["complete"] else "(門牌不完整,請看原檔)")
            self.company_tree.insert("", "end", iid=str(i), values=(
                row["date"], len(group), row["sender"], row["zip"], address, row["name"], row["to"], row["tel"], contents, row["rel"]))
        if company:
            self.heading.set(f"{company['name']}:{sum(len(g) for g in self.groups)} 封信封,{len(self.groups)} 組收件資料,最近用過的在上面"
                             if self.groups else f"{company['name']}:信封資料夾裡沒有這家")
        else:
            self.heading.set("請先在主畫面選公司")

        self.unmatched = sorted(book.unmatched.items(), key=lambda item: item[1][0]["date"], reverse=True)
        self.unmatched_tree.delete(*self.unmatched_tree.get_children())
        for i, (key, rows) in enumerate(self.unmatched):
            row = rows[0]
            self.unmatched_tree.insert("", "end", iid=str(i), values=(
                row["date"], len(rows), row["name"], row["short"], row["address"] if row["complete"] else "(門牌不完整)",
                row["tel"], book.reasons[key]))
        self.skipped_tree.delete(*self.skipped_tree.get_children())
        for row in book.skipped:
            self.skipped_tree.insert("", "end", values=(row["rel"], row["skip"]))

        self.notebook.tab(self.company_tab, text="這家公司")
        self.notebook.tab(self.unmatched_tab, text=f"未對應({len(self.unmatched)})")
        self.notebook.tab(self.skipped_tab, text=f"沒讀進來({len(book.skipped)})")
        matched = len(book.rows) - sum(len(rows) for _, rows in self.unmatched)
        self.summary.set(f"{len(book.rows)} 封信封,{matched} 封對應到 {len(book.by_company)} 家公司。"
                         + ("正在讀取信封資料夾……" if self.app.mailing_scanning else ""))

    def copy_address(self):
        selection = self.company_tree.selection()
        if not selection:
            messagebox.showinfo("信封資料", "請先選一組收件資料", parent=self)
            return
        self.clipboard_clear()
        self.clipboard_append(mailing.address_text(self.groups[int(selection[0])][0]))
        self.app.status.set("已複製收件資料")

    def to_envelope(self):
        selection = self.company_tree.selection()
        if not selection:
            messagebox.showinfo("信封資料", "請先選一組收件資料", parent=self)
            return
        self.app._envelope_from_row(self.groups[int(selection[0])][0])

    def link_selected(self):
        selection = self.unmatched_tree.selection()
        company = self.app.selected_company
        if not selection or not company:
            messagebox.showinfo("信封資料", "請選一列,並在主畫面選好要對應的公司", parent=self)
            return
        key, rows = self.unmatched[int(selection[0])]
        name = rows[0]["name"]
        question = f"信封上的「{name}」({len(rows)} 封)是「{company['name']}」?\n\n要取消時,從 data/{MAILING_LINKS_FILE} 刪掉這一行。"
        if messagebox.askyesno("信封資料", question, parent=self):
            self.app._link_mailing(name, company["name"])


class InvoiceApp(tk.Tk):
    def __init__(self, base_dir=APP_DIR):
        super().__init__()
        self.base_dir = base_dir
        self.title("發票列印")
        self.option_add("*Font", (UI_FONT, 10))
        style = ttk.Style(self)
        style.configure(".", font=(UI_FONT, 10))
        style.configure("Treeview", rowheight=24)
        style.configure("Treeview.Heading", font=(UI_FONT, 10, "bold"))
        style.configure("Print.TButton", font=(UI_FONT, 13, "bold"), padding=8)
        style.configure("Total.TLabel", font=(UI_FONT, 13, "bold"))
        style.configure("Warn.TLabel", foreground="#b3261e")
        style.configure("Pad.TButton", font=(UI_FONT, 11), padding=1)

        self.settings = read_json(self._path("settings.json"), {})
        self.erp_enabled = self._erp_enabled()
        self.seeded = self._seed_samples()
        self.products = read_json(self._data("products.json"), [])
        # 單位清單。還沒有 units.json 的話,先用品項在用的單位開場,
        # 這樣下拉選單的內容和升級前一模一樣,改過一次才會寫出檔案。
        saved_units = read_json(self._data("units.json"), None)
        self.units = catalog.normalise_units(
            saved_units if saved_units is not None else catalog.unit_choices([], self.products))
        # ERP 單位對應表。沒有這個檔就用 erp_link 內建的那一筆。
        saved_unit_map = read_json(self._data("unit_map.json"), None)
        self.unit_map = catalog.normalise_unit_map(
            erp_link.UNITS if saved_unit_map is None else saved_unit_map)
        try:
            print_log.import_old_csv(self._path("列印紀錄.csv"), self._log_path())
        except (OSError, ValueError, UnicodeError):
            pass                    # 檔案暫時打不開時,下次啟動再試
        self._load_invoices()
        self.mailing_rows = read_json(self._data(MAILING_FILE), [])
        self.mailing_scanning = False
        self.mailing_company = None
        self.mailing_seller = ""
        self.mailing_window = None
        self._load_companies()
        self.log_window = None
        self.viewer = None
        self.log_press_row = None
        self.log_tree = None
        self.log_records = []
        self.erp_window = None
        self.product_window = None
        self.erp_records = []
        self.erp_shown = []
        self.erp_invoice = None     # 左邊正在印的 ERP 發票
        self.item_names = read_json(self._data("item_names.json"), {})
        self.profile = self.settings.get("profile") or DEFAULT_PROFILE
        self.layout = core.merge_layout(read_json(self._layout_path(self.profile), None))

        self.selected_field = None
        self.selected_company = None
        self.num_target = None
        self.fonts = {}
        self.boxes = {}             # 欄位 -> 畫布上的範圍
        self.scale = 1.0
        self.origin = (PAGE_MARGIN_PX, PAGE_MARGIN_PX)
        self.drag = None
        self._syncing_props = False
        self.values = {}
        self.stamp_photo = None
        self.stamp_previews = {}    # 縮放倍數 -> 預覽用的小圖
        self._load_stamp()

        self._build_ui()
        if self.seeded:
            self.status.set("第一次開啟,已載入範例公司和範例品項。可以直接修改,或按「刪除公司」「品項管理」刪掉。")
        if not org.configured():
            self.status.set("還沒填自己公司的資料,信封印不出寄件人。請編輯 organization.json(範本見 organization.sample.json)。")
        self._refresh_companies()
        self._recalc()
        self._fit_window()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        if self.erp_enabled:
            self._refresh_from_erp()
        self._refresh_mailing()

    def _on_close(self):
        """信封或回郵信封的位置改過還沒存時,關閉前先問。"""
        for tab, name in ((self.envelope_tab, "信封"), (self.reply_tab, "回郵信封")):
            if tab.has_unsaved():
                answer = messagebox.askyesnocancel(f"{name}位置", f"{name}的位置改過了,還沒儲存。要儲存嗎?", parent=self)
                if answer is None or (answer and not tab.save_layout()):
                    return
        self.destroy()

    # ------------------------------------------------------------ 路徑與資料
    def _path(self, *parts):
        return os.path.join(self.base_dir, *parts)

    def _data(self, name):
        return self._path("data", name)

    def _layout_path(self, name):
        return self._path("layouts", f"{name}.json")

    def _log_path(self):
        return self._path("logs", "print_log.jsonl")

    def _seed_samples(self):
        """第一次開啟時放一份範例資料進去,才不會開起來整個空的。範例公司是「自建」,可以直接改或刪。
        只要已經有任何一個公司或品項檔案,就什麼都不會動。"""
        if any(os.path.exists(self._data(name))
               for name in ("my_companies.json", "companies.json", "products.json")):
            return False
        copied = False
        for sample, target in SAMPLES:
            rows = read_json(os.path.join(APP_DIR, SAMPLES_DIR, sample), None)      # 範例跟著程式走
            if rows is None:
                continue
            try:
                write_json(self._data(target), rows)
                copied = True
            except OSError:
                return False        # 寫不進去就當作沒有範例,不要讓程式開不起來
        return copied

    def _load_companies(self):
        mine = read_json(self._data("my_companies.json"), [])
        self.erp_customers = read_json(self._data("erp_customers.json"), [])
        listed = catalog.apply_overrides(mine, read_json(self._data("companies.json"), []))
        self.companies = erp_link.merge(listed, self.erp_customers, self.past_invoices)
        self.company_index = company_search.build_index(self.companies)
        self.buyer_keys = {}
        self._build_mailing()

    def _build_mailing(self):
        printed = mailing.from_print_log(print_log.read_all(self._log_path()))
        self.mailing_book = mailing.Book(self.mailing_rows + printed, self.companies, self.invoices,
                                         read_json(self._data(MAILING_LINKS_FILE), {}))

    def _refresh_mailing(self, full=False):
        """在背景讀信封資料夾裡新的檔案,只讀不寫,不會卡住畫面;P 槽沒接上就繼續用上次讀到的。"""
        if self.mailing_scanning:
            return
        folder = self.settings.get("mailing_folder") or mailing.DEFAULT_FOLDER
        if not folder:
            return              # 沒有信封資料夾就不讀,這個功能是選用的
        self.mailing_scanning = True
        known, path = self.mailing_rows, self._data(MAILING_FILE)
        slow = full or not known
        result = []

        def save(rows):
            try:
                write_json(path, rows, indent=None)
            except OSError:
                pass                # 只是中途存檔,讀完還會再存一次

        thread = threading.Thread(target=lambda: result.append(mailing.scan(folder, known, full, save)), daemon=True)
        thread.start()
        if slow:
            self.status.set("正在讀取信封資料夾,可能要十幾分鐘,可以照常使用……")
            self._refresh_mailing_window()

        def check():
            if thread.is_alive():
                self.after(500, check)
                return
            self.mailing_scanning = False
            rows = result[0] if result else None
            if rows is None and slow:
                self.status.set(f"連不上信封資料夾:{folder}")
            if rows is not None and rows != known:
                save(rows)
                self.mailing_rows = rows
                self._build_mailing()
                self._show_mailing(self.mailing_company, self.mailing_seller)
            if rows is not None and slow:
                self.status.set(f"信封資料已更新,共 {len(self.mailing_book.rows)} 封")
            self._refresh_mailing_window()

        self.after(500, check)

    def _link_mailing(self, envelope_name, company_name):
        """記住人工指定的對應,之後這個名稱的信封都算這家公司。"""
        links = read_json(self._data(MAILING_LINKS_FILE), {})
        links[envelope_name] = company_name
        write_json(self._data(MAILING_LINKS_FILE), links)
        self._build_mailing()
        self._show_mailing(self.mailing_company, self.mailing_seller)

    def _show_mailing(self, company, seller=""):
        """左邊顯示這家公司該寄到哪裡。ERP 發票知道開立公司,就優先用同一家公司寄過的信封。"""
        self.mailing_company, self.mailing_seller = company, seller
        rows = self.mailing_book.envelopes(company)
        if rows:
            text = mailing.summary(rows, seller, company["name"])
        else:
            text = "信封資料夾裡沒有這家" if company and self.mailing_book.rows else ""
        self.mailing_info.set(text + "\n" * (MAILING_LINES - 1 - text.count("\n")))
        self._refresh_mailing_window()

    def _refresh_mailing_window(self):
        if self.mailing_window is not None and self.mailing_window.winfo_exists():
            self.mailing_window.refresh()

    def envelope_date(self):
        """內容物上的日期:這張發票的日期。ERP 發票用它的年份,其他用今年。"""
        erp = self.erp_invoice
        year = erp["time"][:4] if erp else datetime.date.today().year
        return envelope.date_text(year, self.month.get(), self.day.get())

    def _fill_envelope(self, company, seller="", buyer=""):
        """信封分頁帶入這家公司最新的收件資料。ERP 發票的開立公司就是寄件公司。"""
        date = self.envelope_date()
        chosen, reason = mailing.current(self.mailing_book.envelopes(company), seller)
        if chosen:
            data = envelope.from_row(chosen, date)
        elif company:
            data = envelope.from_company(company, date)
        else:
            data = {"name": buyer, "contents": [envelope.invoice_line(date)]}
        named = next((short for short in envelope.SENDER_NAMES if short in mailing.clean(seller)), "")
        if named:
            data["sender"] = named
        self.envelope_tab.fill(data, envelope.fill_note(company, chosen, reason))

    def _envelope_from_row(self, row):
        """從信封資料視窗選一組收件資料帶到信封分頁。"""
        self.envelope_tab.fill(envelope.from_row(row, self.envelope_date()))
        self.right_tabs.select(self.envelope_tab)
        self.lift()

    def _after_envelope_print(self):
        """印過的信封就是最新的信封。表單不動,可能還要再印。"""
        self._build_mailing()
        self._show_mailing(self.mailing_company, self.mailing_seller)

    def _save_envelope_layout(self, layout):
        write_json(self._path(ENVELOPE_LAYOUT_FILE), envelope.layout_to_save(layout))

    def _save_reply_layout(self, layout):
        write_json(self._path(REPLY_LAYOUT_FILE), reply_envelope.layout_to_save(layout))

    def _on_tab_changed(self, _event):
        if self.right_tabs.select() == str(self.reply_tab):
            self.reply_tab.on_show()

    def open_mailing_window(self):
        if self.mailing_window is not None and self.mailing_window.winfo_exists():
            self.mailing_window.lift()
            return
        self.mailing_window = MailingWindow(self)

    def _refresh_from_erp(self):
        """開啟時在背景向 ERP 取最新客戶資料,不會卡住畫面;沒開 Docker 就繼續用上次的副本。"""
        result = []
        thread = threading.Thread(target=lambda: result.append(erp_link.fetch_customers()), daemon=True)
        thread.start()

        def check():
            if thread.is_alive():
                self.after(500, check)
            elif result and result[0] is not None and result[0] != self.erp_customers:
                try:
                    write_json(self._data("erp_customers.json"), result[0])
                except OSError:
                    return
                self._load_companies()
                self._refresh_companies()
                self.status.set(f"已從 ERP 更新客戶資料,共 {len(result[0])} 家")

        self.after(500, check)

    def _load_invoices(self):
        self.past_invoices = read_json(self._data("past_invoices.json"), [])
        # 所有發票(舊 Word 存檔 + 本程式列印),由舊到新
        self.invoices = [r for r in self.past_invoices + print_log.read_all(self._log_path())
                         if print_log.is_sent_invoice(r)]

    # ------------------------------------------------------------ 畫面
    def _fit_window(self):
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        width, height = min(1560, sw - 40), min(960, sh - 90)
        self.geometry(f"{width}x{height}+{max(0, (sw - width) // 2)}+{max(0, (sh - height) // 3)}")
        self.minsize(1100, 760)

    def _build_ui(self):
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)
        left = ttk.Frame(self, padding=8)
        left.grid(row=0, column=0, sticky="ns")
        right = ttk.Frame(self, padding=(0, 8, 8, 8))
        right.grid(row=0, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)
        right.rowconfigure(0, weight=1)
        # 由下往上排:視窗變矮時只有公司清單會縮小,列印按鈕一定看得到
        self._build_actions(left)
        self._build_totals(left)
        self._build_options(left)
        self._build_rows(left)
        self._build_company(left)
        self.right_tabs = ttk.Notebook(right)
        self.right_tabs.grid(row=0, column=0, sticky="nsew")
        invoice_tab = ttk.Frame(self.right_tabs, padding=(4, 6, 4, 4))
        self._build_right(invoice_tab)
        self.right_tabs.add(invoice_tab, text="發票")
        self.envelope_tab = envelope_tab.EnvelopeTab(self.right_tabs, self, read_json(self._path(ENVELOPE_LAYOUT_FILE), None))
        self.right_tabs.add(self.envelope_tab, text="信封")
        self.reply_tab = reply_tab.ReplyTab(self.right_tabs, self, read_json(self._path(REPLY_LAYOUT_FILE), None))
        self.right_tabs.add(self.reply_tab, text="回郵信封")
        self.right_tabs.bind("<<NotebookTabChanged>>", self._on_tab_changed)
        self.status = tk.StringVar(value="請選擇公司")
        ttk.Label(self, textvariable=self.status, relief="sunken", padding=(8, 2)).grid(
            row=1, column=0, columnspan=2, sticky="ew")

    def _build_company(self, parent):
        box = ttk.LabelFrame(parent, text="公司", padding=6)
        box.pack(side="top", fill="both", expand=True)
        search_row = ttk.Frame(box)
        search_row.pack(side="top", fill="x")
        ttk.Label(search_row, text="搜尋(同音字、拼音都可以)").pack(side="left")
        self.search = tk.StringVar()
        self.search.trace_add("write", lambda *_: self._refresh_companies())
        entry = ttk.Entry(search_row, textvariable=self.search)
        entry.pack(side="left", fill="x", expand=True, padx=4)
        ttk.Button(search_row, text="清除", width=5, command=lambda: self.search.set("")).pack(side="left")
        self.company_count = tk.StringVar()
        ttk.Label(search_row, textvariable=self.company_count).pack(side="left", padx=(6, 0))

        self.company_info = tk.StringVar()
        self.company_warn = tk.StringVar()
        ttk.Label(box, textvariable=self.company_warn, style="Warn.TLabel", wraplength=520, justify="left").pack(side="bottom", anchor="w")
        ttk.Label(box, textvariable=self.company_info, wraplength=520, justify="left").pack(side="bottom", anchor="w", pady=(4, 0))
        grid = ttk.Frame(box)
        grid.pack(side="bottom", fill="x")
        tools = ttk.Frame(box)
        tools.pack(side="bottom", fill="x", pady=(2, 4))
        ttk.Button(tools, text="新增公司", command=self.open_add_company).pack(side="left")
        ttk.Button(tools, text="修改公司", command=self.open_edit_company).pack(side="left", padx=4)
        ttk.Button(tools, text="刪除公司", command=self.delete_company).pack(side="left")
        ttk.Button(tools, text="品項管理", command=self.open_product_window).pack(side="left", padx=(16, 0))

        table = ttk.Frame(box)
        table.pack(side="top", fill="both", expand=True, pady=4)
        columns = ("code", "abbr", "name", "taxid", "source")
        self.tree = ttk.Treeview(table, columns=columns, show="headings", height=4, selectmode="browse")
        for col, title, width in (("code", "代號", 62), ("abbr", "簡稱", 88), ("name", "公司全名", 220),
                                  ("taxid", "統編", 78), ("source", "來源", 46)):
            self.tree.heading(col, text=title)
            self.tree.column(col, width=width, stretch=col == "name", anchor="w")
        bar = ttk.Scrollbar(table, command=self.tree.yview)
        self.tree.configure(yscrollcommand=bar.set)
        self.tree.pack(side="left", fill="both", expand=True)
        bar.pack(side="left", fill="y")
        self.tree.bind("<<TreeviewSelect>>", self._on_company_select)

        grid.columnconfigure(1, weight=1)
        self.buyer = tk.StringVar()
        self.tax_id = tk.StringVar()
        ttk.Label(grid, text="買受人").grid(row=0, column=0, sticky="w")
        ttk.Entry(grid, textvariable=self.buyer).grid(row=0, column=1, sticky="ew", padx=4)
        self.erp_button = ttk.Button(grid, text=self._erp_button_text(), command=self.open_erp_window)
        self.erp_button.grid(row=0, column=2, columnspan=2, padx=(4, 0))
        ttk.Label(grid, text="統一編號").grid(row=1, column=0, sticky="w", pady=(3, 0))
        tax_row = ttk.Frame(grid)
        tax_row.grid(row=1, column=1, columnspan=3, sticky="ew", pady=(3, 0))
        ttk.Entry(tax_row, textvariable=self.tax_id, width=12).pack(side="left", padx=4)
        today = datetime.date.today()
        self.month = tk.StringVar(value=str(today.month))
        self.day = tk.StringVar(value=str(today.day))
        ttk.Label(tax_row, text="日期").pack(side="left", padx=(12, 2))
        ttk.Spinbox(tax_row, from_=1, to=12, width=3, textvariable=self.month, wrap=True).pack(side="left")
        ttk.Label(tax_row, text="月").pack(side="left", padx=2)
        ttk.Spinbox(tax_row, from_=1, to=31, width=3, textvariable=self.day, wrap=True).pack(side="left")
        ttk.Label(tax_row, text="日").pack(side="left", padx=2)
        for var in (self.buyer, self.tax_id, self.month, self.day):
            var.trace_add("write", lambda *_: self._recalc())

    def _build_rows(self, parent):
        box = ttk.LabelFrame(parent, text="品項", padding=6)
        box.pack(side="bottom", fill="x", pady=(6, 0))
        for col, title in enumerate(("", "品名", "數量", "單位", "單價", "金額")):
            ttk.Label(box, text=title).grid(row=0, column=col, sticky="w", padx=2)
        check = (self.register(lambda s: re.fullmatch(r"[\d,\.]*", s) is not None), "%P")
        names = [p["name"] for p in self.products]
        units = catalog.unit_choices(self.units, self.products)
        self.rows = []
        for i in range(core.ROWS):
            row = {key: tk.StringVar() for key in ("name", "qty", "unit", "price", "amount")}
            row["unit"].set(catalog.default_unit(self.units))
            ttk.Label(box, text=str(i + 1)).grid(row=i + 1, column=0, padx=(0, 2))
            name = ttk.Combobox(box, textvariable=row["name"], values=names, width=12)
            name.grid(row=i + 1, column=1, padx=2, pady=1)
            name.bind("<<ComboboxSelected>>", lambda _e, r=row: self._on_product(r))
            row["name_widget"] = name
            qty = ttk.Entry(box, textvariable=row["qty"], width=9, justify="right", validate="key", validatecommand=check)
            qty.grid(row=i + 1, column=2, padx=2)
            unit = ttk.Combobox(box, textvariable=row["unit"], values=units, width=5)
            unit.grid(row=i + 1, column=3, padx=2)
            row["unit_widget"] = unit
            price = ttk.Combobox(box, textvariable=row["price"], width=8, justify="right", validate="key",
                                 validatecommand=check, postcommand=lambda r=row: self._fill_prices(r))
            price.grid(row=i + 1, column=4, padx=2)
            row["price_widget"] = price
            ttk.Label(box, textvariable=row["amount"], width=11, anchor="e").grid(row=i + 1, column=5, padx=2)
            for widget, var in ((qty, row["qty"]), (price, row["price"])):
                widget.bind("<FocusIn>", lambda _e, t=(widget, var): self._set_num_target(t))
            for key in ("name", "qty", "unit", "price"):
                row[key].trace_add("write", lambda *_: self._recalc())
            self.rows.append(row)
        self._set_num_target((qty, self.rows[-1]["qty"]))
        self.last_hint = tk.StringVar()
        ttk.Label(box, textvariable=self.last_hint, wraplength=520, justify="left", foreground="#51606f").grid(
            row=core.ROWS + 1, column=0, columnspan=6, sticky="w", pady=(4, 0))
        first = box.grid_slaves(row=1, column=2)[0]
        self._set_num_target((first, self.rows[0]["qty"]))

    def _build_totals(self, parent):
        box = ttk.Frame(parent)
        box.pack(side="bottom", fill="x", pady=(6, 0))
        pad = ttk.LabelFrame(box, text="數字鍵", padding=4)
        pad.pack(side="left")
        keys = ["7", "8", "9", "4", "5", "6", "1", "2", "3", "0", ".", "⌫"]
        for i, key in enumerate(keys):
            ttk.Button(pad, text=key, width=3, style="Pad.TButton", takefocus=0,
                       command=lambda k=key: self._press_key(k)).grid(row=i // 3, column=i % 3, padx=1, pady=1)

        sums = ttk.LabelFrame(box, text="金額", padding=6)
        sums.pack(side="left", fill="both", expand=True, padx=(6, 0))
        self.sum_text = {key: tk.StringVar(value="0") for key in ("subtotal", "tax", "total")}
        for r, (key, title) in enumerate((("subtotal", "銷售額"), ("tax", "營業稅 5%"), ("total", "總計"))):
            ttk.Label(sums, text=title).grid(row=r, column=0, sticky="w")
            style = "Total.TLabel" if key == "total" else "TLabel"
            ttk.Label(sums, textvariable=self.sum_text[key], style=style, anchor="e").grid(row=r, column=1, sticky="e", padx=6)
        sums.columnconfigure(1, weight=1)
        ttk.Label(sums, text="大寫").grid(row=3, column=0, sticky="w")
        self.chinese_text = tk.StringVar(value="零" * core.CHINESE_CELLS)
        ttk.Label(sums, textvariable=self.chinese_text, style="Total.TLabel").grid(row=3, column=1, sticky="e", padx=6)
        ttk.Button(sums, text="清除品項", command=self._clear_rows).grid(row=4, column=0, sticky="w", pady=(4, 0))

    def _build_options(self, parent):
        """印章、要不要印數量單價、單價印到小數第幾位。都記在 settings.json。"""
        box = ttk.Frame(parent)
        box.pack(side="bottom", fill="x", pady=(6, 0))
        seal = ttk.LabelFrame(box, text="印章", padding=(6, 2))
        seal.pack(side="left", fill="y")
        self.stamp_on = tk.BooleanVar(value=bool(self.settings.get(STAMP_SETTING)) and self.stamp_photo is not None)
        for value, text in ((True, "要印章"), (False, "不要印章")):
            ttk.Radiobutton(seal, text=text, value=value, variable=self.stamp_on,
                            command=self._on_stamp_toggle).grid(row=int(not value), column=0, sticky="w")
        ttk.Button(seal, text="印章圖檔…", command=self.choose_stamp).grid(row=0, column=1, rowspan=2, padx=(6, 0))

        qty = ttk.LabelFrame(box, text="單價數量", padding=(6, 2))
        qty.pack(side="left", fill="y", padx=(6, 0))
        self.qty_price_on = tk.BooleanVar(value=self.settings.get(QTY_PRICE_SETTING, True) is not False)
        for value, text in ((True, "要印"), (False, "不要印")):
            ttk.Radiobutton(qty, text=text, value=value, variable=self.qty_price_on,
                            command=self._on_option_change).grid(row=int(not value), column=0, sticky="w")

        places = ttk.LabelFrame(box, text="單價位數", padding=(6, 2))
        places.pack(side="left", fill="both", expand=True, padx=(6, 0))
        saved = self.settings.get(PLACES_SETTING)
        valid = isinstance(saved, int) and not isinstance(saved, bool) and 0 <= saved <= core.MAX_PRICE_PLACES
        self.price_places_var = tk.IntVar(value=saved if valid else NO_PLACES)
        for n in range(core.MAX_PRICE_PLACES + 1):
            ttk.Radiobutton(places, text="無小數位" if n == 0 else f"小數位+{n}", value=n, style="Toolbutton",
                            variable=self.price_places_var, command=self._on_option_change).pack(
                side="left", padx=1, pady=4, ipady=3)

    def _price_places(self):
        """單價印到小數第幾位;None 表示照輸入的樣子。"""
        value = self.price_places_var.get()
        return None if value == NO_PLACES else value

    def _on_option_change(self):
        self._save_settings()
        self._recalc()

    def _on_stamp_toggle(self):
        if self.stamp_on.get() and self.stamp_photo is None and not self.choose_stamp():
            self.stamp_on.set(False)
        self._on_option_change()

    def _stamp_dir(self):
        return self._path("data")

    def _load_stamp(self):
        """讀 data/ 裡的印章圖檔。讀不到就當作沒有印章。"""
        self.stamp_photo, self.stamp_previews = None, {}
        path = stamp.find(self._stamp_dir())
        if path:
            try:
                self.stamp_photo = stamp.load_photo(self, path)
            except tk.TclError:
                self.stamp_photo = None

    def choose_stamp(self):
        """選一張印章圖(PNG 或 GIF),複製到 data/。成功回傳 True。"""
        path = filedialog.askopenfilename(parent=self, title="選擇印章圖檔", filetypes=stamp.FILE_TYPES)
        if not path:
            return False
        try:
            stamp.load_photo(self, path)
            stamp.save_copy(path, self._stamp_dir())
        except (tk.TclError, ValueError, OSError) as exc:
            messagebox.showerror("印章圖檔", f"這個檔案不能當印章用:\n{exc}\n\n請用 PNG 或 GIF 圖檔。", parent=self)
            return False
        self._load_stamp()
        self.stamp_on.set(True)
        self._on_option_change()
        self.status.set("已換上新的印章圖檔。請印一張對位測試頁,把右邊的「印章」拖到專用章的框裡。")
        return True

    def _stamp_items(self):
        """這次要印的印章;沒開或沒有圖時是空的。"""
        if not self.stamp_on.get() or self.stamp_photo is None:
            return []
        return [core.stamp_item(self.layout, stamp.printable(self.stamp_photo))]

    def _build_actions(self, parent):
        act = ttk.Frame(parent)
        act.pack(side="bottom", fill="x", pady=(6, 0))
        act.columnconfigure(1, weight=1)
        ttk.Label(act, text="印表機").grid(row=0, column=0, sticky="w")
        printers = win_print.list_printers()
        wanted = self.settings.get("printer")
        self.printer = tk.StringVar(value=wanted if wanted in printers else win_print.default_printer())
        combo = ttk.Combobox(act, textvariable=self.printer, values=printers, state="readonly")
        combo.grid(row=0, column=1, columnspan=3, sticky="ew", padx=4)
        combo.bind("<<ComboboxSelected>>", lambda _e: self._save_settings())
        ttk.Button(act, text="紙張…", command=self.show_paper).grid(row=0, column=4, sticky="ew", padx=(4, 0))
        self.print_button = ttk.Button(act, text="列印發票", style="Print.TButton", command=self.print_invoice)
        self.print_button.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        ttk.Button(act, text="對位測試頁", command=self.print_test_page).grid(row=1, column=2, sticky="nsew", padx=(4, 0), pady=(6, 0))
        ttk.Button(act, text="匯出 Word", command=self.export_current_invoice).grid(row=1, column=3, sticky="nsew", padx=(4, 0), pady=(6, 0))
        ttk.Button(act, text="發票紀錄", command=self.open_log_window).grid(row=1, column=4, sticky="nsew", padx=(4, 0), pady=(6, 0))
        self.erp_note = tk.StringVar()
        self.erp_label = ttk.Label(act, textvariable=self.erp_note, wraplength=520, justify="left")
        self.erp_label.grid(row=2, column=0, columnspan=5, sticky="w", pady=(4, 0))
        self.erp_label.grid_remove()

    def _build_right(self, parent):
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(3, weight=1)

        bar = ttk.Frame(parent)
        bar.grid(row=0, column=0, sticky="ew")
        ttk.Label(bar, text="版面").pack(side="left")
        self.profile_var = tk.StringVar(value=self.profile)
        self.profile_combo = ttk.Combobox(bar, textvariable=self.profile_var, state="readonly", width=16,
                                          values=self._profile_names())
        self.profile_combo.pack(side="left", padx=4)
        self.profile_combo.bind("<<ComboboxSelected>>", lambda _e: self._switch_profile(self.profile_var.get()))
        ttk.Button(bar, text="另存新版面", command=self._save_profile_as).pack(side="left", padx=2)
        ttk.Label(bar, text="表單").pack(side="left", padx=(12, 2))
        self.form_var = tk.StringVar(value=core.FORM_NAMES[self._form()])
        self.form_combo = ttk.Combobox(bar, textvariable=self.form_var, state="readonly", width=26,
                                       values=[core.FORM_NAMES[f] for f in core.FORMS])
        self.form_combo.pack(side="left", padx=2)
        self.form_combo.bind("<<ComboboxSelected>>", lambda _e: self._switch_form(self.form_var.get()))
        ttk.Button(bar, text="還原此格", command=self._reset_field).pack(side="left", padx=(12, 2))
        ttk.Button(bar, text="還原整個版面", command=self._reset_layout).pack(side="left", padx=2)
        ttk.Label(bar, text="紙張寬").pack(side="left", padx=(16, 2))
        self.page_w = tk.StringVar(value=f"{self.layout['page_w_mm']:g}")
        self.page_h = tk.StringVar(value=f"{self.layout['page_h_mm']:g}")
        for var, label in ((self.page_w, "高"), (self.page_h, "公厘")):
            spin = ttk.Spinbox(bar, from_=50, to=420, increment=1, width=5, textvariable=var, command=self._apply_page)
            spin.pack(side="left")
            spin.bind("<Return>", lambda _e: self._apply_page())
            spin.bind("<FocusOut>", lambda _e: self._apply_page())
            ttk.Label(bar, text=label).pack(side="left", padx=2)

        modes = ttk.Frame(parent)
        modes.grid(row=1, column=0, sticky="ew", pady=(6, 0))
        ttk.Label(modes, text="拖曳時移動:").pack(side="left")
        self.move_mode = tk.StringVar(value="one")
        for value, text in (("one", "單一格"), ("col", "整欄"), ("row", "整列"), ("all", "全部")):
            ttk.Radiobutton(modes, text=text, value=value, variable=self.move_mode,
                            command=self._redraw).pack(side="left", padx=4)
        ttk.Label(modes, text="方向鍵微調 0.5 公厘,按住 Shift 為 0.1 公厘", foreground="#51606f").pack(side="left", padx=(16, 0))

        props = ttk.Frame(parent)
        props.grid(row=2, column=0, sticky="ew", pady=(6, 4))
        self.prop_name = tk.StringVar(value="(點選一格)")
        ttk.Label(props, textvariable=self.prop_name, width=11, style="Total.TLabel").pack(side="left")
        self.prop_x, self.prop_y, self.prop_size, self.prop_pitch = (tk.StringVar() for _ in range(4))
        self.prop_widgets = []
        self.prop_labels = []
        for title, var, low, high, step in (("X 公厘", self.prop_x, 0, 420, 0.5), ("Y 公厘", self.prop_y, 0, 420, 0.5),
                                            ("字級", self.prop_size, 6, 30, 0.5), ("字距 公厘", self.prop_pitch, 1, 30, 0.1)):
            label = ttk.Label(props, text=title)
            label.pack(side="left", padx=(10, 2))
            self.prop_labels.append(label)
            spin = ttk.Spinbox(props, from_=low, to=high, increment=step, width=6, textvariable=var,
                               command=self._apply_props, state="disabled")
            spin.pack(side="left")
            spin.bind("<Return>", lambda _e: self._apply_props())
            spin.bind("<FocusOut>", lambda _e: self._apply_props())
            self.prop_widgets.append(spin)
        self.pitch_spin = self.prop_widgets[-1]
        ttk.Label(props, text="對齊").pack(side="left", padx=(10, 2))
        self.prop_align = tk.StringVar()
        self.align_combo = ttk.Combobox(props, textvariable=self.prop_align, values=("靠左", "靠右"), width=5, state="disabled")
        self.align_combo.pack(side="left")
        self.align_combo.bind("<<ComboboxSelected>>", lambda _e: self._apply_props())

        self.canvas = tk.Canvas(parent, background="#c9ced6", highlightthickness=0, takefocus=1)
        self.canvas.grid(row=3, column=0, sticky="nsew")
        self._build_mailing_box(parent)
        self._build_records(parent)
        self.canvas.bind("<Configure>", lambda _e: self._redraw())
        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_motion)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        for key, dx, dy in (("Left", -1, 0), ("Right", 1, 0), ("Up", 0, -1), ("Down", 0, 1)):
            self.canvas.bind(f"<{key}>", lambda _e, a=dx, b=dy: self._nudge(a, b, NUDGE_MM))
            self.canvas.bind(f"<Shift-{key}>", lambda _e, a=dx, b=dy: self._nudge(a, b, FINE_NUDGE_MM))

    def _build_mailing_box(self, parent):
        """預覽下方的寄送資料:選公司或從 ERP 載入後顯示。行數固定,換公司時預覽才不會跟著跳。"""
        box = ttk.LabelFrame(parent, text="寄送資料", padding=(6, 2))
        box.grid(row=4, column=0, sticky="ew", pady=(6, 0))
        ttk.Button(box, text="信封資料", command=self.open_mailing_window).pack(side="right", anchor="n", padx=(6, 0))
        self.mailing_info = tk.StringVar(value="\n" * (MAILING_LINES - 1))
        label = ttk.Label(box, textvariable=self.mailing_info, justify="left")
        label.pack(side="left", fill="x", expand=True, anchor="w")
        label.bind("<Configure>", lambda event: label.configure(wraplength=max(200, event.width)))

    def _build_records(self, parent):
        """預覽下方的發票紀錄:選公司後自動顯示。"""
        self.records_title = tk.StringVar()
        box = ttk.LabelFrame(parent, padding=4)
        box.configure(labelwidget=ttk.Label(box, textvariable=self.records_title))
        box.grid(row=5, column=0, sticky="ew", pady=(6, 0))
        columns = (("date", "日期", 150), ("rows", "品項", 330), ("subtotal", "銷售額", 70), ("tax", "營業稅", 60),
                   ("total", "總計", 70), ("source", "來源", 70), ("file", "Word 檔名", 220))
        ttk.Button(box, text="匯出\nWord", width=6, command=self.export_selected_invoices).pack(side="right", fill="y", padx=(4, 0))
        self.records_tree = ttk.Treeview(box, columns=[c[0] for c in columns], show="headings", height=7, selectmode="extended")
        for key, title, width in columns:
            self.records_tree.heading(key, text=title)
            self.records_tree.column(key, width=width, stretch=key in ("rows", "file"), anchor="w")
        bar = ttk.Scrollbar(box, command=self.records_tree.yview)
        self.records_tree.configure(yscrollcommand=bar.set)
        self.records_tree.pack(side="left", fill="both", expand=True)
        bar.pack(side="left", fill="y")
        self.records_tree.bind("<Double-1>", self._open_invoice_file)
        self.records_tree.bind("<Button-3>", lambda e: self._row_menu(e, self.records_tree, self.shown_invoices, self))
        self.shown_invoices = []
        self._refresh_records()

    def _refresh_records(self):
        company = self.selected_company
        self.shown_invoices = self._invoices_for(company) if company else []
        self.records_tree.delete(*self.records_tree.get_children())
        for i, r in enumerate(self.shown_invoices):
            self.records_tree.insert("", "end", iid=str(i), values=(
                r["time"], print_log.rows_text(r), r.get("subtotal", ""), r.get("tax", ""), r.get("total", ""),
                "Word 存檔" if r.get("source") == "word" else "本程式", r.get("file", "")))
        if not company:
            self.records_title.set("發票紀錄(選擇公司後顯示)")
        elif not self.shown_invoices:
            self.records_title.set(f"發票紀錄:{company['abbr']},還沒有紀錄")
        else:
            total = sum(int(core.parse_number(r.get("total")) or 0) for r in self.shown_invoices)
            self.records_title.set(f"發票紀錄:{company['abbr']},共 {len(self.shown_invoices)} 筆,"
                                   f"最近 {self.shown_invoices[0]['time'][:10]},總計 {total:,} 元(連按兩下開啟 Word 檔)")

    def _open_invoice_file(self, event=None):
        selection = self.records_tree.selection()
        if not selection or (event is not None and not self.records_tree.identify_row(event.y)):
            return
        self._open_record_file(self.shown_invoices[int(selection[0])], self)

    def _open_record_file(self, record, parent):
        path = record.get("path")
        if not path:
            messagebox.showinfo("發票紀錄", "這筆是本程式列印的,沒有原始 Word 檔。\n可以選取後按「匯出 Word」存成 Word 檔。", parent=parent)
            return
        try:
            os.startfile(path)
        except OSError as exc:
            messagebox.showerror("無法開啟", f"{path}\n{exc}", parent=parent)

    # ------------------------------------------------------------ 公司
    def _refresh_companies(self):
        found = company_search.search(self.company_index, self.search.get())
        self.tree.delete(*self.tree.get_children())
        for index in found:
            c = self.companies[index]
            self.tree.insert("", "end", iid=str(index),
                             values=(c["code"], c["abbr"], c["name"], c["taxid"], c["source"]))
        self.company_count.set(f"{len(found)} 家")

    def _on_company_select(self, _event):
        sel = self.tree.selection()
        if not sel:
            return
        company = self.companies[int(sel[0])]
        self.selected_company = company
        self.erp_invoice = None     # 換了公司,就不再是那張 ERP 發票
        self.buyer.set(company["name"])
        self.tax_id.set(company["taxid"])
        parts = [f"簡稱:{company['abbr']}"]
        if company.get("form"):
            parts.append(f"聯式:{company['form']}")
        if company.get("contact") or company.get("phone"):
            parts.append(f"聯絡:{company.get('contact', '')} {company.get('phone', '')}".strip())
        if company.get("ship_addr"):
            parts.append(f"送貨:{company['ship_addr']}")
        if company["source"] == "發票":
            parts.append("(霹靂六號沒有此公司,資料來自發票紀錄)")
        if company["source"] == "ERP":
            parts.append("(這家公司只在 ERP 裡)")
        if company.get("supply"):
            parts.append(f"供貨:{company['supply']}")
        self.company_info.set("  ".join(parts))
        warn = []
        if company.get("note"):
            warn.append(company["note"])
        if company.get("form") == "二聯式":
            warn.append("霹靂六號記載此公司為二聯式")
        self.company_warn.set(" / ".join(warn))
        self._show_mailing(company)
        self._fill_envelope(company)
        self._show_last_invoice()
        self._refresh_records()
        self._recalc()

    def _invoices_for(self, company):
        """這家公司的所有發票,最新的在前。統編或名稱相同都算,公司改名也找得到。"""
        tax_id = company["taxid"]
        found = [r for r in self.invoices if (tax_id and r["taxid"] == tax_id) or r["buyer"] == company["name"]]
        return sorted(found, key=lambda r: r["time"], reverse=True)

    def _history_for(self, company):
        """給「上次發票」與單價下拉用,略過檔名標示錯誤的發票。"""
        return [r for r in self._invoices_for(company) if "錯誤" not in r.get("file", "")] if company else []

    def _show_last_invoice(self):
        hist = self._history_for(self.selected_company)
        if not hist:
            self.last_hint.set("")
            return
        rows = "、".join(f"{r['name']} {r['qty']}{r['unit']} × {r['price']}" for r in hist[0]["rows"])
        self.last_hint.set(f"上次發票 {hist[0]['time'][:10]}:{rows}")

    def open_add_company(self):
        """若買受人欄是手打的新公司,直接帶入視窗。"""
        typed = self.buyer.get().strip()
        company = self.selected_company
        initial = {} if company and company["name"] == typed else {"name": typed, "taxid": self.tax_id.get().strip()}
        return catalog_ui.CompanyDialog(self, initial, self._save_company)

    def open_edit_company(self):
        """修改選取的公司。匯入或 ERP 的公司會另外存一筆蓋過原本那筆,原本的清單不會被改。"""
        company = self.selected_company
        if not company:
            messagebox.showinfo("修改公司", "請先在清單裡選一家公司。", parent=self)
            return None
        if catalog.editable(company):
            return catalog_ui.CompanyDialog(self, company, lambda entry, win: self._save_company(entry, win, company),
                                            f"修改公司:{company['name']}")
        note = (f"這家公司來自{company['source']},原本的資料不會被改。\n"
                "存檔後會多一筆自己建的資料蓋過它,刪掉那一筆就恢復原狀。")
        # editing 給原本那一筆,比對重複時才會略過它自己
        return catalog_ui.CompanyDialog(self, catalog.start_override(company),
                                        lambda entry, win: self._save_company(entry, win, company),
                                        f"修改公司:{company['name']}", note)

    def delete_company(self):
        company = self.selected_company
        if not company:
            messagebox.showinfo("刪除公司", "請先在清單裡選一家公司。", parent=self)
            return
        if not catalog.editable(company):
            messagebox.showinfo("刪除公司", f"「{company['name']}」來自{company['source']},不能從這裡刪除。\n"
                                            "可以按「修改公司」改成自己的資料。", parent=self)
            return
        message = f"要刪除「{company['name']}」嗎?"
        message += ("\n這一筆是蓋過原本那家公司的,刪掉就恢復成原本的資料。" if company.get("replaces")
                    else "\n已經印好的發票不受影響。")
        if not messagebox.askokcancel("刪除公司", message, parent=self):
            return
        mine = catalog.remove_company(read_json(self._data("my_companies.json"), []), company)
        if not self._write_companies(mine, self):
            return
        self.selected_company = None
        self.buyer.set("")
        self.tax_id.set("")
        self.company_info.set("")
        self.company_warn.set("")
        self._load_companies()
        self._refresh_companies()
        self.status.set(f"已刪除公司:{company['name']}")

    def _save_company(self, entry, parent, editing=None):
        """新增或修改一家公司。editing 有給就是改那一筆。"""
        errors, notes = catalog.company_problems(entry, self.companies, editing)
        if errors:
            messagebox.showerror("公司", "\n".join(errors), parent=parent)
            return False
        if notes and not messagebox.askokcancel("公司", "\n".join(notes + ["", "仍要儲存嗎?"]), parent=parent):
            return False
        mine = catalog.save_company(read_json(self._data("my_companies.json"), []), entry, editing)
        if not self._write_companies(mine, parent):
            return False
        name = entry["name"]
        self._load_companies()
        self.search.set("")
        self._refresh_companies()
        at = next((i for i, c in enumerate(self.companies) if c["name"] == name), None)
        if at is not None and self.tree.exists(str(at)):
            self.tree.selection_set(str(at))
            self.tree.see(str(at))
        self.status.set(f"已儲存公司:{name}")
        return True

    def _write_companies(self, mine, parent):
        try:
            write_json(self._data("my_companies.json"), mine)
        except OSError as exc:
            messagebox.showerror("公司", f"無法儲存:{exc}", parent=parent)
            return False
        return True

    # ------------------------------------------------------------ 品項管理
    def open_product_window(self):
        if getattr(self, "product_window", None) is not None and self.product_window.winfo_exists():
            self.product_window.lift()
            return
        self.product_window = catalog_ui.ProductWindow(self, self)

    def save_products(self, products, parent=None):
        """品項管理視窗存檔後,左邊的下拉選單跟著更新。"""
        try:
            write_json(self._data("products.json"), products)
        except OSError as exc:
            messagebox.showerror("品項", f"無法儲存:{exc}", parent=parent or self)
            return False
        self.products = products
        self._refresh_product_choices()
        return True

    def save_units(self, units, parent=None):
        """單位管理視窗存檔後,品項列的單位下拉選單跟著更新。"""
        clean = catalog.normalise_units(units)
        try:
            write_json(self._data("units.json"), clean)
        except OSError as exc:
            messagebox.showerror("單位", f"無法儲存:{exc}", parent=parent or self)
            return False
        self.units = clean
        self._refresh_product_choices()
        return True

    def save_unit_map(self, mapping, parent=None):
        """ERP 單位對應表存檔。下一次從 ERP 載入發票就會照新的對應換單位。"""
        clean = catalog.normalise_unit_map(mapping)
        try:
            write_json(self._data("unit_map.json"), clean)
        except OSError as exc:
            messagebox.showerror("ERP 單位對應", f"無法儲存:{exc}", parent=parent or self)
            return False
        self.unit_map = clean
        return True

    def _refresh_product_choices(self):
        names = [p["name"] for p in self.products]
        units = catalog.unit_choices(self.units, self.products)
        for row in self.rows:
            row["name_widget"]["values"] = names
            row["unit_widget"]["values"] = units

    # ------------------------------------------------------------ 品項與金額
    def _rows_data(self):
        return [(r["name"].get(), r["qty"].get(), r["unit"].get(), r["price"].get()) for r in self.rows]

    def _on_product(self, row):
        name = row["name"].get()
        for product in self.products:
            if product["name"] == name:
                row["unit"].set(product["unit"])
                break
        if not self.erp_invoice:    # ERP 的發票只換品名,單價和金額照舊
            row["price"].set("")

    def _fill_prices(self, row):
        """單價下拉:這家公司用過的價格在前,其次是此品項常見價格。"""
        name = row["name"].get()
        plain = re.sub(r"\s", "", name)
        prices = []
        for inv in self._history_for(self.selected_company)[:PRICE_HISTORY_INVOICES]:
            prices += [r["price"] for r in inv["rows"] if re.sub(r"\s", "", r["name"]) == plain]
        for product in self.products:
            if product["name"] == name:
                prices += product["prices"]
        row["price_widget"]["values"] = [p.replace(",", "") for p in dict.fromkeys(prices)]

    def _set_num_target(self, target):
        self.num_target = target

    def _press_key(self, key):
        widget, var = self.num_target
        text = var.get()
        if key == "⌫":
            var.set(text[:-1])
        elif key != "." or "." not in text:
            var.set(text + key)
        widget.focus_set()
        widget.icursor("end")

    def _clear_rows(self):
        self.erp_invoice = None
        for row in self.rows:
            row["name"].set("")
            row["qty"].set("")
            row["price"].set("")
            row["unit"].set(catalog.default_unit(self.units))

    def _recalc(self):
        if not hasattr(self, "canvas"):
            return
        try:
            month, day = int(self.month.get()), int(self.day.get())
        except ValueError:
            month, day = "", ""
        rows = self._rows_data()
        linked = self._linked_invoice()
        totals = linked["totals"] if linked else None
        try:
            self.values, result = core.build_values(self.buyer.get(), self.tax_id.get(), month, day, rows, totals,
                                                    self._price_places(), self.qty_price_on.get())
            chinese = self.values.get("chinese", "零" * core.CHINESE_CELLS)
        except ValueError:
            result = core.compute(rows, totals, self._price_places())
            self.values = {}
            chinese = "金額過大"
        self._show_erp_note(linked)
        if hasattr(self, "envelope_tab"):
            self.envelope_tab.sync_date()
        for row, amount in zip(self.rows, result["amounts"]):
            row["amount"].set(core.format_int(amount) if amount is not None else "")
        self.sum_text["subtotal"].set(core.format_int(result["subtotal"]))
        self.sum_text["tax"].set(core.format_int(result["tax"]))
        self.sum_text["total"].set(core.format_int(result["total"]))
        self.chinese_text.set(chinese)
        self._redraw()

    # ------------------------------------------------------------ 版面畫布
    def _font(self, family, px):
        key = (family, px)
        if key not in self.fonts:
            self.fonts[key] = tkfont.Font(family=family, size=-px)
        return self.fonts[key]

    def _page_pt(self):
        return self.layout["page_w_mm"] * core.MM, self.layout["page_h_mm"] * core.MM

    def _redraw(self):
        if not hasattr(self, "canvas"):
            return
        canvas = self.canvas
        canvas.delete("all")
        width, height = canvas.winfo_width(), canvas.winfo_height()
        page_w, page_h = self._page_pt()
        self.scale = max(0.3, min((width - 2 * PAGE_MARGIN_PX) / page_w, (height - 2 * PAGE_MARGIN_PX) / page_h))
        ox, oy = self.origin = (PAGE_MARGIN_PX, PAGE_MARGIN_PX)
        s = self.scale
        canvas.create_rectangle(ox, oy, ox + page_w * s, oy + page_h * s, fill="white", outline="#6b7682")
        mm = core.MM * s
        for i in range(1, int(self.layout["page_w_mm"] // 10) + 1):
            x = ox + i * 10 * mm
            canvas.create_line(x, oy, x, oy + page_h * s, fill=COLOR_GRID)
            if i % 5 == 0:
                canvas.create_text(x + 2, oy + 2, text=f"{i * 10}", anchor="nw", fill="#a8b0ba", font=(UI_FONT, 8))
        for i in range(1, int(self.layout["page_h_mm"] // 10) + 1):
            y = oy + i * 10 * mm
            canvas.create_line(ox, y, ox + page_w * s, y, fill=COLOR_GRID)
            if i % 5 == 0:
                canvas.create_text(ox + 2, y + 1, text=f"{i * 10}", anchor="nw", fill="#a8b0ba", font=(UI_FONT, 8))

        group = set()
        if self.selected_field:
            group = set(core.group_members(self.layout, self.selected_field, self.move_mode.get()))
        self.boxes = {}
        for fid, field in self.layout["fields"].items():
            self._draw_field(fid, field, group)
        self._sync_props()

    def _draw_field(self, fid, field, group):
        canvas, s = self.canvas, self.scale
        ox, oy = self.origin
        if field.get("kind") == "image":
            self._draw_stamp(fid, field, group)
            return
        text = self.values.get(fid, "")
        color = COLOR_TEXT if text else COLOR_SAMPLE
        text = text or field["sample"]
        font = self._font(field["font"], max(6, round(field["size"] * s)))
        ascent = font.metrics("ascent")
        x, y = ox + field["x"] * s, oy + field["y"] * s - ascent
        if field["pitch"]:
            for i, ch in enumerate(text):
                canvas.create_text(x + i * field["pitch"] * s, y, text=ch, anchor="nw", font=font, fill=color)
            x0, x1 = x, x + (len(text) - 1) * field["pitch"] * s + font.measure(text[-1])
        else:
            right = field["align"] == "right"
            canvas.create_text(x, y, text=text, anchor="ne" if right else "nw", font=font, fill=color)
            w = font.measure(text)
            x0, x1 = (x - w, x) if right else (x, x + w)
        y1 = y + font.metrics("linespace")
        pad = 2
        box = (x0 - pad, y - pad, x1 + pad, y1 + pad)
        self.boxes[fid] = box
        if fid == self.selected_field:
            canvas.create_rectangle(*box, outline=COLOR_SELECTED, width=2)
        elif fid in group:
            canvas.create_rectangle(*box, outline=COLOR_GROUP, width=1)
        else:
            canvas.create_rectangle(*box, outline=COLOR_BOX, dash=(2, 3))

    def _draw_stamp(self, fid, field, group):
        """印章的預覽。Tk 的圖只能整數倍縮放,所以圖是大約的大小,框才是實際印出來的範圍。"""
        canvas, s = self.canvas, self.scale
        ox, oy = self.origin
        photo = self.stamp_photo
        size = (photo.width(), photo.height()) if photo else None
        width, height = core.stamp_size(self.layout, size)
        x0, y0 = ox + field["x"] * s, oy + field["y"] * s
        x1, y1 = x0 + width * s, y0 + height * s
        printing = photo is not None and self.stamp_on.get()
        if photo is not None:
            canvas.create_image((x0 + x1) / 2, (y0 + y1) / 2, image=self._stamp_preview(width * s / photo.width()))
            if not printing:
                canvas.create_rectangle(x0, y0, x1, y1, fill="white", stipple="gray50", outline="")
        else:
            canvas.create_text((x0 + x1) / 2, (y0 + y1) / 2, text="印章\n(未選圖檔)", fill=COLOR_SAMPLE,
                               font=(UI_FONT, max(7, round(9 * s))), justify="center")
        self.boxes[fid] = (x0, y0, x1, y1)
        if fid == self.selected_field:
            canvas.create_rectangle(x0, y0, x1, y1, outline=COLOR_SELECTED, width=2)
        elif fid in group:
            canvas.create_rectangle(x0, y0, x1, y1, outline=COLOR_GROUP, width=1)
        else:
            canvas.create_rectangle(x0, y0, x1, y1, outline=COLOR_BOX, dash=(2, 3))

    def _stamp_preview(self, ratio):
        """縮放到大約 ratio 倍的印章。Tk 只能先放大整數倍再縮小整數倍,所以挑最接近的 放大/縮小 組合。"""
        photo = self.stamp_photo
        biggest = max(photo.width(), photo.height())
        choices = [(a, b) for a in range(1, 4) for b in range(1, 25) if a * biggest <= STAMP_PREVIEW_MAX_PX]
        key = min(choices or [(1, 1)], key=lambda ab: (abs(ab[0] / ab[1] - ratio), ab[0]))
        if key not in self.stamp_previews:
            zoom, sub = key
            image = photo.zoom(zoom) if zoom > 1 else photo
            self.stamp_previews[key] = image.subsample(sub) if sub > 1 else image
        return self.stamp_previews[key]

    def _hit(self, x, y):
        hits = [fid for fid, (x0, y0, x1, y1) in self.boxes.items() if x0 <= x <= x1 and y0 <= y <= y1]
        if not hits:
            return None
        def area(fid):
            x0, y0, x1, y1 = self.boxes[fid]
            return (x1 - x0) * (y1 - y0)
        return min(hits, key=area)     # 重疊時選最小的一格

    def _on_press(self, event):
        self.canvas.focus_set()
        self.selected_field = self._hit(event.x, event.y)
        self.drag = (event.x, event.y) if self.selected_field else None
        self._redraw()

    def _on_motion(self, event):
        if not self.drag or not self.selected_field:
            return
        dx, dy = (event.x - self.drag[0]) / self.scale, (event.y - self.drag[1]) / self.scale
        moved = self._move_group(dx, dy)
        self.drag = (self.drag[0] + moved[0] * self.scale, self.drag[1] + moved[1] * self.scale)
        self._redraw()

    def _on_release(self, _event):
        if self.drag:
            self.drag = None
            self._save_layout()

    def _move_group(self, dx, dy):
        """移動整組但不超出紙張,回傳實際移動量。"""
        fields = self.layout["fields"]
        members = core.group_members(self.layout, self.selected_field, self.move_mode.get())
        page_w, page_h = self._page_pt()
        dx = min(max(dx, -min(fields[m]["x"] for m in members)), page_w - max(fields[m]["x"] for m in members))
        dy = min(max(dy, -min(fields[m]["y"] for m in members)), page_h - max(fields[m]["y"] for m in members))
        for m in members:
            fields[m]["x"] += dx
            fields[m]["y"] += dy
        return dx, dy

    def _nudge(self, dx, dy, step_mm):
        if self.selected_field:
            self._move_group(dx * step_mm * core.MM, dy * step_mm * core.MM)
            self._redraw()
            self._save_layout()
        return "break"

    def _sync_props(self):
        """把選取格的數值顯示到上方欄位。"""
        self._syncing_props = True
        fid = self.selected_field
        state = "normal" if fid else "disabled"
        for widget in self.prop_widgets[:-1]:
            widget.configure(state=state)
        image = bool(fid) and self.layout["fields"][fid].get("kind") == "image"
        # 印章沒有字級,同一個欄位改成調寬度
        low, high = core.STAMP_WIDTH_RANGE if image else (6, 30)
        self.prop_labels[2].configure(text="寬 公厘" if image else "字級")
        self.prop_widgets[2].configure(from_=low, to=high, increment=1 if image else 0.5)
        if fid:
            field = self.layout["fields"][fid]
            self.prop_name.set(field["label"])
            self.prop_x.set(f"{field['x'] / core.MM:.1f}")
            self.prop_y.set(f"{field['y'] / core.MM:.1f}")
            self.prop_size.set(f"{field['w']:g}" if image else f"{field['size']:g}")
            self.prop_pitch.set(f"{field['pitch'] / core.MM:.2f}" if field["pitch"] else "")
            self.pitch_spin.configure(state="normal" if field["pitch"] else "disabled")
            self.prop_align.set("靠右" if field["align"] == "right" else "靠左")
            self.align_combo.configure(state="disabled" if field["pitch"] or image else "readonly")
        else:
            self.prop_name.set("(點選一格)")
            for var in (self.prop_x, self.prop_y, self.prop_size, self.prop_pitch, self.prop_align):
                var.set("")
            self.pitch_spin.configure(state="disabled")
            self.align_combo.configure(state="disabled")
        self._syncing_props = False

    def _apply_props(self):
        fid = self.selected_field
        if self._syncing_props or not fid:
            return
        field = self.layout["fields"][fid]
        page_w, page_h = self._page_pt()
        def read(var, low, high, fallback):
            value = core.parse_number(var.get())
            return min(max(float(value), low), high) if value is not None else fallback
        new_x = read(self.prop_x, 0, page_w / core.MM, field["x"] / core.MM) * core.MM
        new_y = read(self.prop_y, 0, page_h / core.MM, field["y"] / core.MM) * core.MM
        # 只有數值真的改了才動,避免小數四捨五入造成位置飄移
        if f"{field['x'] / core.MM:.1f}" != self.prop_x.get():
            field["x"] = new_x
        if f"{field['y'] / core.MM:.1f}" != self.prop_y.get():
            field["y"] = new_y
        if field.get("kind") == "image":
            field["w"] = read(self.prop_size, *core.STAMP_WIDTH_RANGE, field["w"])
        else:
            field["size"] = read(self.prop_size, 6, 30, field["size"])
            if field["pitch"]:
                if f"{field['pitch'] / core.MM:.2f}" != self.prop_pitch.get():
                    field["pitch"] = read(self.prop_pitch, 1, 30, field["pitch"] / core.MM) * core.MM
            else:
                field["align"] = "right" if self.prop_align.get() == "靠右" else "left"
        self._redraw()
        self._save_layout()

    def _apply_page(self):
        width, height = core.parse_number(self.page_w.get()), core.parse_number(self.page_h.get())
        if width is None or height is None or not (50 <= width <= 420 and 50 <= height <= 420):
            self.page_w.set(f"{self.layout['page_w_mm']:g}")
            self.page_h.set(f"{self.layout['page_h_mm']:g}")
            return
        if float(width) != self.layout["page_w_mm"] or float(height) != self.layout["page_h_mm"]:
            self.layout["page_w_mm"], self.layout["page_h_mm"] = float(width), float(height)
            self._redraw()
            self._save_layout()

    # ------------------------------------------------------------ 版面存檔
    def _profile_names(self):
        try:
            names = [f[:-5] for f in os.listdir(self._path("layouts")) if f.endswith(".json")]
        except OSError:
            names = []
        return sorted(set(names) | {DEFAULT_PROFILE, self.profile})

    def _save_layout(self):
        write_json(self._layout_path(self.profile), core.layout_to_save(self.layout))
        self.status.set(f"版面「{self.profile}」已儲存")

    def _save_settings(self):
        self.settings.update(profile=self.profile, printer=self.printer.get())
        if hasattr(self, "price_places_var"):
            self.settings.update({STAMP_SETTING: self.stamp_on.get(), QTY_PRICE_SETTING: self.qty_price_on.get(),
                                  PLACES_SETTING: self._price_places()})
        write_json(self._path("settings.json"), self.settings)

    def _form(self):
        """目前版面用的表單代號。"""
        return self.layout.get("form", core.HANDWRITTEN)

    def _show_layout(self):
        """版面換掉之後,把紙張大小和表單的顯示跟著更新。"""
        self.selected_field = None
        self.page_w.set(f"{self.layout['page_w_mm']:g}")
        self.page_h.set(f"{self.layout['page_h_mm']:g}")
        self.form_var.set(core.FORM_NAMES[self._form()])
        self._redraw()

    def _switch_form(self, display_name):
        """換表單會把整個版面換成那種紙的預設位置,所以先問一次。"""
        form = next((f for f, text in core.FORM_NAMES.items() if text == display_name), None)
        if form is None or form == self._form():
            return
        if not messagebox.askokcancel(
                "換表單", f"把版面「{self.profile}」換成{core.FORM_NAMES[form]}?\n"
                          "這一份版面裡調好的位置會全部換成那種紙的預設位置。\n"
                          "想同時留著兩種紙,請先「另存新版面」。", parent=self):
            self.form_var.set(core.FORM_NAMES[self._form()])
            return
        self.layout = core.default_layout(form)
        self._show_layout()
        self._save_layout()

    def _switch_profile(self, name):
        self.profile = name
        self.layout = core.merge_layout(read_json(self._layout_path(name), None))
        self._show_layout()
        self._save_settings()

    def _save_profile_as(self):
        name = simpledialog.askstring("另存新版面", "新版面名稱(例如:2026 新版發票):", parent=self)
        name = re.sub(r'[\\/:*?"<>|]', "", name or "").strip()
        if not name:
            return
        self.profile = name
        self._save_layout()
        self._save_settings()
        self.profile_combo["values"] = self._profile_names()
        self.profile_var.set(name)

    def _reset_field(self):
        if self.selected_field:
            # 還原成「這一種表單」的預設位置,不是永遠的手寫三聯。
            defaults = core.default_layout(self._form())["fields"]
            self.layout["fields"][self.selected_field] = defaults[self.selected_field]
            self._redraw()
            self._save_layout()

    def _reset_layout(self):
        if messagebox.askokcancel("還原整個版面", f"把版面「{self.profile}」全部還原成原始位置?", parent=self):
            self.layout = core.default_layout(self._form())
            self._show_layout()
            self._save_layout()

    # ------------------------------------------------------------ 列印
    def _send_to_printer(self, kind, values, doc_name, output=None):
        """送出列印並在背景記錄;成功時回傳印表機實際紙張,失敗回傳 None。"""
        items = core.print_items(self.layout, values)
        try:
            # 印章不記進列印紀錄(只記文字),所以另外加在要送出的清單後面
            paper = win_print.print_page(self.printer.get(), items + self._stamp_items(), self.layout["page_w_mm"],
                                         self.layout["page_h_mm"], doc_name, output)
        except win_print.PrintError as exc:
            self._write_log(self._print_record(kind, items, error=str(exc)))
            messagebox.showerror("列印失敗", str(exc), parent=self)
            return None
        self._write_log(self._print_record(kind, items, paper=paper))
        return paper

    def show_paper(self):
        """列出發票印表機內建的紙張,並檢查自訂的發票大小會不會被驅動程式換掉(不會列印)。"""
        printer = self.printer.get()
        if not printer:
            messagebox.showerror("紙張", "請先選擇印表機", parent=self)
            return
        width, height = self.layout["page_w_mm"], self.layout["page_h_mm"]
        paper_dialog.PaperDialog(self, printer, lambda: win_print.check_paper(printer, width, height))

    def print_invoice(self, output=None):
        rows = self._rows_data()
        errors, warnings = core.invoice_problems(self.buyer.get(), self.tax_id.get(), self.month.get(), self.day.get(),
                                                 rows, self._price_places())
        if errors:
            messagebox.showerror("無法列印", "\n".join(errors), parent=self)
            return False
        if not self.printer.get():
            messagebox.showerror("無法列印", "請選擇印表機", parent=self)
            return False
        total = self.sum_text["total"].get()
        lines = [f"買受人:{self.buyer.get().strip()}", f"統一編號:{self.tax_id.get().strip() or '(無)'}",
                 f"日期:{int(self.month.get())} 月 {int(self.day.get())} 日", f"總計:{total} 元", f"印表機:{self.printer.get()}"]
        erp, number = self._linked_invoice(), ""
        if erp:
            notes = self._erp_print_notes(erp)
            if notes is None:
                return False
            warnings += notes
            number = erp["invoice_no"] or self._ask_invoice_no(erp)
            if number is None:
                return False
            lines = [f"開立公司:{erp['seller']}", f"發票號碼:{number or '(先不填)'}"] + lines
        elif self.erp_invoice:
            warnings.append(f"品項金額和 ERP 發票 {self.erp_invoice['erp_invoice']} 不同,這次列印不會對應到 ERP")
        lines.append("印章:" + ("要印" if self.stamp_on.get() else "不印")
                     + ("" if self.qty_price_on.get() else ",數量和單價不印"))
        if warnings:
            lines += ["", "請注意:"] + warnings
        if not messagebox.askokcancel("確認列印", "\n".join(lines), parent=self):
            return False
        if erp:
            erp["invoice_no"] = number
        paper = self._send_to_printer("invoice", self.values, f"發票 {self.buyer.get().strip()}", output)
        if paper is None:
            if erp:
                erp["invoice_no"] = erp["raw"]["tw_invoice_no"] or ""
            return False
        self._show_last_invoice()
        self._save_settings()
        note = self._after_erp_print(erp) if erp else ""
        self.status.set(f"已送出列印:{self.buyer.get().strip()} {total} 元 {note}")
        return True

    def print_test_page(self, output=None):
        if not self.printer.get():
            messagebox.showerror("無法列印", "請選擇印表機", parent=self)
            return False
        message = f"用白紙印一張範例,疊在空白發票上對光檢查位置。\n\n印表機:{self.printer.get()}"
        if not messagebox.askokcancel("對位測試頁", message, parent=self):
            return False
        paper = self._send_to_printer("test", core.sample_values(self.layout), "發票對位測試", output)
        if paper is None:
            return False
        self.status.set("已送出對位測試頁")
        return True

    # ------------------------------------------------------------ 列印紀錄
    def _print_record(self, kind, items, paper=None, error=""):
        """記下這次列印的時間、內容與實際位置,之後版面改了副本也不會變。"""
        record = {
            "time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "kind": kind,
            "status": "failed" if error else "sent",
            "error": error,
            "printer": self.printer.get(),
            "profile": self.profile,
            "page_mm": [self.layout["page_w_mm"], self.layout["page_h_mm"]],
            "paper_mm": [round(paper[0], 1), round(paper[1], 1)] if paper else None,
            "items": [{key: item[key] for key in ("text", "x", "y", "font", "size", "align", "pitch")} for item in items],
        }
        if kind == "test":
            return record
        buyer = self.buyer.get().strip()
        company = self.selected_company if self.selected_company and self.selected_company["name"] == buyer else {}
        rows = self._rows_data()
        erp = self._linked_invoice()
        places = self._price_places()
        result = core.compute(rows, erp["totals"] if erp else None, places)
        if erp:
            record.update(erp_invoice=erp["erp_invoice"], invoice_no=erp["invoice_no"], seller=erp["seller"])
        record.update(
            buyer=buyer, taxid=self.tax_id.get().strip(), code=company.get("code", ""), abbr=company.get("abbr", ""),
            month=int(self.month.get()), day=int(self.day.get()),
            subtotal=core.format_int(result["subtotal"]), tax=core.format_int(result["tax"]),
            total=core.format_int(result["total"]), chinese=core.chinese_amount(result["total"]),
            rows=[{"name": name.strip(), "qty": core.format_number(core.parse_number(qty)), "unit": unit.strip(),
                   "price": core.format_price(core.parse_number(price), places), "amount": core.format_int(amount)}
                  for (name, qty, unit, price), amount in zip(rows, result["amounts"]) if amount is not None])
        return record

    def _write_log(self, record):
        try:
            print_log.append(self._log_path(), record)
        except OSError as exc:
            messagebox.showwarning("列印紀錄", f"已送出列印,但這次沒有記錄到:\n{exc}", parent=self)
            return
        if print_log.is_sent_invoice(record):
            self.invoices.append(record)
            self._refresh_records()
        if self.log_window is not None and self.log_window.winfo_exists():
            self._refresh_log_window()

    def open_log_window(self):
        if self.log_window is not None and self.log_window.winfo_exists():
            self.log_window.lift()
            self._refresh_log_window()
            return
        win = self.log_window = tk.Toplevel(self)
        win.title("發票紀錄(全部)")
        win.geometry("1320x640")
        win.columnconfigure(0, weight=1)
        win.rowconfigure(1, weight=1)
        top = ttk.Frame(win, padding=(8, 8, 8, 0))
        top.grid(row=0, column=0, sticky="ew")
        ttk.Label(top, text="搜尋(公司、同音字、拼音、統編、日期、品項)").pack(side="left")
        self.log_search = tk.StringVar()
        self.log_search.trace_add("write", lambda *_: self._refresh_log_window())
        ttk.Entry(top, textvariable=self.log_search, width=36).pack(side="left", padx=4)
        ttk.Button(top, text="清除", width=5, command=lambda: self.log_search.set("")).pack(side="left")
        table = ttk.Frame(win, padding=(8, 8, 8, 0))
        table.grid(row=1, column=0, sticky="nsew")
        columns = (("time", "時間", 145), ("source", "來源", 75), ("kind", "類型", 75), ("date", "發票日期", 65), ("buyer", "買受人", 200),
                   ("taxid", "統編", 75), ("rows", "品項", 300), ("total", "總計", 75), ("printer", "印表機", 150),
                   ("status", "結果", 110))
        self.log_tree = ttk.Treeview(table, columns=[c[0] for c in columns], show="headings", selectmode="extended")
        for key, title, width in columns:
            self.log_tree.heading(key, text=title)
            self.log_tree.column(key, width=width, stretch=key in ("buyer", "rows"), anchor="w")
        bar = ttk.Scrollbar(table, command=self.log_tree.yview)
        self.log_tree.configure(yscrollcommand=bar.set)
        self.log_tree.pack(side="left", fill="both", expand=True)
        bar.pack(side="left", fill="y")
        self.log_tree.bind("<ButtonPress-1>", self._on_log_press)
        self.log_tree.bind("<ButtonRelease-1>", self._on_log_click)
        self.log_tree.bind("<<TreeviewSelect>>", self._on_log_select)
        self.log_tree.bind("<Button-3>", lambda e: self._row_menu(e, self.log_tree, self.log_records, win))
        actions = ttk.Frame(win, padding=8)
        actions.grid(row=2, column=0, sticky="ew")
        self.log_count = tk.StringVar()
        ttk.Label(actions, textvariable=self.log_count).pack(side="left")
        ttk.Button(actions, text="匯出選取的發票 (Word)", command=self.export_invoice_copies).pack(side="right")
        ttk.Button(actions, text="匯出紀錄清單 (Word)", command=self.export_log_list).pack(side="right", padx=(0, 6))
        self._refresh_log_window()

    def _refresh_log_window(self):
        """舊 Word 發票加上本程式的紀錄,最新的在最上面。"""
        records = self.past_invoices + print_log.read_all(self._log_path())
        matchers = company_search.matchers_for(self.log_search.get())
        wanted = [r for r in records if self._record_matches(r, matchers)]
        self.log_records = sorted(wanted, key=lambda r: r.get("time", ""), reverse=True)
        self.log_tree.delete(*self.log_tree.get_children())
        for i, r in enumerate(self.log_records):
            self.log_tree.insert("", "end", iid=str(i), values=(
                r.get("time", ""), print_log.source_text(r), print_log.kind_text(r), print_log.date_text(r), r.get("buyer", ""),
                r.get("taxid", ""), print_log.rows_text(r), r.get("total", ""), r.get("printer", ""), print_log.status_text(r)))
        self.log_count.set(f"顯示 {len(self.log_records)} / {len(records)} 筆。點一列看發票內容,按右鍵可複製或刪除;按住 Ctrl 或 Shift 可選多筆。匯出清單:沒選取就匯出目前顯示的全部。")

    def _row_menu(self, event, tree, records, parent):
        """右鍵選單。點到沒選取的列就改選那一列;已選多筆時一起處理。"""
        row = tree.identify_row(event.y)
        if not row:
            return
        if row not in tree.selection():
            tree.selection_set(row)
        chosen = [records[int(i)] for i in tree.selection()]
        label = "刪除這筆紀錄" if len(chosen) == 1 else f"刪除選取的 {len(chosen)} 筆紀錄"
        menu = tk.Menu(parent, tearoff=0)
        if len(chosen) == 1 and print_log.can_copy(chosen[0]):
            menu.add_command(label="複製成新發票", command=lambda: self.copy_to_form(chosen[0]))
            menu.add_separator()
        menu.add_command(label=label, command=lambda: self.delete_records(chosen, parent))
        menu.tk_popup(event.x_root, event.y_root)
        menu.grab_release()

    def _company_for(self, buyer, tax_id):
        """清單裡的這家公司:名稱和統編都相同的優先,其次是其中一項相同。"""
        same = [c for c in self.companies if c["name"] == buyer or (tax_id and c["taxid"] == tax_id)]
        exact = [c for c in same if c["name"] == buyer and c["taxid"] == tax_id]
        return (exact or same or [None])[0]

    def copy_to_form(self, record):
        """把一筆發票帶回左邊,右邊預覽跟著更新;改好再列印就是新的一張,舊紀錄不動。日期用今天,金額重新計算。"""
        self._fill_form(record)
        today = datetime.date.today()
        self.month.set(str(today.month))
        self.day.set(str(today.day))
        self.status.set("已複製到左邊,日期改為今天。修改後按「列印發票」就是新的一張,原本的紀錄不會變。")
        self.lift()
        self.focus_force()

    def _fill_form(self, record):
        """把買受人和品項填到左邊,日期由呼叫的人決定。"""
        buyer, tax_id = record.get("buyer", ""), record.get("taxid", "")
        company = self._company_for(buyer, tax_id)
        self.search.set("")
        self.selected_company = None
        if company:
            row = str(self.companies.index(company))
            self.tree.selection_set(row)
            self.tree.see(row)
            self.update()           # 先讓選公司的動作跑完,才不會蓋掉下面帶入的內容
        else:
            self.company_info.set("")
            self.company_warn.set("")
            self._show_mailing(None)
            self._fill_envelope(None, buyer=buyer)
            self._show_last_invoice()
            self._refresh_records()
        self.buyer.set(buyer)
        self.tax_id.set(tax_id)
        if company:
            notes = [self.company_warn.get()] if self.company_warn.get() else []
            if company["name"] != buyer:
                notes.append(f"這張發票的名稱與公司清單不同,清單是「{company['name']}」")
            if company["taxid"] != tax_id:
                notes.append(f"這張發票的統編與公司清單不同,清單是「{company['taxid'] or '空白'}」")
            self.company_warn.set(" / ".join(notes))
        self._clear_rows()
        for row, data in zip(self.rows, record["rows"]):
            row["name"].set(data["name"])
            row["qty"].set(data["qty"].replace(",", ""))
            if data["unit"]:
                row["unit"].set(data["unit"])
            row["price"].set(data["price"].replace(",", ""))

    # ------------------------------------------------------------ ERP 發票
    def _erp_access(self):
        return read_json(self._path(ERP_ACCESS_FILE), None)

    def _in_background(self, work, done):
        """在背景做事,畫面不會卡住;做完在畫面這邊呼叫 done(結果, 錯誤)。"""
        outcome = []

        def run():
            try:
                outcome.append((work(), None))
            except Exception as exc:    # 背景的錯誤要帶回畫面,否則使用者只會看到沒反應
                outcome.append((None, exc))

        thread = threading.Thread(target=run, daemon=True)
        thread.start()

        def check():
            if thread.is_alive():
                self.after(100, check)
            else:
                done(*outcome[0])

        self.after(100, check)

    def _erp_enabled(self):
        """ERPNext 是選用的。settings.json 沒寫時,這台電腦有金鑰才算開著。"""
        setting = self.settings.get(ERP_SETTING)
        if setting is not None:
            return bool(setting)
        return os.path.exists(self._path(ERP_ACCESS_FILE))

    def _erp_button_text(self):
        return "從 ERP 載入" if self.erp_enabled else "連接 ERPNext…"

    def enable_erp(self):
        """在設定裡記下要連 ERPNext。"""
        self.settings[ERP_SETTING] = True
        self.erp_enabled = True
        self._save_settings()
        self.erp_button.configure(text=self._erp_button_text())
        self._refresh_from_erp()

    def _setup_erp_access(self):
        """第一次使用:在 ERP 建立專用帳號,金鑰存在這台電腦。"""
        message = ("第一次使用,要在 ERP 建立一個列印專用的帳號。\n"
                   "它用來讀取發票、填寫發票號碼、記下作廢的號碼。它沒有登入密碼,不能改發票的其他內容,也看不到客戶主檔和帳務。\n"
                   f"金鑰會存在這台電腦的 {ERP_ACCESS_FILE}。\n\n要建立嗎?")
        if not messagebox.askokcancel("連線到 ERP", message, parent=self):
            return

        def done(access, error):
            if error:
                self.status.set("無法連線到 ERP")
                messagebox.showerror("連線到 ERP", str(error), parent=self)
                return
            try:
                write_json(self._path(ERP_ACCESS_FILE), access)
            except OSError as exc:
                messagebox.showerror("連線到 ERP", f"無法儲存金鑰:{exc}", parent=self)
                return
            self.status.set("已連線到 ERP")
            self.open_erp_window()

        self.status.set("正在 ERP 建立專用帳號,請稍候……")
        self._in_background(erp_link.create_access, done)

    def open_erp_window(self):
        """列出 ERP 最近的發票,選一張帶到左邊。"""
        if not self.erp_enabled:
            message = ("這個程式不需要 ERPNext 也能用:公司和品項都可以自己在「新增公司」和「品項管理」裡建立。\n\n"
                       "要連 ERPNext 的話,這台電腦需要:\n"
                       f"・執行中的 Docker 容器 {erp_link.BACKEND}\n"
                       "・ERP 上裝好 tw_search 的 invoice_print.py\n\n"
                       "要開啟 ERPNext 連線嗎?(之後可以在 settings.json 把 \"erpnext\" 改成 false 關掉)")
            if not messagebox.askokcancel("ERPNext(選用)", message, parent=self):
                return
            self.enable_erp()
        access = self._erp_access()
        if not access:
            self._setup_erp_access()
            return
        if self.erp_window is not None and self.erp_window.winfo_exists():
            self.erp_window.lift()
            self._fetch_erp_invoices(access)
            return
        win = self.erp_window = tk.Toplevel(self)
        win.title("從 ERP 載入發票")
        win.geometry("1240x600")
        win.columnconfigure(0, weight=1)
        win.rowconfigure(1, weight=1)
        top = ttk.Frame(win, padding=(8, 8, 8, 0))
        top.grid(row=0, column=0, sticky="ew")
        ttk.Label(top, text="搜尋(公司、同音字、拼音、統編、發票號碼、日期、品項)").pack(side="left")
        self.erp_search = tk.StringVar()
        self.erp_search.trace_add("write", lambda *_: self._refresh_erp_window())
        entry = ttk.Entry(top, textvariable=self.erp_search, width=36)
        entry.pack(side="left", padx=4)
        entry.focus_set()
        ttk.Button(top, text="清除", width=5, command=lambda: self.erp_search.set("")).pack(side="left")
        table = ttk.Frame(win, padding=(8, 8, 8, 0))
        table.grid(row=1, column=0, sticky="nsew")
        columns = (("date", "記帳日期", 85), ("number", "發票號碼", 95), ("seller", "開立公司", 75), ("buyer", "買受人", 190),
                   ("taxid", "統編", 75), ("rows", "品項", 310), ("total", "總計", 70), ("state", "狀態", 220))
        self.erp_tree = ttk.Treeview(table, columns=[c[0] for c in columns], show="headings", selectmode="browse")
        for key, title, width in columns:
            self.erp_tree.heading(key, text=title)
            self.erp_tree.column(key, width=width, stretch=key in ("buyer", "rows", "state"), anchor="w")
        bar = ttk.Scrollbar(table, command=self.erp_tree.yview)
        self.erp_tree.configure(yscrollcommand=bar.set)
        self.erp_tree.pack(side="left", fill="both", expand=True)
        bar.pack(side="left", fill="y")
        self.erp_tree.bind("<Double-1>", self._on_erp_double_click)
        actions = ttk.Frame(win, padding=8)
        actions.grid(row=2, column=0, sticky="ew")
        self.erp_count = tk.StringVar(value="讀取中……")
        ttk.Label(actions, textvariable=self.erp_count).pack(side="left")
        ttk.Button(actions, text="帶到左邊", command=self._load_selected_erp).pack(side="right")
        ttk.Button(actions, text="重新整理", command=self.open_erp_window).pack(side="right", padx=(0, 6))
        self._fetch_erp_invoices(access)

    def _fetch_erp_invoices(self, access):
        def done(rows, error):
            if self.erp_window is None or not self.erp_window.winfo_exists():
                return
            if error:
                self.erp_count.set("讀取失敗")
                messagebox.showerror("從 ERP 載入", str(error), parent=self.erp_window)
                return
            self.erp_records = [erp_link.to_record(raw, self.item_names, self.unit_map) for raw in rows or []]
            self._refresh_erp_window()

        self.erp_count.set("讀取中……")
        self._in_background(lambda: erp_link.list_invoices(access), done)

    def _refresh_erp_window(self):
        matchers = company_search.matchers_for(self.erp_search.get())
        self.erp_shown = [r for r in self.erp_records if self._record_matches(r, matchers)]
        self.erp_tree.delete(*self.erp_tree.get_children())
        printed = self._erp_printed()
        for i, r in enumerate(self.erp_shown):
            self.erp_tree.insert("", "end", iid=str(i), values=(
                r["time"], r["invoice_no"], r["seller"], r["buyer"], r["taxid"], print_log.rows_text(r), r["total"],
                self._erp_state(r, printed)))
        self.erp_count.set(f"顯示 {len(self.erp_shown)} / {len(self.erp_records)} 張(ERP 最近的已提交發票)。連按兩下或按「帶到左邊」。")

    def _erp_state(self, record, printed):
        if record["problem"]:
            return f"不能印:{record['problem']}"
        time = printed.get(record["erp_invoice"])
        return f"已列印 {time[:16]}" if time else ""

    def _erp_printed(self):
        """本程式印過的 ERP 發票,和最後一次列印的時間。"""
        return {r["erp_invoice"]: r["time"] for r in self.invoices if r.get("erp_invoice")}

    def _on_erp_double_click(self, event):
        if self.erp_tree.identify_row(event.y):
            self._load_selected_erp()

    def _load_selected_erp(self):
        selection = self.erp_tree.selection()
        if not selection:
            messagebox.showinfo("從 ERP 載入", "請先選一張發票", parent=self.erp_window)
            return
        if self.load_erp_invoice(erp_link.to_record(self.erp_shown[int(selection[0])]["raw"], self.item_names, self.unit_map)):
            self.erp_window.destroy()

    def load_erp_invoice(self, record):
        """把 ERP 的發票帶到左邊,日期是 ERP 的記帳日期,金額照 ERP。"""
        if record["problem"]:
            messagebox.showerror("這張不能印", f"{record['erp_invoice']} {record['problem']}", parent=self.erp_window or self)
            return False
        buyer, record["notes"] = self._printed_buyer(record)
        self._fill_form(dict(record, buyer=buyer))
        self._show_mailing(self.selected_company, record["seller"])
        self.month.set(str(record["month"]))
        self.day.set(str(record["day"]))
        if record["notes"]:
            self.company_warn.set(" / ".join(filter(None, [self.company_warn.get()] + record["notes"])))
        self.erp_invoice = record
        self._fill_envelope(self.selected_company, record["seller"], buyer)
        self._recalc()
        self.status.set(f"已帶入 ERP 發票 {record['erp_invoice']}。按「列印發票」前請確認內容。")
        self.lift()
        self.focus_force()
        return True

    def _printed_buyer(self, record):
        """發票上該印的名稱和要提醒的事。ERP 的客戶名有時多了括號裡的備註,所以同統編就用上次發票印的名稱。"""
        buyer, tax_id = record["buyer"], record["taxid"]
        history = self._history_for({"name": buyer, "taxid": tax_id})
        if not history:
            has_note = "(" in buyer or "(" in buyer
            return buyer, [f"「{buyer}」還沒印過,名稱有括號,請確認是登記的名稱"] if has_note else []
        last, notes = history[0], []
        if last["taxid"] != tax_id:
            notes.append(f"統編:ERP 是 {tax_id or '空白'},上次發票是 {last['taxid'] or '空白'}")
        if last["buyer"] != buyer:
            notes.append(f"買受人用上次發票的名稱,ERP 是「{buyer}」")
        return last["buyer"], notes

    def _linked_invoice(self):
        """左邊對應的 ERP 發票;品項金額改過就不算,改回來又算。"""
        erp = self.erp_invoice
        return erp if erp and core.compute(self._rows_data())["amounts"] == erp["amounts"] else None

    def _show_erp_note(self, linked):
        erp = self.erp_invoice
        if not erp:
            self.erp_label.grid_remove()
            return
        if linked:
            self.erp_note.set(f"ERP 發票 {erp['erp_invoice']},開立公司 {erp['seller']},發票號碼 {erp['invoice_no'] or '尚未填'}")
        else:
            self.erp_note.set(f"品項金額和 ERP 發票 {erp['erp_invoice']} 不同,這次列印不會對應到 ERP")
        self.erp_label.configure(style="TLabel" if linked else "Warn.TLabel")
        self.erp_label.grid()

    def _erp_print_notes(self, erp):
        """印之前再向 ERP 確認一次這張發票。回傳要提醒的事;不能印時回傳 None。"""
        try:
            current = erp_link.get_invoice(self._erp_access(), erp["erp_invoice"])
        except erp_link.ErpError as exc:
            messagebox.showerror("無法確認 ERP 發票", str(exc), parent=self)
            return None
        if current != erp["raw"]:
            messagebox.showerror("ERP 發票已變更", f"{erp['erp_invoice']} 在帶入之後改過或取消了,請重新從 ERP 載入。", parent=self)
            return None
        notes = list(erp["notes"])
        printed = self._erp_printed().get(erp["erp_invoice"])
        if printed:
            notes.append(f"這張 ERP 發票已經在 {printed[:16]} 印過")
        elif erp["invoice_no"]:
            notes.append(f"ERP 上已有發票號碼 {erp['invoice_no']},如果已經印過就不要再印")
        if not erp["totals"]["tax"]:
            notes.append("這張發票沒有營業稅")
        if erp["raw"].get("tw_invoice_kind") == "二聯式":
            notes.append("這張是二聯式,印表機裡要放二聯式的發票")
        for line, row in zip(erp["rows"], self.rows):
            if line["item_code"] not in self.item_names:
                notes.append(f"{line['item_code']} 第一次印,發票上會寫「{row['name'].get().strip()}」,請確認品名和單位")
        return notes

    def _erp_numbers(self, erp, method, post=False, **params):
        """ERP 上和這張的發票號碼有關的呼叫,走和其他 ERP 呼叫相同的連線。"""
        return erp_link._call(self._erp_access(), method, {"invoice": erp["erp_invoice"], **params}, post=post)

    def _ask_invoice_no(self, erp):
        """這張的發票號碼,先帶入 ERP 算出的下一號,和紙上一樣按確定就好。空字串是先不填,None 是取消列印。"""
        try:
            answer = self._erp_numbers(erp, "next_invoice_no") or {}
        except erp_link.ErpError:
            answer = {}     # 問不到下一號就照舊手動輸入
        current = answer.get("number") or ""
        while True:
            choice, text = self._invoice_no_box(erp, answer, current)
            current = text.strip().upper()
            if choice == "cancel":
                return None
            if choice == "void":
                following = self._void_invoice_no(erp, current, answer)
                if following is not answer:
                    answer, current = following, following.get("number") or ""
            elif not current:
                return ""
            elif self._invoice_no_fits(erp, current):
                return current

    def _invoice_no_box(self, erp, answer, current):
        """問號碼的視窗。回傳 (ok、void 或 cancel, 框裡的號碼)。"""
        if answer.get("number"):
            lines = [f"下一張應該是 {answer['number']}({erp['seller']})。", "請對一下印表機裡的紙,一樣就直接按確定,不一樣再改。"]
        else:
            lines = [f"{answer['message']}。" if answer.get("message") else "請輸入印表機裡這張發票的號碼,例如 AB12345678。"]
        lines.append("不確定的話可以留白,之後再到 ERP 填。")

        win = tk.Toplevel(self)
        win.title("發票號碼")
        win.transient(self)
        win.resizable(False, False)
        value = tk.StringVar(win, current)
        result = ["cancel", ""]

        def pick(choice):
            result[:] = [choice, value.get()]
            win.destroy()

        def on_return(event):
            # Enter 按的是目前選到的按鈕,用 Tab 移到別的按鈕再按 Enter 不會當成確定
            if isinstance(event.widget, ttk.Button):
                event.widget.invoke()
            else:
                pick("ok")

        ttk.Label(win, text="\n".join(lines), justify="left", wraplength=480, padding=(14, 14, 14, 8)).pack(fill="x")
        entry = ttk.Entry(win, textvariable=value, width=24, font=("", 12))
        entry.pack(padx=14, anchor="w")
        bar = ttk.Frame(win, padding=14)
        bar.pack(fill="x")
        for text, choice in (("確定", "ok"), ("這張作廢,換下一張", "void"), ("取消", "cancel")):
            ttk.Button(bar, text=text, command=lambda choice=choice: pick(choice)).pack(side="left", padx=(0, 6))
        win.bind("<Return>", on_return)
        win.bind("<Escape>", lambda _event: pick("cancel"))
        win.protocol("WM_DELETE_WINDOW", lambda: pick("cancel"))
        win.geometry(f"+{self.winfo_rootx() + 120}+{self.winfo_rooty() + 80}")
        win.grab_set()
        entry.focus_set()
        entry.select_range(0, "end")
        self.wait_window(win)
        return tuple(result)

    def _invoice_no_fits(self, erp, number):
        """這個號碼能不能用,看起來不對時讓人決定。連不上 ERP 時先放行,寫回 ERP 時還會再擋。"""
        used = next((r for r in self.erp_records if r["invoice_no"] == number and r["erp_invoice"] != erp["erp_invoice"]), None)
        if not core.valid_invoice_no(number):
            messagebox.showerror("發票號碼", "格式不對,應為兩個英文字母加八個數字", parent=self)
            return False
        if used:
            messagebox.showerror("發票號碼", f"{number} 已經用在 {used['erp_invoice']}", parent=self)
            return False
        try:
            result = self._erp_numbers(erp, "check_invoice_no", number=number)
        except erp_link.ErpError:
            return True
        if result["errors"]:
            messagebox.showerror("發票號碼", "\n".join(result["errors"]), parent=self)
            return False
        if result["notes"]:
            return messagebox.askokcancel("發票號碼請再確認", "\n".join(result["notes"] + ["", "仍要用這個號碼嗎?"]), parent=self)
        return True

    def _void_invoice_no(self, erp, number, answer):
        """記下印壞的號碼,回傳 ERP 接下來給的號碼。沒有作廢時回傳原本的。"""
        if not number:
            messagebox.showerror("作廢發票號碼", "請先在框裡填要作廢的號碼", parent=self)
            return answer
        reason = simpledialog.askstring("作廢發票號碼", f"{number} 這張作廢,改用下一張。\n原因(可以留白):", parent=self)
        if reason is None:
            return answer
        try:
            voided = self._erp_numbers(erp, "void_invoice_no", post=True, number=number, reason=reason.strip())
        except erp_link.ErpError as exc:
            messagebox.showerror("作廢發票號碼", str(exc), parent=self)
            return answer
        self.status.set(f"發票號碼 {number} 已記作廢")
        return voided["next"]

    def _after_erp_print(self, erp):
        """記住品名,再把新填的發票號碼寫回 ERP。回傳要加在狀態列的文字。"""
        self._remember_item_names(erp)
        number, saved = erp["invoice_no"], erp["raw"]["tw_invoice_no"] or ""
        if number == saved:
            return ""
        try:
            erp_link.set_invoice_no(self._erp_access(), erp["erp_invoice"], number, saved)
        except erp_link.ErpError as exc:
            messagebox.showwarning("發票號碼沒有寫回 ERP", f"已送出列印,但 {number} 沒有寫回 ERP:\n{exc}\n\n請到 ERP 的 {erp['erp_invoice']} 手動填入。", parent=self)
            return f"(發票號碼 {number} 沒有寫回 ERP)"
        erp["raw"]["tw_invoice_no"] = number
        self._show_erp_note(erp)
        return f"發票號碼 {number} 已寫回 ERP"

    def _remember_item_names(self, erp):
        """第一次印的 ERP 品項,記住它在發票上怎麼寫。只記新的:為某一家改的品名不該影響其他客戶。"""
        names = dict(self.item_names)
        for line, row in zip(erp["rows"], self.rows):
            names.setdefault(line["item_code"], {"name": row["name"].get().strip(), "unit": row["unit"].get().strip()})
        if names == self.item_names:
            return
        try:
            write_json(self._data("item_names.json"), names)
        except OSError as exc:
            messagebox.showwarning("品名對照", f"這次的品名沒有記下來:{exc}", parent=self)
            return
        self.item_names = names

    def delete_records(self, records, parent):
        """從程式的紀錄移除,原本的 Word 檔不動;被刪的內容另存一份。"""
        lines = [f"{r.get('time', '')[:16]}  {r.get('buyer') or print_log.kind_text(r)}  {r.get('total', '')}" for r in records[:DELETE_PREVIEW_ROWS]]
        if len(records) > DELETE_PREVIEW_ROWS:
            lines.append(f"……還有 {len(records) - DELETE_PREVIEW_ROWS} 筆")
        message = "\n".join([f"確定要刪除這 {len(records)} 筆紀錄?", ""] + lines + ["", "只會從紀錄移除,原本的 Word 檔不會被刪除。"])
        if not messagebox.askokcancel("刪除紀錄", message, icon="warning", default="cancel", parent=parent):
            return False
        word_paths = {r.get("path") for r in records if r.get("source") == "word"}
        try:
            print_log.keep_deleted(self._path("logs", "deleted_records.jsonl"), records)
            if word_paths:
                kept = [r for r in self.past_invoices if r.get("path") not in word_paths]
                write_json(self._data("past_invoices.json"), kept, indent=None)
            print_log.remove(self._log_path(), [r for r in records if r.get("source") != "word"])
        except OSError as exc:
            messagebox.showerror("刪除失敗", f"紀錄沒有變更:\n{exc}", parent=parent)
            self._load_invoices()
            return False
        self._load_invoices()
        if self._viewer_open() and self.viewer.record in records:
            self.viewer.destroy()
        self._show_last_invoice()
        self._refresh_records()
        if self.log_window is not None and self.log_window.winfo_exists():
            self._refresh_log_window()
        self.status.set(f"已刪除 {len(records)} 筆紀錄")
        return True

    def _record_matches(self, record, matchers):
        text = print_log.search_text(record)
        return all(m.text in text or m.sound_hit(self._buyer_keys(record)) for m in matchers)

    def _buyer_keys(self, record):
        """這筆紀錄買受人的同音資料,含公司清單裡的簡稱與別名。"""
        buyer, tax_id = record.get("buyer", ""), record.get("taxid", "")
        if (buyer, tax_id) not in self.buyer_keys:
            company = self._company_for(buyer, tax_id)
            names = [buyer, record.get("abbr", "")] + (company_search.company_names(company) if company else [])
            self.buyer_keys[buyer, tax_id] = company_search.make_keys(names)
        return self.buyer_keys[buyer, tax_id]

    def _viewer_open(self):
        return self.viewer is not None and self.viewer.winfo_exists()

    def _on_log_press(self, event):
        self.log_press_row = self.log_tree.identify_row(event.y)

    def _on_log_click(self, event):
        """單擊一列顯示發票;按住 Ctrl 或 Shift 是在多選,不開視窗。"""
        pressed, self.log_press_row = self.log_press_row, None
        if event.state & (SHIFT_MASK | CONTROL_MASK) or self.log_tree.identify_region(event.x, event.y) != "cell":
            return
        row = self.log_tree.identify_row(event.y)
        if row and row == pressed:      # 按下與放開都在這一列;點右鍵選單放開時不算
            self.show_invoice(self.log_records[int(row)])

    def _on_log_select(self, _event):
        """視窗開著時,用方向鍵換列也跟著更新。"""
        selection = self.log_tree.selection()
        if self._viewer_open() and len(selection) == 1:
            self.viewer.show(self.log_records[int(selection[0])])

    def show_invoice(self, record):
        if not self._viewer_open():
            self.viewer = InvoiceViewer(self.log_window, self)
            win = self.log_window
            win.update_idletasks()
            width, height = 1000, 680
            x = min(win.winfo_rootx() + win.winfo_width() + 8, max(0, self.winfo_screenwidth() - width - 10))
            y = max(0, min(win.winfo_rooty(), self.winfo_screenheight() - height - 80))
            self.viewer.geometry(f"{width}x{height}+{x}+{y}")
        self.viewer.show(record)
        self.viewer.lift()

    def _selected_log_records(self):
        return [self.log_records[int(i)] for i in self.log_tree.selection()]

    def _export_dir(self):
        return (self.settings.get("export_dir") or self._word_dir()
                or os.path.join(os.path.expanduser("~"), "Documents"))

    def _word_dir(self):
        """匯出 Word 發票的資料夾;還沒選過時是空字串。"""
        return self.settings.get(WORD_DIR_SETTING) or ""

    def _remember_word_dir(self, folder):
        self.settings[WORD_DIR_SETTING] = folder
        self._save_settings()

    def _word_dir_start(self):
        """還沒選資料夾時,從最近一張舊 Word 發票所在的資料夾開始選。"""
        latest = max(self.past_invoices, key=lambda r: r.get("time", ""), default=None)
        folder = os.path.dirname(latest.get("path", "")) if latest else ""
        return folder if folder and os.path.isdir(folder) else self._export_dir()

    def _remember_export_dir(self, folder):
        self.settings["export_dir"] = folder
        self._save_settings()

    def export_log_list(self):
        records = self._selected_log_records() or self.log_records
        if not records:
            messagebox.showinfo("匯出紀錄清單", "沒有符合的紀錄", parent=self.log_window)
            return None
        now = datetime.datetime.now()
        path = filedialog.asksaveasfilename(parent=self.log_window, title="匯出紀錄清單", initialdir=self._export_dir(),
                                            initialfile=f"發票紀錄{now:%Y%m%d}.doc", defaultextension=".doc",
                                            filetypes=[("Word 文件", "*.doc")])
        if not path:
            return None
        try:
            word_export.write(path, word_export.log_list(records, now.strftime("%Y-%m-%d %H:%M:%S")))
        except OSError as exc:
            messagebox.showerror("匯出失敗", f"{exc}\n如果這個檔案正在 Word 中開啟,請先關閉。", parent=self.log_window)
            return None
        self._remember_export_dir(os.path.dirname(path))
        messagebox.showinfo("匯出完成", f"已匯出 {len(records)} 筆紀錄:\n{path}", parent=self.log_window)
        return path

    def export_invoice_copies(self):
        """發票紀錄視窗:匯出選取的發票。"""
        records = [r for r in self._selected_log_records() if print_log.can_export(r)]
        if not records:
            messagebox.showinfo("匯出 Word", "請先在清單中選擇要匯出的發票", parent=self.log_window)
            return []
        return self._export_records(records, self.log_window)

    def export_selected_invoices(self):
        """公司的發票紀錄:匯出選取的發票。"""
        records = [self.shown_invoices[int(i)] for i in self.records_tree.selection()]
        if not records:
            messagebox.showinfo("匯出 Word", "請先在發票紀錄中選擇要匯出的發票", parent=self)
            return []
        return self._export_records(records, self)

    def export_current_invoice(self):
        """把左邊正在填的發票存成 Word 檔,不列印。"""
        errors, warnings = core.invoice_problems(self.buyer.get(), self.tax_id.get(), self.month.get(), self.day.get(),
                                                 self._rows_data(), self._price_places())
        if errors:
            messagebox.showerror("無法匯出", "\n".join(errors), parent=self)
            return []
        if warnings and not messagebox.askokcancel("匯出 Word", "\n".join(warnings + ["", "仍要匯出嗎?"]), parent=self):
            return []
        record = self._print_record("export", core.print_items(self.layout, self.values))
        record["printer"] = ""
        paths = self._export_records([record], self)
        if paths:
            record["file"] = os.path.basename(paths[0])
            self._write_log(record)
        return paths

    def _export_records(self, records, parent):
        """每筆發票存成一個 Word 檔,存到記住的資料夾。檔名照現有習慣自動取,只匯出一份時可以改。"""
        files = [self._suggested_file(record) for record in records]
        dialog = word_dialog.ExportDialog(parent, files, self._word_dir(), self._remember_word_dir, self._word_dir_start())
        parent.wait_window(dialog)
        if not dialog.result:
            return []
        paths = []
        try:
            for record, path in zip(records, dialog.result):
                self._export_one(record, path)
                paths.append(path)
        except OSError as exc:
            messagebox.showerror("匯出失敗", f"已匯出 {len(paths)} 份後發生錯誤:\n{exc}\n如果這個檔案正在 Word 中開啟,請先關閉。",
                                 parent=parent)
            return paths
        names = "\n".join(os.path.basename(p) for p in paths[:10]) + ("\n…" if len(paths) > 10 else "")
        messagebox.showinfo("匯出完成", f"已匯出 {len(paths)} 份到 {os.path.dirname(paths[0])}\n\n{names}", parent=parent)
        return paths

    @staticmethod
    def _original_word_file(record):
        source = record.get("path")
        return source if source and os.path.exists(source) else ""

    def _suggested_file(self, record):
        """建議的 (檔名, 副檔名)。舊 Word 發票用原本的檔名,其他照現有習慣取。"""
        if self._original_word_file(record):
            return os.path.splitext(record["file"])
        return word_export.name_stem(self._ready_for_copy(record)), ".doc"

    def _export_one(self, record, path):
        """舊發票直接複製原本的 Word 檔;其他依紀錄產生。"""
        source = self._original_word_file(record)
        if source:
            if os.path.normcase(os.path.abspath(source)) != os.path.normcase(os.path.abspath(path)):
                shutil.copyfile(source, path)
            return
        word_export.write(path, word_export.invoice_copy(self._ready_for_copy(record), self._advance))

    def _ready_for_copy(self, record):
        """補上簡稱與位置:有當時的位置就用當時的,否則用目前的版面。"""
        extra = {}
        if not record.get("abbr"):
            for company in self.companies:
                if company["taxid"] and company["taxid"] == record.get("taxid"):
                    extra["abbr"] = company["abbr"]
                    break
        if not record.get("items"):
            extra["items"] = core.print_items(self.layout, print_log.values_from_record(record))
            extra["page_mm"] = [self.layout["page_w_mm"], self.layout["page_h_mm"]]
        return {**record, **extra}

    def _advance(self, family, size, ch):
        """字元寬度(pt),用來算 Word 副本的字距。"""
        return self._font(family, 1000).measure(ch) / 1000 * size


def main():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        pass
    InvoiceApp().mainloop()


if __name__ == "__main__":
    main()
