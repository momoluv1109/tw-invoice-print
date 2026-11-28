"""「匯出 Word」視窗:存到記住的資料夾,確認檔名後匯出。

資料夾選一次就記住(settings.json 的 word_dir),之後每次直接用,要換再按「變更資料夾…」。
檔名照現有 Word 發票的習慣自動取:簡稱 + 發票日期,兩列以上加 (N行),例如 德澤20261005.doc、全泰20261021(3行).doc;
同名時在日期後面加 -2。只匯出一份時檔名可以改,例如在後面加上 (1000)。
"""
import os
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import word_export

COLOR_HINT, COLOR_BAD = "#51606f", "#b3261e"
LIST_ROWS = 8
WRAP_PX = 420


class ExportDialog(tk.Toplevel):
    """files:每一份建議的 (檔名, 副檔名),例如 [("德澤20261005", ".doc")]。
    folder:記住的資料夾,還沒設定時是空字串。on_folder(資料夾):換資料夾時呼叫,用來記住。
    start_dir:還沒設定資料夾時,選資料夾的視窗從哪裡開始。
    按「匯出」後 self.result 是每一份的完整路徑;取消時是 None。"""

    def __init__(self, parent, files, folder, on_folder, start_dir=""):
        super().__init__(parent)
        self.title("匯出 Word")
        self.transient(parent)
        self.resizable(False, False)
        self.files, self.on_folder, self.start_dir = list(files), on_folder, start_dir
        self.folder = folder
        self.result = None
        self.single = len(self.files) == 1
        self.suggested = ""
        body = ttk.Frame(self, padding=12)
        body.pack(fill="both", expand=True)
        body.columnconfigure(1, weight=1)

        ttk.Label(body, text="存到").grid(row=0, column=0, sticky="nw")
        self.folder_text = tk.StringVar()
        ttk.Label(body, textvariable=self.folder_text, wraplength=WRAP_PX - 120, justify="left").grid(
            row=0, column=1, sticky="w", padx=6)
        ttk.Button(body, text="變更資料夾…", command=self.choose_folder).grid(row=0, column=2, sticky="ne")
        self.folder_note = tk.StringVar()
        self.folder_label = ttk.Label(body, textvariable=self.folder_note, wraplength=WRAP_PX, justify="left")
        self.folder_label.grid(row=1, column=1, columnspan=2, sticky="w", padx=6, pady=(2, 10))

        ttk.Label(body, text="檔名").grid(row=2, column=0, sticky="nw", pady=(2, 0))
        self.name = tk.StringVar()
        if self.single:
            row = ttk.Frame(body)
            row.grid(row=2, column=1, columnspan=2, sticky="ew", padx=6)
            self.entry = ttk.Entry(row, textvariable=self.name, width=42)
            self.entry.pack(side="left", fill="x", expand=True)
            ttk.Label(row, text=self.files[0][1]).pack(side="left", padx=(2, 0))
        else:
            self.listbox = tk.Listbox(body, height=min(LIST_ROWS, len(self.files)), width=46, activestyle="none")
            self.listbox.grid(row=2, column=1, columnspan=2, sticky="ew", padx=6)
        self.name_note = tk.StringVar()
        self.name_label = ttk.Label(body, textvariable=self.name_note, wraplength=WRAP_PX, justify="left")
        self.name_label.grid(row=3, column=1, columnspan=2, sticky="w", padx=6, pady=(2, 0))

        buttons = ttk.Frame(body)
        buttons.grid(row=4, column=0, columnspan=3, sticky="e", pady=(12, 0))
        self.export_button = ttk.Button(buttons, text="匯出", command=self.export, default="active")
        self.export_button.pack(side="left")
        ttk.Button(buttons, text="取消", command=self.destroy).pack(side="left", padx=(6, 0))
        self.bind("<Return>", lambda _e: self.export())
        self.bind("<Escape>", lambda _e: self.destroy())
        self.name.trace_add("write", lambda *_: self._check())

        self._show_folder()
        if self.single:
            self.entry.focus_set()
            self.entry.icursor("end")
        self.grab_set()
        if not self.folder:
            self.after(150, self.choose_folder)      # 第一次用:直接請你選資料夾

    # ------------------------------------------------------------ 資料夾
    def folder_ok(self):
        return bool(self.folder) and os.path.isdir(self.folder)

    def choose_folder(self):
        start = self.folder if self.folder_ok() else self.start_dir
        chosen = filedialog.askdirectory(parent=self, title="選擇存放 Word 發票的資料夾(會記住)", initialdir=start or None)
        if not chosen:
            return
        self.folder = os.path.normpath(chosen)
        self.on_folder(self.folder)
        self._show_folder()

    def _show_folder(self):
        self.folder_text.set(self.folder or "(還沒設定)")
        if not self.folder:
            note, bad = "請按「變更資料夾…」選一個資料夾,之後每次都存在那裡。", True
        elif not os.path.isdir(self.folder):
            note, bad = "找不到這個資料夾(網路磁碟沒接上?)。接上後再匯出,或按「變更資料夾…」換一個。", True
        else:
            note, bad = "每次都存在這裡,要換按「變更資料夾…」。", False
        self.folder_note.set(note)
        self.folder_label.configure(foreground=COLOR_BAD if bad else COLOR_HINT)
        self._suggest()

    # ------------------------------------------------------------ 檔名
    def _suggest(self):
        """依資料夾裡現有的檔案重新取不重複的檔名;單份時你改過的檔名不動。"""
        names = word_export.unique_names(self.folder if self.folder_ok() else "", self.files)
        if self.single:
            if self.name.get() in ("", self.suggested):
                self.suggested = names[0][0]
                self.name.set(self.suggested)
        else:
            self.listbox.delete(0, "end")
            for stem, ext in names:
                self.listbox.insert("end", stem + ext)
            self.names = names
        self._check()

    def _name_problem(self):
        stem = self.name.get().strip()
        if not stem:
            return "請輸入檔名"
        if word_export.clean_file_name(stem) != stem:
            return '檔名不能有 \\ / : * ? " < > | 這些字元'
        return ""

    def _target(self):
        return os.path.join(self.folder, self.name.get().strip() + self.files[0][1])

    def _check(self):
        problem = self._name_problem() if self.single else ""
        if self.single:
            if problem:
                note, bad = problem, True
            elif self.folder_ok() and os.path.exists(self._target()):
                note, bad = "資料夾裡已經有這個檔名,按「匯出」會先問要不要取代。", True
            else:
                note, bad = "依「簡稱+發票日期」自動取名,兩列以上加 (N行);可以直接改,例如在後面加 (1000)。", False
        else:
            note, bad = f"共 {len(self.files)} 份,依「簡稱+發票日期」自動取名,同名的在日期後加 -2。", False
        self.name_note.set(note)
        self.name_label.configure(foreground=COLOR_BAD if bad else COLOR_HINT)
        self.export_button.configure(state="normal" if self.folder_ok() and not problem else "disabled")

    # ------------------------------------------------------------ 匯出
    def export(self):
        if str(self.export_button["state"]) == "disabled":
            return
        if self.single:
            path = self._target()
            if os.path.exists(path) and not messagebox.askyesno(
                    "匯出 Word", f"{os.path.basename(path)} 已經有了,要取代它嗎?", icon="warning", default="no", parent=self):
                return
            self.result = [path]
        else:
            self.result = [os.path.join(self.folder, stem + ext) for stem, ext in word_export.unique_names(self.folder, self.files)]
        self.destroy()
