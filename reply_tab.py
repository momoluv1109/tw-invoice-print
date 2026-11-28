"""回郵信封分頁:左邊是橫式信封預覽,可以拖曳每一格;右邊選收件公司、回郵批號和張數,也可以掃條碼查是寄給誰的。"""
import datetime
import tkinter as tk
from tkinter import messagebox, ttk

import envelope
import invoice_core as core
import paper_dialog
import print_log
import reply_envelope as reply
import win_print
from envelope_tab import (COLOR_BOX, COLOR_DESK, COLOR_PAPER, COLOR_SAMPLE, COLOR_SELECTED, COLOR_TEXT, FINE_NUDGE_MM,
                          FORM_WIDTH_CHARS, MARGIN_PX, NUDGE_MM, PREFERRED_PRINTER, SHORT_NOTE_WRAP)

KIND = "reply"


class ReplyTab(ttk.Frame):
    def __init__(self, parent, app, layout_saved):
        super().__init__(parent, padding=(4, 6, 4, 4))
        self.app = app
        self.layout = reply.merge_layout(layout_saved)
        self.saved_layout = reply.layout_to_save(self.layout)    # 上次儲存的位置,比對有沒有改過
        self.just_saved = False
        self.selected = None
        self.drag = None
        self.boxes = {}
        self.scale = 1.0
        self.origin = (MARGIN_PX, MARGIN_PX)
        # 程式自己填的值;欄位還是這個值就代表使用者沒改過,可以自動換
        first = reply.RECIPIENTS[0] if reply.RECIPIENTS else ""
        self.auto = {"recipient": first, "buyer": "", "batch": ""}
        self.recipient = tk.StringVar(value=first)
        self.batch = tk.StringVar()
        self.copies = tk.StringVar(value="1")
        self.buyer = tk.StringVar()
        self.flip = tk.BooleanVar(value=bool(app.settings.get(reply.FLIP_SETTING)))
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(self, background=COLOR_DESK, highlightthickness=0, takefocus=1)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self._build_form()
        self.canvas.bind("<Configure>", lambda _e: self.redraw())
        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_motion)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        for key, dx, dy in (("Left", -1, 0), ("Right", 1, 0), ("Up", 0, -1), ("Down", 0, 1)):
            self.canvas.bind(f"<{key}>", lambda _e, a=dx, b=dy: self._nudge(a, b, NUDGE_MM))
            self.canvas.bind(f"<Shift-{key}>", lambda _e, a=dx, b=dy: self._nudge(a, b, FINE_NUDGE_MM))
        for var in (self.recipient, self.batch):
            var.trace_add("write", lambda *_: self.redraw())
        for var in (self.batch, self.copies):
            var.trace_add("write", lambda *_: self._update_range())
        self.suggest_batch()
        self._update_range()

    def _update_range(self):
        """張數旁邊寫出會印哪些號碼:從起始批號開始連號。"""
        first = self.batch.get().strip()
        try:
            count = int(self.copies.get())
        except ValueError:
            count = 0
        if not reply.valid_batch(first) or not 1 <= count <= reply.MAX_COPIES:
            self.range_note.set(f"1 到 {reply.MAX_COPIES} 張,從起始批號連號" if not 1 <= count <= reply.MAX_COPIES else "")
            return
        try:
            run = reply.batch_run(first, count)
        except ValueError as exc:
            self.range_note.set(str(exc))
            return
        self.range_note.set(f"會印 {run[0]}" if count == 1 else f"會印 {run[0]} ~ {run[-1]},共 {count} 張")

    def _build_form(self):
        form = ttk.Frame(self, padding=(8, 0, 0, 0))
        form.grid(row=0, column=1, sticky="ns")
        form.columnconfigure(1, weight=1)
        ttk.Label(form, text="收件公司").grid(row=0, column=0, sticky="w", pady=2)
        ttk.Combobox(form, textvariable=self.recipient, values=reply.RECIPIENTS, state="readonly",
                     width=FORM_WIDTH_CHARS - 2).grid(row=0, column=1, sticky="ew", padx=(4, 0), pady=2)

        ttk.Label(form, text="起始批號").grid(row=1, column=0, sticky="w", pady=2)
        batch_row = ttk.Frame(form)
        batch_row.grid(row=1, column=1, sticky="ew", padx=(4, 0), pady=2)
        ttk.Entry(batch_row, textvariable=self.batch, width=12).pack(side="left")
        ttk.Button(batch_row, text="下一號", width=7, command=lambda: self.suggest_batch(force=True)).pack(side="left", padx=(4, 0))
        self.batch_note = tk.StringVar()
        ttk.Label(form, textvariable=self.batch_note, foreground="#51606f", wraplength=SHORT_NOTE_WRAP, justify="left").grid(
            row=2, column=0, columnspan=2, sticky="w")

        ttk.Label(form, text="張數").grid(row=3, column=0, sticky="w", pady=2)
        copies_row = ttk.Frame(form)
        copies_row.grid(row=3, column=1, sticky="ew", padx=(4, 0), pady=2)
        ttk.Spinbox(copies_row, textvariable=self.copies, from_=1, to=reply.MAX_COPIES, width=6).pack(side="left")
        self.range_note = tk.StringVar()
        ttk.Label(copies_row, textvariable=self.range_note).pack(side="left", padx=(6, 0))
        ttk.Label(form, text="寄給").grid(row=4, column=0, sticky="w", pady=2)
        ttk.Entry(form, textvariable=self.buyer, width=FORM_WIDTH_CHARS).grid(row=4, column=1, sticky="ew", padx=(4, 0), pady=2)
        ttk.Label(form, text="寄給哪家公司會記在發票紀錄,掃條碼時查得到;先印一疊備用時可以空白。張數多於 1 時連號。",
                  foreground="#51606f", wraplength=SHORT_NOTE_WRAP, justify="left").grid(row=5, column=0, columnspan=2, sticky="w")

        ttk.Label(form, text="拖曳預覽上的字可以調整位置,點一格後方向鍵微調 0.5 公厘,按住 Shift 為 0.1 公厘。",
                  foreground="#51606f", wraplength=SHORT_NOTE_WRAP, justify="left").grid(row=6, column=0, columnspan=2, sticky="w", pady=(10, 0))
        self.move_all = tk.BooleanVar(value=False)
        ttk.Checkbutton(form, text="全部一起移動", variable=self.move_all, command=self.redraw).grid(
            row=7, column=0, columnspan=2, sticky="w", pady=(4, 0))
        layout_buttons = ttk.Frame(form)
        layout_buttons.grid(row=8, column=0, columnspan=2, sticky="w", pady=(4, 0))
        self.save_button = ttk.Button(layout_buttons, text="儲存位置", command=self.save_layout, state="disabled")
        self.save_button.pack(side="left")
        ttk.Button(layout_buttons, text="還原回郵版面", command=self._reset_layout).pack(side="left", padx=(6, 0))
        self.save_note = tk.StringVar()
        self.save_label = ttk.Label(form, textvariable=self.save_note, wraplength=SHORT_NOTE_WRAP, justify="left")
        self.save_label.grid(row=9, column=0, columnspan=2, sticky="nw", pady=(4, 0))

        lookup = ttk.LabelFrame(form, text="查回郵批號", padding=6)
        lookup.grid(row=10, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        self.lookup = tk.StringVar()
        entry = ttk.Entry(lookup, textvariable=self.lookup, width=14)
        entry.pack(side="top", anchor="w")
        entry.bind("<Return>", lambda _e: self.look_up())
        self.lookup_result = tk.StringVar(value="掃描信封上的條碼,或輸入號碼後按 Enter")
        ttk.Label(lookup, textvariable=self.lookup_result, wraplength=SHORT_NOTE_WRAP, justify="left").pack(
            side="top", anchor="w", pady=(4, 0))

        form.rowconfigure(11, weight=1)
        ttk.Label(form, text="印表機").grid(row=12, column=0, sticky="w")
        printers = win_print.list_printers()
        self.printer = tk.StringVar(value=self._default_printer(printers))
        printer_row = ttk.Frame(form)
        printer_row.grid(row=12, column=1, sticky="ew", padx=(4, 0))
        printer_box = ttk.Combobox(printer_row, textvariable=self.printer, values=printers, state="readonly", width=FORM_WIDTH_CHARS - 9)
        printer_box.pack(side="left", fill="x", expand=True)
        printer_box.bind("<<ComboboxSelected>>", lambda _e: self._remember_printer())
        ttk.Button(printer_row, text="紙張…", width=6, command=self.show_paper).pack(side="left", padx=(4, 0))
        ttk.Checkbutton(form, text="整張轉 180 度(信封反著進紙時)", variable=self.flip, command=self._remember_flip).grid(
            row=13, column=0, columnspan=2, sticky="w", pady=(4, 0))
        ttk.Button(form, text="列印回郵信封", style="Print.TButton", command=self.print_reply).grid(
            row=14, column=0, columnspan=2, sticky="ew", pady=(6, 0))

    # ------------------------------------------------------------ 印表機與紙張
    def _default_printer(self, printers):
        for key in (reply.PRINTER_SETTING, "envelope_printer"):
            if self.app.settings.get(key) in printers:
                return self.app.settings[key]
        if PREFERRED_PRINTER:       # 沒設定就不要讓空字串比中第一台印表機
            return next((name for name in printers if PREFERRED_PRINTER in name), win_print.default_printer())
        return win_print.default_printer()

    def _remember_printer(self):
        self.app.settings[reply.PRINTER_SETTING] = self.printer.get()
        self.app._save_settings()
        self.redraw()

    def _remember_flip(self):
        self.app.settings[reply.FLIP_SETTING] = self.flip.get()
        self.app._save_settings()

    def paper(self):
        """回郵信封固定用內建的信封 DL。"""
        return reply.PAPER_NUM

    def page_mm(self):
        """信封 DL 橫放時的 (寬, 高) 公厘。"""
        return reply.PAGE_MM

    def show_paper(self):
        """只檢查這台印表機給的信封 DL 是不是真的 220×110,不能換紙張。"""
        if not self.printer.get():
            messagebox.showerror("紙張", "請先選擇印表機", parent=self)
            return
        printer = self.printer.get()
        width, height = self.page_mm()
        paper_dialog.PaperDialog(self, printer, lambda: win_print.check_paper(printer, width, height, True, self.paper()),
                                 current=self.paper())

    # ------------------------------------------------------------ 回郵批號
    def used_batches(self):
        return [r["reply_batch"] for r in print_log.read_all(self.app._log_path())
                if r.get("kind") == KIND and r.get("status") == "sent" and r.get("reply_batch")]

    def suggest_batch(self, force=False):
        """填上下一個回郵批號。使用者自己打的號碼不蓋掉,除非按「下一號」。"""
        used = self.used_batches()
        nxt = reply.next_batch(used, reply.roc_year())
        if force or self.batch.get() in ("", self.auto["batch"]):
            self.batch.set(nxt)
            self.auto["batch"] = nxt
        mine = sorted(b for b in used if reply.valid_batch(b))
        if mine:
            self.batch_note.set(f"上次印到 {mine[-1]}")
        else:
            self.batch_note.set("第一次使用:請輸入下一個回郵批號,接著出貨資訊整理上最後一號")

    def on_show(self):
        """切到這個分頁時,帶入左邊正在處理的公司;使用者改過的欄位不動。"""
        sender = self.app.envelope_tab.data_vars["sender"].get()
        if sender in reply.RECIPIENT_TEL and self.recipient.get() == self.auto["recipient"]:
            self.recipient.set(sender)
            self.auto["recipient"] = sender
        buyer = self.app.buyer.get().strip()
        if self.buyer.get().strip() in ("", self.auto["buyer"]):
            self.buyer.set(buyer)
            self.auto["buyer"] = buyer
        self.suggest_batch()

    def look_up(self):
        """掃到或輸入的回郵批號是寄給誰的。"""
        batch = "".join(ch for ch in self.lookup.get() if ch.isdigit())
        self.lookup.set("")
        if not reply.valid_batch(batch):
            self.lookup_result.set("回郵批號是 7 碼數字")
            return
        found = [r for r in print_log.read_all(self.app._log_path())
                 if r.get("kind") == KIND and r.get("status") == "sent" and r.get("reply_batch") == batch]
        if not found:
            self.lookup_result.set(f"{batch}:本程式沒有印過這個號碼(可能是以前蓋章、手寫的)。可以到 ERP 收票輸入回郵批號查。")
            return
        lines = []
        for r in found:
            to = r.get("buyer") or "(沒有填寄給誰)"
            extra = f",ERP 發票 {r['erp_invoice']}" if r.get("erp_invoice") else ""
            lines.append(f"{batch}:{r.get('time', '')[:10]} 印,收件 {r.get('recipient', '')},寄給 {to}{extra}")
        self.lookup_result.set("\n".join(lines))

    # ------------------------------------------------------------ 預覽
    def _measure(self, font, size, text):
        return self.app._font(font, 100).measure(text) * size / 100

    def _values(self, batch=None):
        batch = self.batch.get().strip() if batch is None else batch
        return reply.values_for(self.recipient.get(), batch if reply.valid_batch(batch) else "")

    def redraw(self):
        canvas = self.canvas
        canvas.delete("all")
        width_mm, height_mm = self.page_mm()
        page_w, page_h = width_mm * core.MM, height_mm * core.MM
        s = self.scale = max(0.3, min((canvas.winfo_width() - 2 * MARGIN_PX) / page_w,
                                      (canvas.winfo_height() - 2 * MARGIN_PX) / page_h))
        ox, oy = self.origin
        canvas.create_rectangle(ox, oy, ox + page_w * s, oy + page_h * s, fill=COLOR_PAPER, outline="#6b7682")
        self.boxes = {}
        filled = self._values()
        for piece in reply.pieces_for(self.layout, filled, self._measure, samples=True):
            color = COLOR_TEXT if filled.get(piece["field"]) else COLOR_SAMPLE
            if piece["kind"] == "barcode":
                self._draw_barcode(piece, color)
            else:
                self._draw_text(piece, color)
        self._draw_boxes()
        self._show_save_state()

    def _grow_box(self, fid, area):
        old = self.boxes.get(fid)
        self.boxes[fid] = area if not old else (min(old[0], area[0]), min(old[1], area[1]), max(old[2], area[2]), max(old[3], area[3]))

    def _draw_text(self, piece, color):
        s, (ox, oy) = self.scale, self.origin
        font = self.app._font(piece["font"], max(6, round(piece["size"] * s)))
        ascent, width = font.metrics("ascent"), font.measure(piece["text"])
        x, y = ox + piece["x"] * s, oy + piece["y"] * s
        anchor, left = {"center": ("n", x - width / 2), "right": ("ne", x - width)}.get(piece["align"], ("nw", x))
        self.canvas.create_text(x, y - ascent, text=piece["text"], anchor=anchor, font=font, fill=color)
        self._grow_box(piece["field"], (left, y - ascent, left + width, y + font.metrics("descent")))

    def _draw_barcode(self, piece, color):
        s, (ox, oy) = self.scale, self.origin
        module = piece["module_mm"] * core.MM * s
        left = ox + piece["x"] * s - module * len(piece["modules"]) / 2
        top, bottom = oy + piece["y"] * s, oy + (piece["y"] + piece["h"]) * s
        for start, width in win_print.bar_runs(piece["modules"]):
            self.canvas.create_rectangle(left + start * module, top, left + (start + width) * module, bottom, fill=color, width=0)
        self._grow_box(piece["field"], (left, top, left + module * len(piece["modules"]), bottom))

    def _draw_boxes(self):
        pad = 2
        for fid, (x0, y0, x1, y1) in self.boxes.items():
            if fid == self.selected:
                self.canvas.create_rectangle(x0 - pad, y0 - pad, x1 + pad, y1 + pad, outline=COLOR_SELECTED, width=2)
            elif self.selected or self.move_all.get():
                self.canvas.create_rectangle(x0 - pad, y0 - pad, x1 + pad, y1 + pad, outline=COLOR_BOX, dash=(2, 3))

    # ------------------------------------------------------------ 拖曳與存檔
    def has_unsaved(self):
        return reply.layout_to_save(self.layout) != self.saved_layout

    def _show_save_state(self):
        unsaved = self.has_unsaved()
        self.just_saved = self.just_saved and not unsaved
        self.save_button.configure(state="normal" if unsaved else "disabled")
        self.save_label.configure(style="Warn.TLabel" if unsaved else "TLabel")
        self.save_note.set("位置改過了,按「儲存位置」才會記住" if unsaved else "位置已儲存" if self.just_saved else "")

    def save_layout(self):
        """把現在的位置存起來,下次開啟還是這樣。存不了時回傳 False。"""
        try:
            self.app._save_reply_layout(self.layout)
        except OSError as exc:
            messagebox.showerror("儲存位置", f"位置沒有存起來:\n{exc}", parent=self)
            return False
        self.saved_layout = reply.layout_to_save(self.layout)
        self.just_saved = True
        self._show_save_state()
        self.app.status.set("回郵信封位置已儲存")
        return True

    def _reset_layout(self):
        if messagebox.askokcancel("還原回郵版面", "把回郵信封的每一格都還原成原始位置?\n\n按「儲存位置」才會記住。", parent=self):
            self.layout = reply.default_layout()
            self.selected = None
            self.redraw()

    def _hit(self, x, y):
        hits = [fid for fid, (x0, y0, x1, y1) in self.boxes.items() if x0 <= x <= x1 and y0 <= y <= y1]
        return min(hits, key=lambda fid: (self.boxes[fid][2] - self.boxes[fid][0]) * (self.boxes[fid][3] - self.boxes[fid][1])) if hits else None

    def _on_press(self, event):
        self.canvas.focus_set()
        self.selected = self._hit(event.x, event.y)
        self.drag = (event.x, event.y) if self.selected else None
        self.redraw()

    def _on_motion(self, event):
        if self.drag and self.selected:
            self._move((event.x - self.drag[0]) / self.scale, (event.y - self.drag[1]) / self.scale)
            self.drag = (event.x, event.y)
            self.redraw()

    def _on_release(self, _event):
        self.drag = None

    def _move(self, dx, dy):
        width_mm, height_mm = self.page_mm()
        fields = self.layout["fields"]
        for fid in fields if self.move_all.get() else [self.selected]:
            fields[fid]["x"] = min(max(fields[fid]["x"] + dx, 0.0), width_mm * core.MM)
            fields[fid]["y"] = min(max(fields[fid]["y"] + dy, 0.0), height_mm * core.MM)

    def _nudge(self, dx, dy, step_mm):
        if self.selected:
            self._move(dx * step_mm * core.MM, dy * step_mm * core.MM)
            self.redraw()
        return "break"

    # ------------------------------------------------------------ 列印
    def print_reply(self, output=None):
        first, recipient, printer = self.batch.get().strip(), self.recipient.get(), self.printer.get()
        try:
            count = int(self.copies.get())
        except ValueError:
            count = 0
        errors, warnings = reply.problems(first, count, recipient, self.used_batches(), reply.roc_year())
        if not printer:
            errors.append("請選擇印表機")
        if errors:
            messagebox.showerror("無法列印回郵信封", "\n".join(errors), parent=self)
            return False
        run = reply.batch_run(first, count)
        buyer = self.buyer.get().strip()
        numbers = run[0] if count == 1 else f"{run[0]} ~ {run[-1]}(共 {count} 張)"
        lines = [f"收件:{envelope.SENDER_NAMES[recipient]}", f"回郵批號:{numbers}", f"寄給:{buyer or '(未填)'}", f"印表機:{printer}"]
        if self.flip.get():
            lines.append("整張轉 180 度")
        if warnings:
            lines += ["", "請注意:"] + warnings
        if not messagebox.askokcancel("確認列印回郵信封", "\n".join(lines), parent=self):
            return False
        width_mm, height_mm = self.page_mm()
        page_pt = (width_mm * core.MM, height_mm * core.MM)
        pages = [reply.print_items(reply.pieces_for(self.layout, self._values(b), self._measure), page_pt, self.flip.get())
                 for b in run]
        erp = self.app.erp_invoice["erp_invoice"] if self.app.erp_invoice and count == 1 else ""
        try:
            paper = win_print.print_pages(printer, pages, width_mm, height_mm, f"回郵信封 {numbers}", output,
                                          landscape=True, paper=self.paper())
        except win_print.PrintError as exc:
            for batch, items in zip(run, pages):
                self._log(batch, items, buyer, erp, error=str(exc))
            messagebox.showerror("列印失敗", str(exc), parent=self)
            return False
        for batch, items in zip(run, pages):
            self._log(batch, items, buyer, erp, paper=paper)
        self.suggest_batch(force=True)
        self.app.status.set(f"已送出回郵信封:{numbers}" + (f",寄給 {buyer}" if buyer else ""))
        return True

    def _log(self, batch, items, buyer, erp, paper=None, error=""):
        record = {"time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "kind": KIND, "status": "failed" if error else "sent",
                  "error": error, "printer": self.printer.get(), "paper_mm": [round(paper[0], 1), round(paper[1], 1)] if paper else None,
                  "page_mm": list(self.page_mm()), "items": items}
        record.update(reply.record_fields(batch, self.recipient.get(), buyer, erp))
        self.app._write_log(record)
