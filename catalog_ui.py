"""公司與品項的視窗:新增、修改、刪除。資料的部分都在 catalog.py。"""
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

import catalog

PAD = 12
ENTRY_CHARS = 42


class CompanyDialog(tk.Toplevel):
    """新增或修改一家公司。on_submit(entry, 視窗) 回傳 True 就關閉。"""
    FIELDS = (("name", "公司全名 *"), ("abbr", "簡稱"), ("taxid", "統一編號"), ("code", "代號"),
              ("form", "聯式"), ("contact", "聯絡人"), ("phone", "電話"),
              ("ship_addr", "送貨地址"), ("note", "備註"))
    CHOICES = {"form": catalog.FORMS}

    def __init__(self, parent, initial, on_submit, title="新增公司", note=""):
        super().__init__(parent)
        self.title(title)
        self.transient(parent)
        self.resizable(False, False)
        self.on_submit = on_submit
        self.replaces = initial.get("replaces", "")
        self.vars = {}
        frame = ttk.Frame(self, padding=PAD)
        frame.pack(fill="both", expand=True)
        row = 0
        if note:
            ttk.Label(frame, text=note, wraplength=360, justify="left", foreground="#51606f").grid(
                row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
            row = 1
        for key, label in self.FIELDS:
            ttk.Label(frame, text=label).grid(row=row, column=0, sticky="w", pady=2)
            self.vars[key] = tk.StringVar(value=str(initial.get(key, "") or ""))
            if key in self.CHOICES:
                widget = ttk.Combobox(frame, textvariable=self.vars[key], values=self.CHOICES[key],
                                      width=ENTRY_CHARS - 2, state="readonly")
            else:
                widget = ttk.Entry(frame, textvariable=self.vars[key], width=ENTRY_CHARS)
            widget.grid(row=row, column=1, padx=(8, 0), pady=2, sticky="w")
            if key == "name":
                widget.focus_set()
            row += 1
        buttons = ttk.Frame(frame)
        buttons.grid(row=row, column=0, columnspan=2, sticky="e", pady=(10, 0))
        ttk.Button(buttons, text="儲存", command=self.submit).pack(side="left", padx=(0, 6))
        ttk.Button(buttons, text="取消", command=self.destroy).pack(side="left")
        self.bind("<Return>", lambda _e: self.submit())
        self.bind("<Escape>", lambda _e: self.destroy())
        self.wait_visibility()
        self.grab_set()

    def submit(self):
        entry = {key: var.get().strip() for key, var in self.vars.items()}
        if self.replaces:
            entry["replaces"] = self.replaces
        if self.on_submit(entry, self):
            self.destroy()


class ProductDialog(tk.Toplevel):
    """新增或修改一個品項。"""
    FIELDS = (("name", "品名 *"), ("unit", "單位"), ("prices", "常用單價"), ("note", "備註"))
    HINTS = {"prices": "用逗號或空白分開,例如 85, 90, 1200(不要打千分位逗號)。會出現在單價下拉選單裡。"}

    def __init__(self, parent, initial, on_submit, units=(), title="新增品項"):
        super().__init__(parent)
        self.title(title)
        self.transient(parent)
        self.resizable(False, False)
        self.on_submit = on_submit
        self.vars = {}
        frame = ttk.Frame(self, padding=PAD)
        frame.pack(fill="both", expand=True)
        row = 0
        for key, label in self.FIELDS:
            ttk.Label(frame, text=label).grid(row=row, column=0, sticky="w", pady=2)
            self.vars[key] = tk.StringVar(value=str(initial.get(key, "") or ""))
            if key == "unit":
                widget = ttk.Combobox(frame, textvariable=self.vars[key],
                                      values=tuple(units) or (catalog.DEFAULT_UNIT,), width=ENTRY_CHARS - 2)
            else:
                widget = ttk.Entry(frame, textvariable=self.vars[key], width=ENTRY_CHARS)
            widget.grid(row=row, column=1, padx=(8, 0), pady=2, sticky="w")
            if key == "name":
                widget.focus_set()
            row += 1
            if key in self.HINTS:
                ttk.Label(frame, text=self.HINTS[key], foreground="#51606f").grid(
                    row=row, column=1, sticky="w", padx=(8, 0))
                row += 1
        buttons = ttk.Frame(frame)
        buttons.grid(row=row, column=0, columnspan=2, sticky="e", pady=(10, 0))
        ttk.Button(buttons, text="儲存", command=self.submit).pack(side="left", padx=(0, 6))
        ttk.Button(buttons, text="取消", command=self.destroy).pack(side="left")
        self.bind("<Return>", lambda _e: self.submit())
        self.bind("<Escape>", lambda _e: self.destroy())
        self.wait_visibility()
        self.grab_set()

    def submit(self):
        entry = {key: var.get().strip() for key, var in self.vars.items()}
        if self.on_submit(entry, self):
            self.destroy()


class ProductWindow(tk.Toplevel):
    """品項清單:新增、修改、刪除,也可以從發票紀錄整理出用過的品項。"""
    COLUMNS = (("name", "品名", 170), ("unit", "單位", 60), ("prices", "常用單價", 220), ("note", "備註", 220))

    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.title("品項管理")
        self.geometry("760x460")
        self.transient(parent)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)

        top = ttk.Frame(self, padding=(8, 8, 8, 0))
        top.grid(row=0, column=0, sticky="ew")
        ttk.Label(top, text="搜尋").pack(side="left")
        self.search = tk.StringVar()
        self.search.trace_add("write", lambda *_: self.refresh())
        entry = ttk.Entry(top, textvariable=self.search, width=28)
        entry.pack(side="left", padx=4)
        entry.focus_set()
        ttk.Button(top, text="清除", width=5, command=lambda: self.search.set("")).pack(side="left")
        self.count = tk.StringVar()
        ttk.Label(top, textvariable=self.count).pack(side="left", padx=(8, 0))

        table = ttk.Frame(self, padding=(8, 8, 8, 0))
        table.grid(row=1, column=0, sticky="nsew")
        self.tree = ttk.Treeview(table, columns=[c[0] for c in self.COLUMNS], show="headings", selectmode="browse")
        for key, title, width in self.COLUMNS:
            self.tree.heading(key, text=title)
            self.tree.column(key, width=width, stretch=key in ("prices", "note"), anchor="w")
        bar = ttk.Scrollbar(table, command=self.tree.yview)
        self.tree.configure(yscrollcommand=bar.set)
        self.tree.pack(side="left", fill="both", expand=True)
        bar.pack(side="left", fill="y")
        self.tree.bind("<Double-1>", lambda _e: self.edit())
        self.tree.bind("<Delete>", lambda _e: self.remove())

        buttons = ttk.Frame(self, padding=8)
        buttons.grid(row=2, column=0, sticky="ew")
        ttk.Button(buttons, text="新增品項", command=self.add).pack(side="left")
        ttk.Button(buttons, text="修改", command=self.edit).pack(side="left", padx=6)
        ttk.Button(buttons, text="刪除", command=self.remove).pack(side="left")
        ttk.Button(buttons, text="單位管理", command=self.open_units).pack(side="left", padx=(18, 0))
        ttk.Button(buttons, text="從發票紀錄匯入", command=self.import_from_invoices).pack(side="left", padx=6)
        ttk.Button(buttons, text="關閉", command=self.destroy).pack(side="right")
        self.hint = tk.StringVar(value="品名會出現在左邊品項欄的下拉選單裡,選了就自動帶入單位。")
        ttk.Label(self, textvariable=self.hint, padding=(10, 0, 10, 8), wraplength=720,
                  justify="left", foreground="#51606f").grid(row=3, column=0, sticky="w")
        self.refresh()

    # ------------------------------------------------------------ 清單
    def refresh(self):
        wanted = self.search.get().strip()
        self.shown = [p for p in self.app.products if not wanted or wanted in p.get("name", "")
                      or wanted in (p.get("note") or "")]
        self.tree.delete(*self.tree.get_children())
        for i, product in enumerate(self.shown):
            self.tree.insert("", "end", iid=str(i), values=(product.get("name", ""), product.get("unit", ""),
                                                            catalog.prices_text(product), product.get("note", "")))
        self.count.set(f"{len(self.shown)} 項 / 共 {len(self.app.products)} 項")

    def selected(self):
        selection = self.tree.selection()
        return self.shown[int(selection[0])] if selection else None

    def _units(self):
        return catalog.unit_choices(self.app.units, self.app.products)

    def open_units(self):
        UnitWindow(self, self.app)

    # ------------------------------------------------------------ 動作
    def add(self):
        ProductDialog(self, {"unit": catalog.default_unit(self.app.units)}, self._save, self._units())

    def edit(self):
        product = self.selected()
        if not product:
            messagebox.showinfo("修改品項", "請先選一個品項。", parent=self)
            return
        initial = dict(product, prices=catalog.prices_text(product))
        ProductDialog(self, initial, lambda entry, win: self._save(entry, win, product),
                      self._units(), f"修改品項:{product['name']}")

    def _save(self, entry, window, editing=None):
        errors, notes = catalog.product_problems(entry, self.app.products, editing)
        if errors:
            messagebox.showerror("品項", "\n".join(errors), parent=window)
            return False
        if notes and not messagebox.askokcancel("品項", "\n".join(notes + ["", "仍要儲存嗎?"]), parent=window):
            return False
        products = catalog.save_product(self.app.products, entry, editing)
        if not self.app.save_products(products, parent=window):
            return False
        self.refresh()
        self.hint.set(f"已儲存品項:{entry['name']}")
        return True

    def remove(self):
        product = self.selected()
        if not product:
            messagebox.showinfo("刪除品項", "請先選一個品項。", parent=self)
            return
        if not messagebox.askokcancel("刪除品項", f"要刪除「{product['name']}」嗎?\n已經印好的發票不受影響。", parent=self):
            return
        if self.app.save_products(catalog.remove_product(self.app.products, product), parent=self):
            self.refresh()
            self.hint.set(f"已刪除品項:{product['name']}")

    def import_from_invoices(self):
        """把發票紀錄裡出現過的品名和單價整理成品項,不用一個一個打。"""
        invoices = self.app.invoices
        if not invoices:
            messagebox.showinfo("從發票紀錄匯入", "還沒有發票紀錄。", parent=self)
            return
        products, added, priced = catalog.from_invoices(invoices, self.app.products)
        if not added and not priced:
            messagebox.showinfo("從發票紀錄匯入", "發票紀錄裡的品項都已經在清單裡了。", parent=self)
            return
        message = f"從 {len(invoices)} 張發票裡找到:\n新品項 {added} 項,新的常用單價 {priced} 個。\n\n要加進品項清單嗎?"
        if not messagebox.askokcancel("從發票紀錄匯入", message, parent=self):
            return
        if self.app.save_products(products, parent=self):
            self.refresh()
            self.hint.set(f"已從發票紀錄加入 {added} 項品項、{priced} 個常用單價。")


class UnitWindow(tk.Toplevel):
    """單位清單:新增、修改、刪除,並挑一個當新的一列預設帶的單位。"""

    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.title("單位管理")
        self.geometry("380x420")
        self.transient(parent)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

        table = ttk.Frame(self, padding=(8, 8, 8, 0))
        table.grid(row=0, column=0, sticky="nsew")
        self.tree = ttk.Treeview(table, columns=("unit", "mark"), show="headings", selectmode="browse")
        for key, title, width in (("unit", "單位", 200), ("mark", "", 80)):
            self.tree.heading(key, text=title)
            self.tree.column(key, width=width, anchor="w")
        bar = ttk.Scrollbar(table, command=self.tree.yview)
        self.tree.configure(yscrollcommand=bar.set)
        self.tree.pack(side="left", fill="both", expand=True)
        bar.pack(side="left", fill="y")
        self.tree.bind("<Double-1>", lambda _e: self.edit())
        self.tree.bind("<Delete>", lambda _e: self.remove())

        buttons = ttk.Frame(self, padding=8)
        buttons.grid(row=1, column=0, sticky="ew")
        ttk.Button(buttons, text="新增", width=6, command=self.add).pack(side="left")
        ttk.Button(buttons, text="修改", width=6, command=self.edit).pack(side="left", padx=4)
        ttk.Button(buttons, text="刪除", width=6, command=self.remove).pack(side="left")
        ttk.Button(buttons, text="設為預設", command=self.make_default).pack(side="left", padx=(12, 0))
        # 沒在用 ERP 的話不必看到這個。
        if getattr(self.app, "erp_enabled", False):
            ttk.Button(buttons, text="ERP 對應…", command=self.open_map).pack(side="left", padx=(8, 0))
        ttk.Button(buttons, text="關閉", command=self.destroy).pack(side="right")
        self.hint = tk.StringVar()
        ttk.Label(self, textvariable=self.hint, padding=(10, 0, 10, 8), wraplength=350,
                  justify="left", foreground="#51606f").grid(row=2, column=0, sticky="w")
        self.bind("<Escape>", lambda _e: self.destroy())
        self.refresh()

    def refresh(self):
        self.shown = catalog.normalise_units(self.app.units)
        self.tree.delete(*self.tree.get_children())
        for i, unit in enumerate(self.shown):
            self.tree.insert("", "end", iid=str(i), values=(unit, "預設" if i == 0 else ""))
        self.hint.set(f"共 {len(self.shown)} 個。最上面那個是新的一列預設帶的單位;"
                      "選了品項的話,品項自己的單位會蓋過預設。")

    def selected(self):
        selection = self.tree.selection()
        return self.shown[int(selection[0])] if selection else None

    def open_map(self):
        UnitMapWindow(self, self.app)

    def _ask(self, title, initial=""):
        answer = simpledialog.askstring(title, "單位(例如:kg、箱、式):", initialvalue=initial, parent=self)
        return (answer or "").strip()

    def _pick(self, title):
        unit = self.selected()
        if not unit:
            messagebox.showinfo(title, "請先選一個單位。", parent=self)
        return unit

    def add(self):
        unit = self._ask("新增單位")
        if not unit:
            return
        self._store(catalog.save_unit(self.app.units, unit), f"已加入單位:{unit}")

    def edit(self):
        unit = self._pick("修改單位")
        if not unit:
            return
        changed = self._ask(f"修改單位:{unit}", unit)
        if not changed or changed == unit:
            return
        self._store(catalog.save_unit(self.app.units, changed, unit), f"已把「{unit}」改成「{changed}」。")

    def remove(self):
        unit = self._pick("刪除單位")
        if not unit:
            return
        if not messagebox.askokcancel("刪除單位", f"要把「{unit}」從清單裡刪掉嗎?\n"
                                                 "已經印好的發票和品項上的單位都不受影響。", parent=self):
            return
        self._store(catalog.remove_unit(self.app.units, unit), f"已刪除單位:{unit}")

    def make_default(self):
        unit = self._pick("設為預設")
        if not unit:
            return
        self._store(catalog.set_default_unit(self.app.units, unit), f"新的一列現在預設帶「{unit}」。")

    def _store(self, units, done):
        if self.app.save_units(units, parent=self):
            self.refresh()
            self.hint.set(done)


class UnitMapDialog(tk.Toplevel):
    """新增或修改一筆 ERP 單位對應。"""
    FIELDS = (("erp", "ERP 的寫法 *"), ("printed", "發票上印 *"))

    def __init__(self, parent, initial, on_submit, units=(), title="新增單位對應"):
        super().__init__(parent)
        self.title(title)
        self.transient(parent)
        self.resizable(False, False)
        self.on_submit = on_submit
        self.vars = {}
        frame = ttk.Frame(self, padding=PAD)
        frame.pack(fill="both", expand=True)
        for row, (key, label) in enumerate(self.FIELDS):
            ttk.Label(frame, text=label).grid(row=row, column=0, sticky="w", pady=2)
            self.vars[key] = tk.StringVar(value=str(initial.get(key, "") or ""))
            if key == "printed":
                widget = ttk.Combobox(frame, textvariable=self.vars[key],
                                      values=tuple(units) or (catalog.DEFAULT_UNIT,), width=ENTRY_CHARS - 2)
            else:
                widget = ttk.Entry(frame, textvariable=self.vars[key], width=ENTRY_CHARS)
            widget.grid(row=row, column=1, padx=(8, 0), pady=2, sticky="w")
            if key == "erp":
                widget.focus_set()
        ttk.Label(frame, text="ERP 送來的單位寫法要一字不差,大小寫也算。", foreground="#51606f").grid(
            row=len(self.FIELDS), column=1, sticky="w", padx=(8, 0))
        buttons = ttk.Frame(frame)
        buttons.grid(row=len(self.FIELDS) + 1, column=0, columnspan=2, sticky="e", pady=(10, 0))
        ttk.Button(buttons, text="儲存", command=self.submit).pack(side="left", padx=(0, 6))
        ttk.Button(buttons, text="取消", command=self.destroy).pack(side="left")
        self.bind("<Return>", lambda _e: self.submit())
        self.bind("<Escape>", lambda _e: self.destroy())
        self.wait_visibility()
        self.grab_set()

    def submit(self):
        entry = {key: var.get().strip() for key, var in self.vars.items()}
        if self.on_submit(entry, self):
            self.destroy()


class UnitMapWindow(tk.Toplevel):
    """ERP 單位對應表:ERP 送來的單位寫法,換成發票上要印的寫法。

    品項自己有填單位的話還是以品項為準,這張表只管品項沒填的時候。
    """
    COLUMNS = (("erp", "ERP 的寫法", 150), ("printed", "發票上印", 150))

    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.title("ERP 單位對應")
        self.geometry("420x400")
        self.transient(parent)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

        table = ttk.Frame(self, padding=(8, 8, 8, 0))
        table.grid(row=0, column=0, sticky="nsew")
        self.tree = ttk.Treeview(table, columns=[c[0] for c in self.COLUMNS], show="headings", selectmode="browse")
        for key, title, width in self.COLUMNS:
            self.tree.heading(key, text=title)
            self.tree.column(key, width=width, anchor="w")
        bar = ttk.Scrollbar(table, command=self.tree.yview)
        self.tree.configure(yscrollcommand=bar.set)
        self.tree.pack(side="left", fill="both", expand=True)
        bar.pack(side="left", fill="y")
        self.tree.bind("<Double-1>", lambda _e: self.edit())
        self.tree.bind("<Delete>", lambda _e: self.remove())

        buttons = ttk.Frame(self, padding=8)
        buttons.grid(row=1, column=0, sticky="ew")
        ttk.Button(buttons, text="新增", width=6, command=self.add).pack(side="left")
        ttk.Button(buttons, text="修改", width=6, command=self.edit).pack(side="left", padx=4)
        ttk.Button(buttons, text="刪除", width=6, command=self.remove).pack(side="left")
        ttk.Button(buttons, text="關閉", command=self.destroy).pack(side="right")
        self.hint = tk.StringVar()
        ttk.Label(self, textvariable=self.hint, padding=(10, 0, 10, 8), wraplength=390,
                  justify="left", foreground="#51606f").grid(row=2, column=0, sticky="w")
        self.bind("<Escape>", lambda _e: self.destroy())
        self.refresh()

    def refresh(self):
        self.shown = sorted(catalog.normalise_unit_map(self.app.unit_map).items())
        self.tree.delete(*self.tree.get_children())
        for i, (erp, printed) in enumerate(self.shown):
            self.tree.insert("", "end", iid=str(i), values=(erp, printed))
        self.hint.set(f"共 {len(self.shown)} 筆。沒對應到的單位會照 ERP 原樣印;"
                      "改了之後下一次從 ERP 載入發票才會套用。")

    def selected(self):
        selection = self.tree.selection()
        return self.shown[int(selection[0])] if selection else None

    def _pick(self, title):
        pair = self.selected()
        if not pair:
            messagebox.showinfo(title, "請先選一筆對應。", parent=self)
        return pair

    def add(self):
        UnitMapDialog(self, {}, self._save, catalog.unit_choices(self.app.units, self.app.products))

    def edit(self):
        pair = self._pick("修改單位對應")
        if not pair:
            return
        erp, printed = pair
        UnitMapDialog(self, {"erp": erp, "printed": printed},
                      lambda entry, win: self._save(entry, win, erp),
                      catalog.unit_choices(self.app.units, self.app.products), f"修改單位對應:{erp}")

    def _save(self, entry, window, editing=None):
        if not entry.get("erp") or not entry.get("printed"):
            messagebox.showerror("ERP 單位對應", "兩邊都要填。", parent=window)
            return False
        mapping = catalog.save_unit_map(self.app.unit_map, entry["erp"], entry["printed"], editing)
        if not self.app.save_unit_map(mapping, parent=window):
            return False
        self.refresh()
        self.hint.set(f"ERP 的「{entry['erp']}」會印成「{entry['printed']}」。")
        return True

    def remove(self):
        pair = self._pick("刪除單位對應")
        if not pair:
            return
        erp, printed = pair
        if not messagebox.askokcancel("刪除單位對應", f"要刪掉「{erp} → {printed}」嗎?\n"
                                                   f"之後 ERP 的「{erp}」會照原樣印。", parent=self):
            return
        if self.app.save_unit_map(catalog.remove_unit_map(self.app.unit_map, erp), parent=self):
            self.refresh()
            self.hint.set(f"已刪除對應:{erp}")
