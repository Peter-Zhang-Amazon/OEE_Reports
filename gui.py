"""CP-2 Weekly Report Builder: desktop window around report_core.build_report.

Pick this week's AlarmHistory and Dive Deep exports, optionally last week's pair,
and press Build. The HTML report is saved next to this week's alarm file.
"""
import os
import subprocess
import sys
import threading
import traceback
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from report_core import build_report

FILETYPES = [("Excel or CSV", "*.xlsx *.xlsm *.csv"), ("All files", "*.*")]


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("CP-2 Weekly Report Builder")
        self.resizable(False, False)
        self.last_dir = os.path.expanduser("~")
        self.out_path = None

        self.cur_alarm = tk.StringVar()
        self.cur_dive = tk.StringVar()
        self.compare = tk.BooleanVar(value=True)
        self.prev_alarm = tk.StringVar()
        self.prev_dive = tk.StringVar()

        pad = {"padx": 8, "pady": 4}
        frm = ttk.Frame(self, padding=12)
        frm.grid()

        cur = ttk.LabelFrame(frm, text="This week", padding=8)
        cur.grid(row=0, column=0, sticky="ew", **pad)
        self._file_row(cur, 0, "AlarmHistory export:", self.cur_alarm)
        self._file_row(cur, 1, "OEE Dive Deep export:", self.cur_dive)

        ttk.Checkbutton(frm, text="Compare against another week (adds pages 5 and 6)",
                        variable=self.compare, command=self._toggle).grid(row=1, column=0, sticky="w", **pad)

        self.prev_box = ttk.LabelFrame(frm, text="Week to compare against", padding=8)
        self.prev_box.grid(row=2, column=0, sticky="ew", **pad)
        self.prev_widgets = (self._file_row(self.prev_box, 0, "AlarmHistory export:", self.prev_alarm)
                             + self._file_row(self.prev_box, 1, "OEE Dive Deep export:", self.prev_dive))

        btns = ttk.Frame(frm)
        btns.grid(row=3, column=0, sticky="ew", **pad)
        self.build_btn = ttk.Button(btns, text="Build report", command=self._build)
        self.build_btn.pack(side="left")
        self.open_btn = ttk.Button(btns, text="Open report", command=self._open_report, state="disabled")
        self.open_btn.pack(side="left", padx=6)
        self.folder_btn = ttk.Button(btns, text="Open folder", command=self._open_folder, state="disabled")
        self.folder_btn.pack(side="left")
        self.bar = ttk.Progressbar(btns, mode="indeterminate", length=160)
        self.bar.pack(side="right")

        self.log = tk.Text(frm, width=86, height=9, state="disabled", font=("Consolas", 9))
        self.log.grid(row=4, column=0, **pad)
        self._say("Pick the files, then press Build report.\n"
                  "The report is saved in the same folder as this week's AlarmHistory file.")

    # ------------------------------------------------------------------ widgets
    def _file_row(self, parent, row, label, var):
        lab = ttk.Label(parent, text=label, width=22)
        lab.grid(row=row, column=0, sticky="w")
        ent = ttk.Entry(parent, textvariable=var, width=62)
        ent.grid(row=row, column=1, padx=4, pady=2)
        btn = ttk.Button(parent, text="Browse...", command=lambda: self._pick(var))
        btn.grid(row=row, column=2)
        return [lab, ent, btn]

    def _pick(self, var):
        path = filedialog.askopenfilename(initialdir=self.last_dir, filetypes=FILETYPES)
        if path:
            var.set(path)
            self.last_dir = os.path.dirname(path)

    def _toggle(self):
        state = "normal" if self.compare.get() else "disabled"
        for w in self.prev_widgets:
            w.configure(state=state)

    def _say(self, msg):
        self.log.configure(state="normal")
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    # ------------------------------------------------------------------ actions
    def _build(self):
        files = [self.cur_alarm.get().strip(), self.cur_dive.get().strip()]
        if self.compare.get():
            files += [self.prev_alarm.get().strip(), self.prev_dive.get().strip()]
        missing = [f for f in files if not f or not os.path.isfile(f)]
        if missing:
            messagebox.showwarning("Missing file", "Please pick every file (or untick the compare box).")
            return
        self.build_btn.configure(state="disabled")
        self.open_btn.configure(state="disabled")
        self.folder_btn.configure(state="disabled")
        self.bar.start(12)
        threading.Thread(target=self._worker, args=(files,), daemon=True).start()

    def _worker(self, files):
        log = lambda m: self.after(0, self._say, m)
        try:
            out = build_report(*files, log=log)
            self.after(0, self._done, out, None)
        except Exception as exc:  # show the error to the user instead of crashing
            log(traceback.format_exc())
            self.after(0, self._done, None, exc)

    def _done(self, out, exc):
        self.bar.stop()
        self.build_btn.configure(state="normal")
        if exc:
            messagebox.showerror("Could not build report", str(exc))
            return
        self.out_path = out
        self.open_btn.configure(state="normal")
        self.folder_btn.configure(state="normal")
        if messagebox.askyesno("Report ready", f"Saved:\n{out}\n\nOpen it now?"):
            self._open_report()

    def _open_report(self):
        if self.out_path:
            _open(self.out_path)

    def _open_folder(self):
        if self.out_path:
            _open(os.path.dirname(self.out_path))


def _open(path):
    if sys.platform.startswith("win"):
        os.startfile(path)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


if __name__ == "__main__":
    App().mainloop()
