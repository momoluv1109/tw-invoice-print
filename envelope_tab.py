"""信封分頁:左邊是信封預覽,可以拖曳每一格;右邊是要印的內容。"""
import datetime
import tkinter as tk
from tkinter import messagebox, ttk

import envelope
import invoice_core as core
import organization as org
import paper_dialog
import win_print

UI_FONT = "Microsoft JhengHei UI"
MARGIN_PX = 12
NUDGE_MM, FINE_NUDGE_MM = 0.5, 0.1
COLOR_DESK, COLOR_PAPER = "#c9ced6", "#fdfcf8"
COLOR_TEXT, COLOR_SAMPLE, COLOR_GUIDE = "#111111", "#a4adb8", "#e8b9b4"
COLOR_BOX, COLOR_SELECTED = "#9db4d0", "#d1343e"
GUIDE_BOX_PT = (20.0, 26.0)     # 預覽上畫的郵遞區號方格,只是參考,不會印
GUIDE_FIELDS = ("zip1", "zip2")
GUIDE_DIGITS = 3
FORM_WIDTH_CHARS = 30
SHORT_NOTE_WRAP = 250
# 信封專用的印表機,在 organization.json 的 envelope_printer 填名稱的一部分就好。
# 發票機(點陣式)通常印不了信封,所以和發票分開記。
PREFERRED_PRINTER = org.value("envelope_printer")


class EnvelopeTab(ttk.Frame):
    def __init__(self, parent, app, layout_saved):
        super().__init__(parent, padding=(4, 6, 4, 4))
        self.app = app
        self.layout = envelope.merge_layout(layout_saved)
        self.saved_layout = envelope.layout_to_save(self.layout)    # 上次儲存的位置,比對有沒有改過
        self.just_saved = False
        self.selected = None
        self.drag = None
        self.boxes = {}
        self.scale = 1.0
        self.origin = (MARGIN_PX, MARGIN_PX)
        self.auto_date = ""
        self.filling = False
        self.data_vars = {key: tk.StringVar() for key in ("sender", "zip", "address", "tel", "to", "name")}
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

    def _build_form(self):
        form = ttk.Frame(self, padding=(8, 0, 0, 0))
        form.grid(row=0, column=1, sticky="ns")
        form.columnconfigure(1, weight=1)
        rows = (("name", "收件公司"), ("to", "收件人"), ("zip", "郵遞區號"), ("address", "地址"), ("tel", "電話"))
        ttk.Label(form, text="寄件公司").grid(row=0, column=0, sticky="w", pady=2)
        sender = ttk.Combobox(form, textvariable=self.data_vars["sender"], values=tuple(envelope.SENDER_NAMES),
                              state="readonly", width=FORM_WIDTH_CHARS - 2)
        sender.grid(row=0, column=1, sticky="ew", padx=(4, 0), pady=2)
        for row, (key, label) in enumerate(rows, 1):
            ttk.Label(form, text=label).grid(row=row, column=0, sticky="w", pady=2)
            ttk.Entry(form, textvariable=self.data_vars[key], width=FORM_WIDTH_CHARS).grid(row=row, column=1, sticky="ew", padx=(4, 0), pady=2)
        ttk.Label(form, text="內容物").grid(row=6, column=0, sticky="nw", pady=2)
        self.contents = tk.Text(form, width=FORM_WIDTH_CHARS, height=envelope.MAX_CONTENT_LINES, wrap="none", font=(UI_FONT, 10))
        self.contents.grid(row=6, column=1, sticky="ew", padx=(4, 0), pady=2)
        self.contents.bind("<<Modified>>", self._on_contents_changed)
        self.note = tk.StringVar()
        ttk.Label(form, textvariable=self.note, style="Warn.TLabel", wraplength=SHORT_NOTE_WRAP, justify="left").grid(
            row=7, column=0, columnspan=2, sticky="w", pady=(6, 0))

        ttk.Label(form, text="拖曳預覽上的字可以調整位置,點一格後方向鍵微調 0.5 公厘,按住 Shift 為 0.1 公厘。"
                             "紅框是參考,不會印。", foreground="#51606f", wraplength=SHORT_NOTE_WRAP, justify="left").grid(
            row=8, column=0, columnspan=2, sticky="w", pady=(10, 0))
        self.move_all = tk.BooleanVar(value=False)
        ttk.Checkbutton(form, text="全部一起移動", variable=self.move_all, command=self.redraw).grid(
            row=9, column=0, columnspan=2, sticky="w", pady=(4, 0))
        layout_buttons = ttk.Frame(form)
        layout_buttons.grid(row=10, column=0, columnspan=2, sticky="w", pady=(4, 0))
        self.save_button = ttk.Button(layout_buttons, text="儲存位置", command=self.save_layout, state="disabled")
        self.save_button.pack(side="left")
        ttk.Button(layout_buttons, text="還原信封版面", command=self._reset_layout).pack(side="left", padx=(6, 0))
        self.save_note = tk.StringVar()
        self.save_label = ttk.Label(form, textvariable=self.save_note, wraplength=SHORT_NOTE_WRAP, justify="left")
        self.save_label.grid(row=11, column=0, columnspan=2, sticky="nw", pady=(4, 0))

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
        ttk.Button(form, text="列印信封", style="Print.TButton", command=self.print_envelope).grid(
            row=13, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        for var in self.data_vars.values():
            var.trace_add("write", lambda *_: self._on_data_changed())

    def _default_printer(self, printers):
        wanted = self.app.settings.get("envelope_printer")
        if wanted in printers:
            return wanted
        if PREFERRED_PRINTER:       # 沒設定就不要讓空字串比中第一台印表機
            return next((name for name in printers if PREFERRED_PRINTER in name), win_print.default_printer())
        return win_print.default_printer()

    def _remember_printer(self):
        self.app.settings["envelope_printer"] = self.printer.get()
        self.app._save_settings()

    def paper(self):
        """信封要用的內建紙張代號(settings.json 的 envelope_paper),None 表示自訂大小。"""
        return envelope.paper_number(self.app.settings)

    def _page_args(self):
        return self.printer.get(), envelope.LONG_MM, envelope.SHORT_MM

    def show_paper(self):
        if not self.printer.get():
            messagebox.showerror("紙張", "請先選擇印表機", parent=self)
            return
        printer, long_mm, short_mm = self._page_args()

        def choose(number):
            self.app.settings[envelope.PAPER_SETTING] = number
            self.app._save_settings()

        paper_dialog.PaperDialog(self, printer, lambda: win_print.check_paper(printer, long_mm, short_mm, True, self.paper()),
                                 current=self.paper(), on_choose=choose, choose_text="信封用這個紙張")

    # ------------------------------------------------------------ 內容
    def data(self):
        data = {key: var.get() for key, var in self.data_vars.items()}
        data["contents"] = self.contents.get("1.0", "end").split("\n")
        return data

    def fill(self, data, note=""):
        """帶入一組資料。寄件公司是空的就留著原本選的。"""
        self.filling = True
        for key, var in self.data_vars.items():
            if key != "sender" or data.get(key):
                var.set(data.get(key, ""))
        if not self.data_vars["sender"].get() and envelope.SENDER_NAMES:
            self.data_vars["sender"].set(next(iter(envelope.SENDER_NAMES)))
        self.contents.delete("1.0", "end")
        self.contents.insert("1.0", "\n".join(data.get("contents", [])))
        self.contents.edit_modified(False)
        self.filling = False
        self.auto_date = self.app.envelope_date()
        self.note.set(note)
        self.redraw()

    def sync_date(self):
        """發票日期改了,內容物上程式填的日期跟著改。"""
        new = self.app.envelope_date()
        if new == self.auto_date or not self.auto_date:
            return
        lines = self.contents.get("1.0", "end-1c").split("\n")
        changed = envelope.replace_date(lines, self.auto_date, new)
        self.auto_date = new
        if changed != lines:
            self.filling = True
            self.contents.delete("1.0", "end")
            self.contents.insert("1.0", "\n".join(changed))
            self.contents.edit_modified(False)
            self.filling = False
            self.redraw()

    def _on_data_changed(self):
        if not self.filling:
            self.redraw()

    def _on_contents_changed(self, _event):
        if self.contents.edit_modified() and not self.filling:
            self.redraw()
        self.contents.edit_modified(False)

    # ------------------------------------------------------------ 預覽
    def _measure(self, font, size, text):
        return self.app._font(font, 100).measure(text) * size / 100

    def pieces(self, samples=False):
        return envelope.pieces_for(self.layout, envelope.values_for(self.data()), self._measure, samples)

    def redraw(self):
        canvas = self.canvas
        canvas.delete("all")
        s = self.scale = max(0.3, min((canvas.winfo_width() - 2 * MARGIN_PX) / envelope.WIDTH_PT,
                                      (canvas.winfo_height() - 2 * MARGIN_PX) / envelope.HEIGHT_PT))
        ox, oy = self.origin = (MARGIN_PX, MARGIN_PX)
        canvas.create_rectangle(ox, oy, ox + envelope.WIDTH_PT * s, oy + envelope.HEIGHT_PT * s, fill=COLOR_PAPER, outline="#6b7682")
        self._draw_guides()
        self.boxes = {}
        filled = envelope.values_for(self.data())
        for piece in self.pieces(samples=True):
            is_sample = not filled.get(piece["field"])
            self._draw_piece(piece, COLOR_SAMPLE if is_sample else COLOR_TEXT)
        self._draw_boxes()
        self._show_save_state()

    def has_unsaved(self):
        return envelope.layout_to_save(self.layout) != self.saved_layout

    def _show_save_state(self):
        unsaved = self.has_unsaved()
        self.just_saved = self.just_saved and not unsaved
        self.save_button.configure(state="normal" if unsaved else "disabled")
        self.save_label.configure(style="Warn.TLabel" if unsaved else "TLabel")
        self.save_note.set("位置改過了,按「儲存位置」才會記住" if unsaved else "位置已儲存" if self.just_saved else "")

    def save_layout(self):
        """把現在的位置存起來,下次開啟還是這樣。存不了時回傳 False。"""
        try:
            self.app._save_envelope_layout(self.layout)
        except OSError as exc:
            messagebox.showerror("儲存位置", f"位置沒有存起來:\n{exc}", parent=self)
            return False
        self.saved_layout = envelope.layout_to_save(self.layout)
        self.just_saved = True
        self._show_save_state()
        self.app.status.set("信封位置已儲存")
        return True

    def _draw_guides(self):
        """信封上預印的郵遞區號方格大概的位置。"""
        s, (ox, oy) = self.scale, self.origin
        box_w, box_h = GUIDE_BOX_PT
        for fid in GUIDE_FIELDS:
            field = self.layout["fields"][fid]
            for i in range(GUIDE_DIGITS):
                digit_w = self._measure(field["font"], field["size"], "0")
                left = field["x"] + i * field["pitch"] + digit_w / 2 - box_w / 2
                top = field["y"] - field["size"] * envelope.LATIN_MIDDLE - box_h / 2
                self.canvas.create_rectangle(ox + left * s, oy + top * s, ox + (left + box_w) * s, oy + (top + box_h) * s,
                                             outline=COLOR_GUIDE)

    def _draw_piece(self, piece, color):
        s, (ox, oy) = self.scale, self.origin
        font = self.app._font(piece["font"], max(6, round(piece["size"] * s)))
        ascent = font.metrics("ascent")
        u, v = ox + piece["u"] * s, oy + piece["v"] * s
        width = font.measure(piece["text"])
        if piece["upright"]:
            self.canvas.create_text(u, v - ascent, text=piece["text"], anchor="nw", font=font, fill=color)
            area = (u, v - ascent, u + width, v + font.metrics("descent"))
        else:
            # 順著直行躺著:轉 90 度,字頂朝右,基線在左邊
            self.canvas.create_text(u + ascent, v, text=piece["text"], anchor="nw", angle=-90, font=font, fill=color)
            area = (u - font.metrics("descent"), v, u + ascent, v + width)
        old = self.boxes.get(piece["field"])
        self.boxes[piece["field"]] = area if not old else (min(old[0], area[0]), min(old[1], area[1]), max(old[2], area[2]), max(old[3], area[3]))

    def _draw_boxes(self):
        pad = 2
        for fid, (x0, y0, x1, y1) in self.boxes.items():
            if fid == self.selected:
                self.canvas.create_rectangle(x0 - pad, y0 - pad, x1 + pad, y1 + pad, outline=COLOR_SELECTED, width=2)
            elif self.selected or self.move_all.get():
                self.canvas.create_rectangle(x0 - pad, y0 - pad, x1 + pad, y1 + pad, outline=COLOR_BOX, dash=(2, 3))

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
        fields = self.layout["fields"]
        for fid in fields if self.move_all.get() else [self.selected]:
            fields[fid]["x"] = min(max(fields[fid]["x"] + dx, 0.0), envelope.WIDTH_PT)
            fields[fid]["y"] = min(max(fields[fid]["y"] + dy, 0.0), envelope.HEIGHT_PT)

    def _nudge(self, dx, dy, step_mm):
        if self.selected:
            self._move(dx * step_mm * core.MM, dy * step_mm * core.MM)
            self.redraw()
        return "break"

    def _reset_layout(self):
        if messagebox.askokcancel("還原信封版面", "把信封的每一格都還原成原始位置?\n\n按「儲存位置」才會記住。", parent=self):
            self.layout = envelope.default_layout()
            self.selected = None
            self.redraw()

    # ------------------------------------------------------------ 列印
    def print_envelope(self, output=None):
        data = self.data()
        errors, warnings = envelope.problems(data)
        if not self.printer.get():
            errors.append("請選擇印表機")
        if errors:
            messagebox.showerror("無法列印信封", "\n".join(errors), parent=self)
            return False
        lines = [f"收件:{data['name'].strip()} {data['to'].strip()}".strip(), f"地址:{data['zip'].strip()} {data['address'].strip()}".strip(),
                 f"寄件:{envelope.SENDER_NAMES[data['sender']]}", f"印表機:{self.printer.get()}"]
        if warnings:
            lines += ["", "請注意:"] + warnings
        if not messagebox.askokcancel("確認列印信封", "\n".join(lines), parent=self):
            return False
        items = envelope.print_items(self.pieces())
        name = data["name"].strip()
        try:
            printer, long_mm, short_mm = self._page_args()
            paper = win_print.print_page(printer, items, long_mm, short_mm, f"信封 {name}", output,
                                         landscape=True, paper=self.paper())
        except win_print.PrintError as exc:
            self._log(data, items, error=str(exc))
            messagebox.showerror("列印失敗", str(exc), parent=self)
            return False
        self._log(data, items, paper=paper)
        self.app._after_envelope_print()
        self.app.status.set(f"已送出信封:{name}")
        return True

    def _log(self, data, items, paper=None, error=""):
        record = {"time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "kind": "envelope", "status": "failed" if error else "sent",
                  "error": error, "printer": self.printer.get(), "paper_mm": [round(paper[0], 1), round(paper[1], 1)] if paper else None,
                  "items": items}
        record.update(envelope.record_fields(data))
        self.app._write_log(record)
