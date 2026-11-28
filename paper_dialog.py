"""「紙張…」視窗:列出印表機驅動程式內建的紙張,並檢查目前的設定實際會用到多大的紙(不會列印)。

驅動程式不接受某個紙張大小時常常不出聲,直接換成 A4;這個視窗讓人不用浪費信封就看得出來。
"""
import tkinter as tk
from tkinter import ttk

import win_print

UI_FONT = "Microsoft JhengHei UI"
COLOR_OK, COLOR_BAD = "#1e7a46", "#b3261e"


def describe_check(check):
    """執行 check() 並回傳 (說明文字, 是否正常)。check 回傳 (要求的, 實際的) 公厘。"""
    try:
        requested, actual = check()
    except win_print.PrintError as exc:
        return str(exc), False
    text = f"目前設定要求 {requested[0]:.1f}×{requested[1]:.1f} 公厘,印表機實際會用 {actual[0]:.1f}×{actual[1]:.1f} 公厘"
    if win_print._differs(requested, actual):
        return text + "。尺寸不符,列印會被擋下。", False
    return text + "。正常。", True


class PaperDialog(tk.Toplevel):
    """printer:印表機名稱。check():依目前設定回傳 (要求的, 實際的)。
    current:目前使用的內建紙張代號(None 表示自訂大小)。on_choose(代號):有給才會出現「使用這個紙張」按鈕。"""

    def __init__(self, parent, printer, check, current=None, on_choose=None, choose_text="使用這個紙張"):
        super().__init__(parent)
        self.title(f"紙張 - {printer}")
        self.transient(parent)
        self.printer, self.check, self.current, self.on_choose = printer, check, current, on_choose
        body = ttk.Frame(self, padding=10)
        body.pack(fill="both", expand=True)

        self.status = tk.StringVar()
        self.status_label = ttk.Label(body, textvariable=self.status, wraplength=460, justify="left")
        self.status_label.pack(anchor="w", fill="x")
        self.current_text = tk.StringVar()
        ttk.Label(body, textvariable=self.current_text, foreground="#51606f").pack(anchor="w", pady=(4, 6))

        frame = ttk.Frame(body)
        frame.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(frame, columns=("number", "size", "name"), show="headings", height=14, selectmode="browse")
        for col, text, width, anchor in (("number", "代號", 60, "e"), ("size", "寬 × 長(公厘,直放)", 160, "center"),
                                         ("name", "名稱", 240, "w")):
            self.tree.heading(col, text=text)
            self.tree.column(col, width=width, anchor=anchor, stretch=col == "name")
        scroll = ttk.Scrollbar(frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        buttons = ttk.Frame(body)
        buttons.pack(fill="x", pady=(8, 0))
        if on_choose:
            self.choose_button = ttk.Button(buttons, text=choose_text, command=self._choose, state="disabled")
            self.choose_button.pack(side="left")
            self.tree.bind("<<TreeviewSelect>>", lambda _e: self.choose_button.configure(
                state="normal" if self.tree.selection() else "disabled"))
        ttk.Button(buttons, text="關閉", command=self.destroy).pack(side="right")
        self.bind("<Escape>", lambda _e: self.destroy())

        self._fill()
        self._refresh_status()

    def _fill(self):
        try:
            sizes = win_print.paper_sizes(self.printer)
        except win_print.PrintError as exc:
            self.tree.insert("", "end", values=("", "", str(exc)))
            return
        for number, name, (width, length) in sizes:
            iid = self.tree.insert("", "end", values=(number, f"{width:.1f} × {length:.1f}", name))
            if number == self.current:
                self.tree.selection_set(iid)
                self.tree.see(iid)

    def _refresh_status(self):
        self.current_text.set("目前使用:" + ("自訂大小" if self.current is None else f"內建紙張代號 {self.current}"))
        self.configure(cursor="watch")
        self.update_idletasks()
        text, ok = describe_check(self.check)
        self.configure(cursor="")
        self.status.set(text)
        self.status_label.configure(foreground=COLOR_OK if ok else COLOR_BAD)

    def _choose(self):
        selection = self.tree.selection()
        number = self.tree.item(selection[0], "values")[0] if selection else ""
        if number == "":
            return
        self.current = int(number)
        self.on_choose(self.current)
        self._refresh_status()
