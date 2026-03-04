"""
DramaBox Downloader — Dark UI
Run:  python main.py
"""

import io
import os
import queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from urllib.request import urlopen

from dramabox import downloader

try:
    from PIL import Image, ImageTk
    HAS_PIL = True
except ImportError:
    HAS_PIL = False


# ── Colour palette ────────────────────────────────────────────────────────────

C = {
    "bg":       "#08081a",
    "bg2":      "#0d0d22",
    "sidebar":  "#06060f",
    "panel":    "#10102a",
    "header":   "#0a0a1e",
    "entry":    "#16163a",
    "border":   "#1c1c42",
    "border2":  "#28285a",
    "accent":   "#6d28d9",
    "accent_h": "#7c3aed",
    "accent_d": "#3b0764",
    "green":    "#059669",
    "green_h":  "#10b981",
    "red":      "#dc2626",
    "red_h":    "#ef4444",
    "yellow":   "#ca8a04",
    "fg":       "#e2e8f0",
    "fg2":      "#94a3b8",
    "fg3":      "#475569",
    "sel":      "#2e1065",
    "log_bg":   "#060614",
    "log_fg":   "#4ade80",
    "log_err":  "#f87171",
    "log_warn": "#fbbf24",
    "log_info": "#60a5fa",
}

CHECK_ON  = "☑"
CHECK_OFF = "☐"
ICON_FREE   = "✦"
ICON_LOCKED = "⊘"

_PROJECT_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)


# ── Thread-safe stdout relay ──────────────────────────────────────────────────

class _Writer(io.TextIOBase):
    def __init__(self, q):
        self._q = q
    def write(self, text):
        if text:
            self._q.put(("log", text))
        return len(text)
    def flush(self):
        pass


# ── Helpers ───────────────────────────────────────────────────────────────────

def _fmt_dur(ms):
    if not ms:
        return "—"
    s = ms // 1000
    m, s = divmod(s, 60)
    return f"{m}:{s:02d}"


def _slug_title(url):
    import re
    m = re.search(r"/(?:movie|ep)/\d+[_-]([^/?#]+)", url)
    if m:
        return m.group(1).replace("-", " ").replace("_", " ").title()
    return "Drama"


def _btn(parent, text, command, bg, fg="white", hover=None, **kw):
    b = tk.Button(
        parent, text=text, command=command,
        bg=bg, fg=fg, activebackground=hover or bg, activeforeground=fg,
        relief="flat", bd=0, cursor="hand2", **kw,
    )
    if hover:
        b.bind("<Enter>", lambda _: b.configure(bg=hover))
        b.bind("<Leave>", lambda _: b.configure(bg=bg))
    return b



# ── Application ───────────────────────────────────────────────────────────────

class App(tk.Tk):

    _URL_HINT = "Paste a DramaBox drama page or episode URL…"
    VERSION   = "2.0"

    def __init__(self):
        super().__init__()
        self.title("GoodShort DL")
        self.configure(bg=C["bg"])
        self.minsize(980, 680)
        self.resizable(True, True)

        self._q           = queue.Queue()
        self._thread      = None
        self._cancel_flag = threading.Event()
        self._episodes    = []

        self._apply_style()
        self._build_ui()
        self._poll_queue()
        self._init_cookies()

    # ── ttk dark style ────────────────────────────────────────────────────────

    def _apply_style(self):
        s = ttk.Style(self)
        s.theme_use("clam")
        s.configure(".",
            background=C["panel"], foreground=C["fg"],
            fieldbackground=C["entry"], troughcolor=C["bg"],
            selectbackground=C["sel"], selectforeground=C["fg"],
            insertcolor=C["fg"], font=("Segoe UI", 9),
        )
        s.configure("TFrame",  background=C["bg2"])
        s.configure("TLabel",  background=C["bg2"], foreground=C["fg"])
        s.configure("TScrollbar",
            background=C["panel"], troughcolor=C["bg"],
            bordercolor=C["bg"], arrowcolor=C["fg3"],
        )
        s.configure("TProgressbar",
            troughcolor=C["border2"], background=C["accent"],
            bordercolor=C["bg"], lightcolor=C["accent"], darkcolor=C["accent"],
            thickness=8,
        )
        s.configure("Treeview",
            background=C["panel"], foreground=C["fg"],
            fieldbackground=C["panel"], bordercolor=C["border"],
            rowheight=34, font=("Segoe UI", 9),
        )
        s.configure("Treeview.Heading",
            background=C["header"], foreground=C["fg2"],
            bordercolor=C["border2"], font=("Segoe UI", 8, "bold"),
        )
        s.map("Treeview",
            background=[("selected", C["sel"])],
            foreground=[("selected", C["fg"])],
        )

    # ── UI layout ─────────────────────────────────────────────────────────────

    def _build_ui(self):
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)
        self._build_sidebar()
        self._build_main()

    # ── Sidebar ───────────────────────────────────────────────────────────────

    def _build_sidebar(self):
        sb = tk.Frame(self, bg=C["sidebar"], width=240)
        sb.grid(row=0, column=0, sticky="nsew")
        sb.grid_propagate(False)
        sb.columnconfigure(0, weight=1)
        row = 0

        # App header
        hdr = tk.Frame(sb, bg=C["header"], pady=18)
        hdr.grid(row=row, column=0, sticky="ew"); row += 1
        tk.Label(hdr, text="GoodShort DL",
                 bg=C["header"], fg=C["accent"],
                 font=("Segoe UI", 15, "bold")).pack()
        tk.Label(hdr, text=f"DramaBox Downloader  v{self.VERSION}",
                 bg=C["header"], fg=C["fg3"],
                 font=("Segoe UI", 7)).pack(pady=(2, 0))

        # Poster
        pf = tk.Frame(sb, bg=C["sidebar"])
        pf.grid(row=row, column=0, padx=20, pady=16); row += 1
        self._poster_frame = tk.Frame(pf, bg=C["border2"], width=200, height=248)
        self._poster_frame.pack()
        self._poster_frame.pack_propagate(False)
        self._poster_lbl = tk.Label(
            self._poster_frame, text="No Poster\nLoaded",
            bg=C["border"], fg=C["fg3"], font=("Segoe UI", 8), justify="center",
        )
        self._poster_lbl.place(relx=0.5, rely=0.5, anchor="center")

        # Drama title
        self._name_var = tk.StringVar(value="No drama loaded")
        tk.Label(sb, textvariable=self._name_var,
                 bg=C["sidebar"], fg=C["fg"],
                 font=("Segoe UI", 9, "bold"),
                 wraplength=208, justify="center",
                 ).grid(row=row, column=0, padx=14, pady=(0, 8)); row += 1

        # Stat cards — Episodes / Selected
        cnt = tk.Frame(sb, bg=C["sidebar"])
        cnt.grid(row=row, column=0, pady=4); row += 1
        self._ep_var  = tk.StringVar(value="0")
        self._sel_var = tk.StringVar(value="0")
        for col, (var, lbl, color) in enumerate([
            (self._ep_var,  "Episodes", C["fg2"]),
            (self._sel_var, "Selected", C["accent_h"]),
        ]):
            card = tk.Frame(cnt, bg=C["panel"], padx=20, pady=10)
            card.grid(row=0, column=col, padx=5)
            tk.Label(card, textvariable=var, bg=C["panel"], fg=color,
                     font=("Segoe UI", 20, "bold")).pack()
            tk.Label(card, text=lbl, bg=C["panel"], fg=C["fg3"],
                     font=("Segoe UI", 7)).pack()

        self._hsep(sb, row); row += 1

        # Save folder
        tk.Label(sb, text="SAVE FOLDER", bg=C["sidebar"], fg=C["fg3"],
                 font=("Segoe UI", 7, "bold"),
                 ).grid(row=row, column=0, sticky="w", padx=18, pady=(10, 2)); row += 1
        self._folder_var = tk.StringVar(value=os.path.join(_PROJECT_ROOT, "downloads"))
        _btn(sb, "  Change Folder", self._browse_folder,
             C["panel"], C["fg2"], C["border2"],
             font=("Segoe UI", 8), pady=8,
             ).grid(row=row, column=0, sticky="ew", padx=14, pady=(0, 2)); row += 1
        tk.Label(sb, textvariable=self._folder_var,
                 bg=C["sidebar"], fg=C["fg3"],
                 font=("Segoe UI", 7), wraplength=208, justify="left",
                 ).grid(row=row, column=0, padx=16, pady=(0, 4)); row += 1

        # Cookies
        _btn(sb, "  Load cookies.txt", self._browse_cookies,
             C["panel"], C["fg2"], C["border2"],
             font=("Segoe UI", 8), pady=8,
             ).grid(row=row, column=0, sticky="ew", padx=14, pady=2); row += 1
        self._cookie_var = tk.StringVar()
        self._cookie_lbl = tk.Label(
            sb, textvariable=self._cookie_var,
            bg=C["sidebar"], fg=C["fg3"],
            font=("Segoe UI", 7), wraplength=208, justify="left",
        )
        self._cookie_lbl.grid(row=row, column=0, padx=16, pady=(0, 4)); row += 1

        self._hsep(sb, row); row += 1

        # Action buttons
        tk.Label(sb, text="ACTIONS", bg=C["sidebar"], fg=C["fg3"],
                 font=("Segoe UI", 7, "bold"),
                 ).grid(row=row, column=0, sticky="w", padx=18, pady=(10, 2)); row += 1

        self._dl_btn = _btn(sb, "  Download Selected", self._start_download,
                            C["green"], "white", C["green_h"],
                            font=("Segoe UI", 9, "bold"), pady=10)
        self._dl_btn.grid(row=row, column=0, sticky="ew", padx=14, pady=3); row += 1

        self._cancel_btn = tk.Button(
            sb, text="  Cancel", command=self._cancel,
            bg=C["red"], fg="white", activebackground=C["red_h"],
            activeforeground="white", relief="flat", bd=0, cursor="hand2",
            font=("Segoe UI", 9), pady=9, state="disabled",
        )
        self._cancel_btn.grid(row=row, column=0, sticky="ew", padx=14, pady=3); row += 1

        # Status label (bottom)
        self._status_var = tk.StringVar()
        tk.Label(sb, textvariable=self._status_var,
                 bg=C["sidebar"], fg=C["fg3"],
                 font=("Segoe UI", 7), wraplength=208, justify="left",
                 ).grid(row=row, column=0, padx=14, pady=10, sticky="sw")
        sb.rowconfigure(row, weight=1)

    def _hsep(self, parent, row):
        tk.Frame(parent, bg=C["border2"], height=1).grid(
            row=row, column=0, sticky="ew", pady=5)

    # ── Main panel ────────────────────────────────────────────────────────────

    def _build_main(self):
        main = tk.Frame(self, bg=C["bg2"])
        main.grid(row=0, column=1, sticky="nsew")
        main.columnconfigure(0, weight=1)
        main.rowconfigure(1, weight=1)

        self._build_urlbar(main)
        self._build_eplist(main)
        self._build_bottom(main)

    def _build_urlbar(self, parent):
        bar = tk.Frame(parent, bg=C["header"])
        bar.grid(row=0, column=0, sticky="ew")
        bar.columnconfigure(1, weight=1)

        tk.Label(bar, text="URL", bg=C["header"], fg=C["fg3"],
                 font=("Segoe UI", 8, "bold"),
                 ).grid(row=0, column=0, padx=(16, 8), pady=14)

        self._url_var = tk.StringVar()
        self._url_entry = tk.Entry(
            bar, textvariable=self._url_var,
            bg=C["entry"], fg=C["fg3"], insertbackground=C["fg"],
            relief="flat", bd=0, font=("Segoe UI", 10),
            highlightthickness=1,
            highlightcolor=C["accent_h"], highlightbackground=C["border"],
        )
        self._url_entry.grid(row=0, column=1, sticky="ew", padx=4, ipady=9)
        self._url_entry.insert(0, self._URL_HINT)
        self._url_entry.bind("<FocusIn>",  self._url_in)
        self._url_entry.bind("<FocusOut>", self._url_out)
        self._url_entry.bind("<Return>",   lambda _: self._fetch())

        self._fetch_btn = _btn(
            bar, "  Fetch", self._fetch,
            C["accent"], "white", C["accent_h"],
            font=("Segoe UI", 9, "bold"), padx=22, pady=9,
        )
        self._fetch_btn.grid(row=0, column=2, padx=(6, 16))

    def _build_eplist(self, parent):
        frame = tk.Frame(parent, bg=C["bg2"])
        frame.grid(row=1, column=0, sticky="nsew")
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(1, weight=1)

        # Toolbar
        toolbar = tk.Frame(frame, bg=C["panel"], pady=9)
        toolbar.grid(row=0, column=0, sticky="ew")
        tk.Label(toolbar, text="Episode List",
                 bg=C["panel"], fg=C["fg"],
                 font=("Segoe UI", 10, "bold")).pack(side="left", padx=16)

        for txt, cmd in [("Select All", self._sel_all),
                         ("Deselect All", self._desel_all),
                         ("Free Only", self._sel_free_only)]:
            b = tk.Button(toolbar, text=txt,
                          bg=C["panel"], fg=C["fg3"],
                          activebackground=C["panel"], activeforeground=C["accent_h"],
                          relief="flat", bd=0, font=("Segoe UI", 8), cursor="hand2",
                          command=cmd)
            b.bind("<Enter>", lambda e, w=b: w.configure(fg=C["accent_h"]))
            b.bind("<Leave>", lambda e, w=b: w.configure(fg=C["fg3"]))
            b.pack(side="left", padx=3)

        # Treeview
        tv_frame = tk.Frame(frame, bg=C["bg"])
        tv_frame.grid(row=1, column=0, sticky="nsew")
        tv_frame.columnconfigure(0, weight=1)
        tv_frame.rowconfigure(0, weight=1)

        cols = ("chk", "num", "name", "status", "dur")
        self._tree = ttk.Treeview(tv_frame, columns=cols, show="headings",
                                   selectmode="none")
        self._tree.heading("chk",    text="")
        self._tree.heading("num",    text="#")
        self._tree.heading("name",   text="Episode Name")
        self._tree.heading("status", text="Status")
        self._tree.heading("dur",    text="Duration")
        self._tree.column("chk",    width=40,  minwidth=40,  stretch=False, anchor="center")
        self._tree.column("num",    width=54,  minwidth=54,  stretch=False, anchor="center")
        self._tree.column("name",   width=380, minwidth=200, stretch=True)
        self._tree.column("status", width=120, minwidth=90,  stretch=False, anchor="center")
        self._tree.column("dur",    width=84,  minwidth=60,  stretch=False, anchor="center")

        vsb = ttk.Scrollbar(tv_frame, orient="vertical", command=self._tree.yview)
        self._tree.configure(yscrollcommand=vsb.set)
        self._tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")

        self._tree.tag_configure("free",   foreground=C["fg"])
        self._tree.tag_configure("locked", foreground=C["fg3"])

        self._tree.bind("<Button-1>", self._tree_click)

        self._ph = tk.Label(tv_frame,
                            text="Paste a URL above and click Fetch",
                            bg=C["panel"], fg=C["fg3"],
                            font=("Segoe UI", 11))
        self._ph.place(relx=0.5, rely=0.5, anchor="center")

    def _build_bottom(self, parent):
        bot = tk.Frame(parent, bg=C["bg"])
        bot.grid(row=2, column=0, sticky="ew")
        bot.columnconfigure(0, weight=1)

        # Progress row
        pr = tk.Frame(bot, bg=C["bg"])
        pr.grid(row=0, column=0, sticky="ew", padx=16, pady=(12, 4))
        pr.columnconfigure(1, weight=1)

        self._pct_var = tk.StringVar(value="0%")
        tk.Label(pr, textvariable=self._pct_var,
                 bg=C["bg"], fg=C["accent_h"],
                 font=("Segoe UI", 8, "bold"), width=5,
                 ).grid(row=0, column=0, padx=(0, 8))

        self._prog_var = tk.DoubleVar(value=0)
        ttk.Progressbar(pr, variable=self._prog_var, maximum=100).grid(
            row=0, column=1, sticky="ew")

        self._prog_detail = tk.StringVar()
        tk.Label(bot, textvariable=self._prog_detail,
                 bg=C["bg"], fg=C["fg3"], font=("Segoe UI", 7),
                 ).grid(row=1, column=0, sticky="w", padx=16, pady=(0, 4))

        # Log header
        lh = tk.Frame(bot, bg=C["bg"])
        lh.grid(row=2, column=0, sticky="ew", padx=16, pady=(6, 0))
        lh.columnconfigure(0, weight=1)
        tk.Label(lh, text="LOG", bg=C["bg"], fg=C["fg3"],
                 font=("Segoe UI", 7, "bold")).grid(row=0, column=0, sticky="w")
        _btn(lh, "Clear", self._log_clear,
             C["bg"], C["fg3"], C["panel"],
             font=("Segoe UI", 7), padx=6, pady=2,
             ).grid(row=0, column=1, sticky="e")

        # Log text
        lf = tk.Frame(bot, bg=C["log_bg"])
        lf.grid(row=3, column=0, sticky="ew", padx=16, pady=(3, 14))
        lf.columnconfigure(0, weight=1)

        self._log = tk.Text(
            lf, height=8, state="disabled",
            bg=C["log_bg"], fg=C["log_fg"],
            insertbackground=C["fg"], relief="flat", bd=0,
            font=("Consolas", 8), wrap="word",
            highlightthickness=1, highlightbackground=C["border"],
        )
        self._log.tag_configure("err",  foreground=C["log_err"])
        self._log.tag_configure("warn", foreground=C["log_warn"])
        self._log.tag_configure("info", foreground=C["log_info"])
        self._log.tag_configure("ok",   foreground=C["log_fg"])

        lvsb = ttk.Scrollbar(lf, orient="vertical", command=self._log.yview)
        self._log.configure(yscrollcommand=lvsb.set)
        self._log.grid(row=0, column=0, sticky="ew")
        lvsb.grid(row=0, column=1, sticky="ns")

    # ── URL bar ───────────────────────────────────────────────────────────────

    def _url_in(self, *_):
        if self._url_var.get() == self._URL_HINT:
            self._url_entry.delete(0, "end")
            self._url_entry.configure(fg=C["fg"])

    def _url_out(self, *_):
        if not self._url_var.get().strip():
            self._url_entry.insert(0, self._URL_HINT)
            self._url_entry.configure(fg=C["fg3"])

    # ── Fetch ─────────────────────────────────────────────────────────────────

    def _fetch(self):
        url = self._url_var.get().strip()
        if not url.startswith("http"):
            messagebox.showerror("Invalid URL", "Please paste a valid dramaboxdb.com URL.")
            return
        self._fetch_btn.configure(state="disabled", text="Loading…")
        self._log_clear()
        self._tree_clear()
        self._ph.place(relx=0.5, rely=0.5, anchor="center")
        threading.Thread(target=self._do_fetch, args=(url,), daemon=True).start()

    def _do_fetch(self, url):
        out, err = sys.stdout, sys.stderr
        sys.stdout = sys.stderr = _Writer(self._q)
        try:
            print(f"Fetching: {url}")
            data  = downloader.get_next_data(url)
            props = data.get("props", {}).get("pageProps", {})
            book  = props.get("bookInfo", props.get("detail", {}))
            name  = book.get("bookNameEn") or book.get("bookName") or _slug_title(url)
            chapters   = downloader.flatten_chapter_list(props.get("chapterList", []))
            poster_url = book.get("cover", "")
            print(f"Found {len(chapters)} episodes — {name}")
            self._q.put(("fetch_ok", name, chapters, poster_url))
        except Exception as exc:
            print(f"ERROR: {exc}")
            self._q.put(("fetch_err",))
        finally:
            sys.stdout, sys.stderr = out, err

    def _apply_fetch(self, name, chapters, poster_url):
        self._episodes = chapters
        self._name_var.set(name)
        self._ep_var.set(str(len(chapters)))
        self._ph.place_forget()

        for i, ep in enumerate(chapters, 1):
            has_url  = bool(ep.get("mp4", "").strip())
            unlocked = ep.get("unlock") and has_url
            ep_name  = ep.get("name") or f"Episode {i}"
            status   = f"{ICON_FREE} Free" if unlocked else f"{ICON_LOCKED} Locked"
            tag      = "free" if unlocked else "locked"
            self._tree.insert("", "end", iid=str(i - 1),
                              values=(CHECK_ON if unlocked else CHECK_OFF,
                                      i, ep_name, status,
                                      _fmt_dur(ep.get("duration", 0))),
                              tags=(tag,))

        self._update_sel()
        self._fetch_btn.configure(state="normal", text="  Fetch")

        if poster_url and HAS_PIL:
            threading.Thread(target=self._load_poster,
                             args=(poster_url,), daemon=True).start()

    def _load_poster(self, url):
        try:
            with urlopen(url, timeout=10) as r:
                raw = r.read()
            img   = Image.open(io.BytesIO(raw)).resize((200, 248), Image.LANCZOS)
            photo = ImageTk.PhotoImage(img)
            self._q.put(("poster", photo))
        except Exception:
            pass

    # ── Tree ──────────────────────────────────────────────────────────────────

    def _tree_click(self, event):
        col = self._tree.identify_column(event.x)
        row = self._tree.identify_row(event.y)
        if row and col == "#1":
            cur = self._tree.set(row, "chk")
            self._tree.set(row, "chk", CHECK_ON if cur == CHECK_OFF else CHECK_OFF)
            self._update_sel()

    def _sel_all(self):
        for iid in self._tree.get_children():
            self._tree.set(iid, "chk", CHECK_ON)
        self._update_sel()

    def _desel_all(self):
        for iid in self._tree.get_children():
            self._tree.set(iid, "chk", CHECK_OFF)
        self._update_sel()

    def _sel_free_only(self):
        for iid in self._tree.get_children():
            idx = int(iid)
            ep  = self._episodes[idx]
            is_free = ep.get("unlock") and bool(ep.get("mp4", "").strip())
            self._tree.set(iid, "chk", CHECK_ON if is_free else CHECK_OFF)
        self._update_sel()

    def _update_sel(self):
        n = sum(1 for iid in self._tree.get_children()
                if self._tree.set(iid, "chk") == CHECK_ON)
        self._sel_var.set(str(n))

    def _tree_clear(self):
        for iid in self._tree.get_children():
            self._tree.delete(iid)
        self._episodes = []
        self._ep_var.set("0")
        self._sel_var.set("0")
        self._name_var.set("No drama loaded")
        self._poster_lbl.configure(image="", text="No Poster\nLoaded")
        self._poster_lbl.image = None

    # ── Download ──────────────────────────────────────────────────────────────

    def _start_download(self):
        if self._thread and self._thread.is_alive():
            return

        selected = [
            (int(iid) + 1, self._episodes[int(iid)])
            for iid in self._tree.get_children()
            if self._tree.set(iid, "chk") == CHECK_ON
        ]
        if not selected:
            messagebox.showinfo("Nothing selected", "Tick at least one episode first.")
            return

        output_dir = self._folder_var.get().strip() or "downloads"
        drama_name = self._name_var.get()

        self._cancel_flag.clear()
        self._set_busy(True)
        self._log_clear()
        self._prog_var.set(0)
        self._prog_detail.set("")
        self._pct_var.set("0%")

        self._thread = threading.Thread(
            target=self._do_download,
            args=(selected, drama_name, output_dir),
            daemon=True,
        )
        self._thread.start()

    def _do_download(self, selected, drama_name, output_dir):
        out, err = sys.stdout, sys.stderr
        sys.stdout = sys.stderr = _Writer(self._q)
        orig_dl = downloader.download_mp4

        def _dl_with_progress(mp4_url, filepath, label):
            resp  = downloader.SESSION.get(mp4_url, stream=True, timeout=60)
            resp.raise_for_status()
            total = int(resp.headers.get("content-length", 0))
            done  = 0
            with open(filepath, "wb") as f:
                for chunk in resp.iter_content(chunk_size=downloader.CHUNK_SIZE):
                    if self._cancel_flag.is_set():
                        break
                    if chunk:
                        f.write(chunk)
                        done += len(chunk)
                        if total:
                            self._q.put(("prog", done / total * 100, done, total, label))
            if not self._cancel_flag.is_set():
                self._q.put(("prog", 100, total, total, label))

        downloader.download_mp4 = _dl_with_progress

        try:
            folder = os.path.join(output_dir, downloader.sanitize(drama_name))
            os.makedirs(folder, exist_ok=True)
            total = len(selected)
            for n, (ep_num, ep) in enumerate(selected, 1):
                if self._cancel_flag.is_set():
                    print("[ Cancelled ]")
                    break
                print(f"\n[{n}/{total}] Ep {ep_num}: {ep.get('name', '')}")
                downloader.download_episode_object(ep, ep_num, folder)
            if not self._cancel_flag.is_set():
                print(f"\nDone! Files saved to:\n  {folder}")
        except Exception as exc:
            print(f"\nERROR: {exc}")
        finally:
            downloader.download_mp4 = orig_dl
            sys.stdout, sys.stderr = out, err
            self._q.put(("done",))

    def _cancel(self):
        self._cancel_flag.set()
        self._cancel_btn.configure(state="disabled")
        self._log_append("\n[ Cancelling… ]\n")

    # ── Queue polling ─────────────────────────────────────────────────────────

    def _poll_queue(self):
        try:
            while True:
                msg  = self._q.get_nowait()
                kind = msg[0]
                if kind == "log":
                    self._log_append(msg[1])
                elif kind == "prog":
                    _, pct, done, total, label = msg
                    self._prog_var.set(pct)
                    self._pct_var.set(f"{pct:.0f}%")
                    self._prog_detail.set(
                        f"{label}  —  {done/1_048_576:.1f} / {total/1_048_576:.1f} MB"
                    )
                elif kind == "fetch_ok":
                    _, name, chapters, poster = msg
                    self._apply_fetch(name, chapters, poster)
                elif kind == "fetch_err":
                    self._fetch_btn.configure(state="normal", text="  Fetch")
                elif kind == "poster":
                    photo = msg[1]
                    self._poster_lbl.configure(image=photo, text="")
                    self._poster_lbl.image = photo
                elif kind == "done":
                    self._set_busy(False)
                    self._prog_var.set(100)
                    self._pct_var.set("100%")
        except queue.Empty:
            pass
        self.after(100, self._poll_queue)

    # ── Cookie / folder ───────────────────────────────────────────────────────

    def _init_cookies(self):
        path = downloader.DEFAULT_COOKIE_FILE
        if os.path.exists(path):
            ok = downloader.load_cookies(path)
            if ok:
                self._set_cookie_lbl("Account loaded", C["green_h"])
            else:
                self._set_cookie_lbl("cookies.txt invalid", C["yellow"])
        else:
            self._set_cookie_lbl("No cookies.txt found", C["fg3"])

    def _browse_cookies(self):
        path = filedialog.askopenfilename(
            title="Select cookies.txt",
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")],
        )
        if path:
            downloader.SESSION.cookies.clear()
            ok = downloader.load_cookies(path)
            if ok:
                self._set_cookie_lbl("Account loaded", C["green_h"])
            else:
                self._set_cookie_lbl("Could not parse file", C["yellow"])

    def _browse_folder(self):
        path = filedialog.askdirectory(title="Select save folder")
        if path:
            self._folder_var.set(path)

    def _set_cookie_lbl(self, text, color=None):
        self._cookie_var.set(text)
        if color:
            self._cookie_lbl.configure(fg=color)

    # ── UI state ──────────────────────────────────────────────────────────────

    def _set_busy(self, busy):
        state = "disabled" if busy else "normal"
        self._dl_btn.configure(state=state)
        self._fetch_btn.configure(state=state)
        self._cancel_btn.configure(state="normal" if busy else "disabled")

    def _log_append(self, text):
        self._log.configure(state="normal")
        tl  = text.lower()
        tag = "ok"
        if "error" in tl:
            tag = "err"
        elif "warn" in tl or "invalid" in tl:
            tag = "warn"
        elif any(x in tl for x in ["fetch", "load", "detect", "done", "found", "saved"]):
            tag = "info"
        self._log.insert("end", text, tag)
        self._log.see("end")
        self._log.configure(state="disabled")

    def _log_clear(self):
        self._log.configure(state="normal")
        self._log.delete("1.0", "end")
        self._log.configure(state="disabled")
