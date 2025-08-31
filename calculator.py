import math
import re
import sqlite3
import datetime
import tkinter as tk
from tkinter import ttk, messagebox

DB_PATH = "calc_history.db"

# -------------------------- Persistence (SQLite) --------------------------
class HistoryDB:
    def __init__(self, path=DB_PATH):
        self.conn = sqlite3.connect(path)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TEXT NOT NULL,
                expression TEXT NOT NULL,
                result TEXT NOT NULL
            )
        """)
        self.conn.commit()

    def add(self, expr, result):
        ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.conn.execute("INSERT INTO history (ts, expression, result) VALUES (?, ?, ?)", (ts, expr, str(result)))
        self.conn.commit()

    def fetch_all(self):
        cur = self.conn.execute("SELECT id, ts, expression, result FROM history ORDER BY id DESC")
        return cur.fetchall()

    def search(self, q):
        like = f"%{q}%"
        cur = self.conn.execute(
            "SELECT id, ts, expression, result FROM history "
            "WHERE expression LIKE ? OR result LIKE ? ORDER BY id DESC",
            (like, like),
        )
        return cur.fetchall()

    def clear(self):
        self.conn.execute("DELETE FROM history")
        self.conn.commit()

# -------------------------- Calculator App --------------------------
class CalculatorApp:
    def __init__(self, root):
        self.root = root
        self.root.title("🧮 Pro Calculator (Scientific + History + SQLite)")
        self.root.geometry("980x640")
        self.root.minsize(900, 580)

        # Modes / State
        self.degrees_mode = True
        self.dark_mode = True
        self.memory_value = 0.0

        self.db = HistoryDB()

        self._init_themes()
        self._build_ui()
        self._bind_keys()
        self._load_history()

    # ---------------------- THEME ----------------------
    def _init_themes(self):
        self.colors = {
            "dark": {
                "bg": "#0b1220",
                "panel": "#0f172a",
                "display": "#111827",
                "text": "#e5e7eb",
                "muted": "#93a4b5",
                "accent": "#38bdf8",
                "btn": "#1e293b",
                "btn_hi": "#2a384e",
                "op": "#3b82f6",
                "op_hi": "#1d4ed8",
                "act": "#22c55e",
                "act_hi": "#16a34a",
                "warn": "#ef4444",
                "warn_hi": "#b91c1c",
            },
            "light": {
                "bg": "#f5f7fb",
                "panel": "#ffffff",
                "display": "#eef2f7",
                "text": "#0b1220",
                "muted": "#5a6b7c",
                "accent": "#0369a1",
                "btn": "#e6eef7",
                "btn_hi": "#d9e6f5",
                "op": "#60a5fa",
                "op_hi": "#3b82f6",
                "act": "#34d399",
                "act_hi": "#10b981",
                "warn": "#f87171",
                "warn_hi": "#ef4444",
            }
        }

    def _c(self, key):
        return self.colors["dark" if self.dark_mode else "light"][key]

    def _apply_theme(self):
        self.root.configure(bg=self._c("bg"))
        self.left.configure(bg=self._c("panel"))
        self.right.configure(bg=self._c("panel"))
        self.display_frame.configure(bg=self._c("display"))
        self.expr_entry.configure(bg=self._c("display"), fg=self._c("text"), insertbackground=self._c("text"))
        self.result_label.configure(bg=self._c("display"), fg=self._c("accent"))
        self.mode_bar.configure(bg=self._c("panel"))
        for b in getattr(self, "_all_buttons", []):
            self._style_button(b)

        # Treeview style
        style = ttk.Style()
        style.configure("Treeview",
                        background=self._c("panel"),
                        fieldbackground=self._c("panel"),
                        foreground=self._c("text"),
                        rowheight=26)
        style.configure("Treeview.Heading",
                        background=self._c("btn"),
                        foreground=self._c("text"))
        style.map("Treeview", background=[("selected", self._c("btn_hi"))])

        # Entry/search colors
        self.search_entry.configure(bg=self._c("display"), fg=self._c("text"), insertbackground=self._c("text"))

    # ---------------------- UI ----------------------
    def _build_ui(self):
        # Split layout: left (calculator), right (history)
        container = tk.Frame(self.root, bg=self._c("bg"))
        container.pack(fill="both", expand=True, padx=12, pady=12)

        self.left = tk.Frame(container, bg=self._c("panel"), bd=0, highlightthickness=0)
        self.left.pack(side="left", fill="both", expand=True, padx=(0, 8))

        self.right = tk.Frame(container, bg=self._c("panel"), bd=0, highlightthickness=0, width=360)
        self.right.pack(side="right", fill="both", padx=(8, 0))

        # ----- Display -----
        self.display_frame = tk.Frame(self.left, bg=self._c("display"))
        self.display_frame.pack(fill="x", padx=12, pady=12)

        self.expr_var = tk.StringVar(value="")
        self.expr_entry = tk.Entry(self.display_frame, textvariable=self.expr_var, font=("Segoe UI", 22),
                                   relief="flat", bd=0, bg=self._c("display"), fg=self._c("text"), insertbackground=self._c("text"))
        self.expr_entry.focus_set()

        self.expr_entry.pack(fill="x", padx=12, pady=(12, 0))

        self.result_label = tk.Label(self.display_frame, text="0", anchor="e",
                                     font=("Segoe UI Semibold", 22), bg=self._c("display"), fg=self._c("accent"))
        self.result_label.pack(fill="x", padx=12, pady=(0, 12))

        # ----- Mode bar -----
        self.mode_bar = tk.Frame(self.left, bg=self._c("panel"))
        self.mode_bar.pack(fill="x", padx=12)

        self.deg_btn = tk.Button(self.mode_bar, text="DEG", command=self._toggle_deg_rad)
        self.theme_btn = tk.Button(self.mode_bar, text="🌙/☀️", command=self._toggle_theme)
        self.clear_btn = tk.Button(self.mode_bar, text="AC", command=self._clear_all)
        self.eq_btn = tk.Button(self.mode_bar, text="=", command=self._equals)

        self._all_buttons = []
        for b in (self.deg_btn, self.theme_btn, self.clear_btn, self.eq_btn):
            self._style_button(b, role=("act" if b is self.eq_btn else ("warn" if b is self.clear_btn else "op")))
            b.pack(side="left", padx=6, pady=(0, 8))
            self._all_buttons.append(b)

        # ----- Keypad -----
        grid = tk.Frame(self.left, bg=self._c("panel"))
        grid.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        # rows of buttons (text, role, command)
        rows = [
            [("MC", "btn", self._mem_clear), ("MR", "btn", self._mem_recall), ("M+", "btn", self._mem_plus), ("M-", "btn", self._mem_minus), ("MS", "btn", self._mem_store)],
            [("(", "btn", lambda: self._append("(")), (")", "btn", lambda: self._append(")")),
             ("π", "btn", lambda: self._append("pi")), ("e", "btn", lambda: self._append("e")), ("±", "btn", self._sign_toggle)],
            [("sin", "btn", lambda: self._append("sin(")), ("cos", "btn", lambda: self._append("cos(")),
             ("tan", "btn", lambda: self._append("tan(")), ("log", "btn", lambda: self._append("log10(")), ("ln", "btn", lambda: self._append("log("))],
            [("x²", "btn", self._square), ("√", "btn", self._sqrt), ("xʸ", "op", lambda: self._append("^")),
             ("1/x", "btn", self._reciprocal), ("%", "btn", self._percent)],
            [("7", "btn", lambda: self._append("7")), ("8", "btn", lambda: self._append("8")),
             ("9", "btn", lambda: self._append("9")), ("÷", "op", lambda: self._append("÷")), ("⌫", "warn", self._backspace)],
            [("4", "btn", lambda: self._append("4")), ("5", "btn", lambda: self._append("5")),
             ("6", "btn", lambda: self._append("6")), ("×", "op", lambda: self._append("×")), ("CE", "warn", self._clear_entry)],
            [("1", "btn", lambda: self._append("1")), ("2", "btn", lambda: self._append("2")),
             ("3", "btn", lambda: self._append("3")), ("−", "op", lambda: self._append("−")), ("C", "warn", self._clear_all)],
            [("0", "btn", lambda: self._append("0")), (".", "btn", lambda: self._append(".")),
             (",", "btn", lambda: self._comma_insert()), ("+", "op", lambda: self._append("+")), ("=", "act", self._equals)],
        ]

        for r, row in enumerate(rows):
            for c, (text, role, cmd) in enumerate(row):
                b = tk.Button(grid, text=text, command=cmd)
                self._style_button(b, role)
                b.grid(row=r, column=c, padx=6, pady=6, sticky="nsew")
                self._all_buttons.append(b)

        for i in range(5):
            grid.columnconfigure(i, weight=1)
        for i in range(len(rows)):
            grid.rowconfigure(i, weight=1)

        # ----- Right panel: History -----
        hdr = tk.Label(self.right, text="History", font=("Segoe UI Semibold", 16),
                       bg=self._c("panel"), fg=self._c("accent"))
        hdr.pack(anchor="w", padx=12, pady=(12, 6))

        search_frame = tk.Frame(self.right, bg=self._c("panel"))
        search_frame.pack(fill="x", padx=12)

        self.search_entry = tk.Entry(search_frame, font=("Segoe UI", 10),
                                     bg=self._c("display"), fg=self._c("text"), relief="flat", insertbackground=self._c("text"))
        self.search_entry.pack(side="left", fill="x", expand=True, padx=(0, 8), pady=(0, 8))
        sbtn = tk.Button(search_frame, text="Search", command=self._search_history)
        self._style_button(sbtn, "op"); sbtn.pack(side="left", pady=(0, 8))
        cbtn = tk.Button(search_frame, text="Clear History", command=self._clear_history)
        self._style_button(cbtn, "warn"); cbtn.pack(side="left", padx=(8, 0), pady=(0, 8))

        table_frame = tk.Frame(self.right, bg=self._c("panel"))
        table_frame.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        self.tree = ttk.Treeview(table_frame, columns=("id", "ts", "expr", "res"), show="headings")
        self.tree.heading("id", text="ID"); self.tree.column("id", width=40, anchor="center")
        self.tree.heading("ts", text="Time"); self.tree.column("ts", width=120, anchor="center")
        self.tree.heading("expr", text="Expression"); self.tree.column("expr", width=180, anchor="w")
        self.tree.heading("res", text="Result"); self.tree.column("res", width=120, anchor="e")

        vsb = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscroll=vsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        table_frame.rowconfigure(0, weight=1)
        table_frame.columnconfigure(0, weight=1)

        self.tree.bind("<Double-1>", self._history_load)

        self._apply_theme()

    def _style_button(self, b, role="btn"):
        base = self._c("btn")
        hi = self._c("btn_hi")
        if role == "op":
            base, hi = self._c("op"), self._c("op_hi")
        elif role == "act":
            base, hi = self._c("act"), self._c("act_hi")
        elif role == "warn":
            base, hi = self._c("warn"), self._c("warn_hi")

        b.configure(
            font=("Segoe UI", 12, "bold"),
            bg=base, fg="#ffffff", activebackground=hi, activeforeground="#ffffff",
            relief="flat", bd=0, padx=12, pady=10
        )
        # hover
        def on_enter(e): b.configure(bg=hi)
        def on_leave(e): b.configure(bg=base)
        b.bind("<Enter>", on_enter)
        b.bind("<Leave>", on_leave)

    # ---------------------- Keyboard ----------------------
    def _bind_keys(self):
    # Let Entry handle normal typing and backspace (so cursor works naturally)
    # Only handle special keys here.
        self.expr_entry.bind("<Return>", lambda e: (self._equals(), "break"))
        self.expr_entry.bind("<KP_Enter>", lambda e: (self._equals(), "break"))
        self.expr_entry.bind("<Escape>", lambda e: (self._clear_all(), "break"))
    # If you want ^ to map to power, keep normal typing and translate on evaluate (already done in _safe_eval).

    def _key_append(self, event):
        self._append(event.char)

    # ---------------------- Actions ----------------------
    def _append(self, token):
        import tkinter as tk
        trans = {"×": "*", "÷": "/", "−": "-", "π": "pi"}
        token = trans.get(token, token)
        idx = self.expr_entry.index(tk.INSERT)
        self.expr_entry.insert(idx, token)   # <-- insert at cursor


    def _comma_insert(self):
        # thousands separator helper for current number chunk (visual only)
        expr = self.expr_var.get()
        m = re.search(r"(\d+)(?!.*\d)", expr)
        if not m: return
        start = m.start(1)
        number = m.group(1)
        grouped = f"{int(number):,}"
        self.expr_var.set(expr[:start] + grouped + expr[m.end(1):])

    def _clear_all(self):
        self.expr_var.set("")
        self.result_label.config(text="0")

    def _clear_entry(self):
        # delete last number chunk
        expr = self.expr_var.get()
        new = re.sub(r"\d+(\.\d+)?\s*$", "", expr)
        self.expr_var.set(new)

    def _backspace(self):
        self.expr_var.set(self.expr_var.get()[:-1])

    def _equals(self):
        expr = self.expr_var.get()
        if not expr.strip():
            return
        try:
            value = self._safe_eval(expr)
            if isinstance(value, float) and (value.is_integer()):
                value = int(value)
            self.result_label.config(text=str(value))
            self.db.add(expr, value)
            self._prepend_history_row(expr, value)
        except Exception as e:
            messagebox.showerror("Error", f"Invalid expression.\n\n{e}")

    def _percent(self):
        # Converts trailing number to its percent value
        expr = self.expr_var.get()
        m = re.search(r"(.*?)(\d+(\.\d+)?)\s*$", expr)
        if not m:
            return
        head, num = m.group(1), float(m.group(2))
        self.expr_var.set(f"{head}{num/100}")

    def _sqrt(self):
        self._append("sqrt(")

    def _square(self):
        self._append("^2")


    def _reciprocal(self):
        # wrap last number or expression in 1/(...)
        expr = self.expr_var.get()
        if not expr:
            return
        self.expr_var.set(f"1/({expr})")

    def _sign_toggle(self):
        expr = self.expr_var.get()
        if not expr:
            return
        # toggle sign of the last number
        m = re.search(r"(.*?)(-?\d+(\.\d+)?)\s*$", expr)
        if not m:
            # fallback: wrap whole expr
            self.expr_var.set(f"-({expr})")
            return
        head, num = m.group(1), float(m.group(2))
        num = -num
        # avoid showing -0.0
        if num.is_integer():
            num = int(num)
        self.expr_var.set(f"{head}{num}")

    # ---------------------- Memory ----------------------
    def _mem_clear(self): self.memory_value = 0.0
    def _mem_recall(self): self._append(str(self.memory_value))
    def _mem_plus(self):
        try: self.memory_value += float(self.result_label.cget("text"))
        except: pass
    def _mem_minus(self):
        try: self.memory_value -= float(self.result_label.cget("text"))
        except: pass
    def _mem_store(self):
        try: self.memory_value = float(self.result_label.cget("text"))
        except: self.memory_value = 0.0

    # ---------------------- Modes ----------------------
    def _toggle_deg_rad(self):
        self.degrees_mode = not self.degrees_mode
        self.deg_btn.config(text="DEG" if self.degrees_mode else "RAD")

    def _toggle_theme(self):
        self.dark_mode = not self.dark_mode
        self._apply_theme()

    # ---------------------- History ----------------------
    def _load_history(self):
        for row in self.db.fetch_all():
            self._insert_history_row(*row)

    def _insert_history_row(self, _id, ts, expr, res):
        self.tree.insert("", "end", values=(_id, ts, expr, res))

    def _prepend_history_row(self, expr, res):
        ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        # visually add on top (ID unknown until DB read; but we already inserted with add)
        # simplest: reload list: but that’s heavy. Instead fetch last row id:
        rows = self.db.fetch_all()
        if rows:
            _id, ts, expr_db, res_db = rows[0]
            self.tree.insert("", 0, values=(_id, ts, expr_db, res_db))

    def _search_history(self):
        q = self.search_entry.get().strip()
        rows = self.db.search(q) if q else self.db.fetch_all()
        for i in self.tree.get_children():
            self.tree.delete(i)
        for row in rows:
            self._insert_history_row(*row)

    def _clear_history(self):
        if messagebox.askyesno("Clear History", "Delete all history entries?"):
            self.db.clear()
            for i in self.tree.get_children():
                self.tree.delete(i)

    def _clear_entry(self):
        import tkinter as tk, re
        expr = self.expr_var.get()
        cursor = self.expr_entry.index(tk.INSERT)
        left, right = expr[:cursor], expr[cursor:]
        new_left = re.sub(r"\d+(\.\d+)?$", "", left)  # drop last number chunk on the left side
        self.expr_var.set(new_left + right)
        self.expr_entry.icursor(len(new_left))
            

    def _history_load(self, _event):
        sel = self.tree.selection()
        if not sel: return
        _id, ts, expr, res = self.tree.item(sel[0], "values")
        self.expr_var.set(expr)
        self.result_label.config(text=str(res))

    def insert_comma(self):
        expr = self.entry.get().replace(",", "")
        if expr:
            try:
            # Format as integer with commas
                formatted = "{:,}".format(int(expr))
                self.entry.delete(0, tk.END)
                self.entry.insert(tk.END, formatted)
            except ValueError:
                pass  # if expr not pure int, ignore
    

    # ---------------------- Evaluation ----------------------
    def _safe_eval(self, expr):
        # Replace friendly symbols and power
        expr = expr.replace("×", "*").replace("÷", "/").replace("−", "-").replace("^", "**")
        expr = expr.replace("pi", str(math.pi)).replace("e", str(math.e))

        # Allowed pattern: numbers, operators, parentheses, dot, comma not allowed in math
        if not re.fullmatch(r"[0-9\.\+\-\*/\(\)\s,_a-zA-Z]*", expr):
            raise ValueError("Expression contains invalid characters.")

        # Supported functions
        def _wrap_trig(fn):
            return (lambda x: fn(math.radians(x)) if self.degrees_mode else fn(x))

        safe_dict = {
            "__builtins__": {},
            "sin": _wrap_trig(math.sin),
            "cos": _wrap_trig(math.cos),
            "tan": _wrap_trig(math.tan),
            "log10": lambda x: math.log10(x),
            "log": lambda x: math.log(x),   # natural log
            "sqrt": lambda x: math.sqrt(x),
            "abs": abs,
            "pow": pow,
            "round": round,
        }

        # guard commas in numbers (remove grouping)
        expr = expr.replace(",", "")

        # Evaluate
        value = eval(expr, safe_dict, {})
        return value

# -------------------------- Run --------------------------
if __name__ == "__main__":
    root = tk.Tk()
    app = CalculatorApp(root)
    root.mainloop()
