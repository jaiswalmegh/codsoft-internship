"""
Ultimate Password Generator Pro — Master-password protected version
Features:
- Master password setup & login (PBKDF2 salted hash stored in SQLite)
- Tabbed UI: Generator / History / Statistics
- Password history persisted in SQLite
- Strength meter, regenerate, copy with auto-clear, export CSV
- Change master password from Stats tab
"""

import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog
import sqlite3, random, string, datetime, csv, threading, hashlib, os, base64, time

DB_PATH = "passwords.db"
PBKDF2_ITERS = 200_000
MAX_LOGIN_ATTEMPTS = 5

# -------------------- Database --------------------
class PasswordDB:
    def __init__(self, path=DB_PATH):
        self.conn = sqlite3.connect(path)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                password TEXT,
                length INTEGER,
                complexity TEXT,
                created_at TEXT
            )
        """)
        # store settings (master hash + salt)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                id INTEGER PRIMARY KEY CHECK (id=1),
                master_hash TEXT,
                salt TEXT
            )
        """)
        self.conn.commit()

    # ---- history methods ----
    def add_password(self, pwd, length, complexity):
        self.conn.execute(
            "INSERT INTO history(password, length, complexity, created_at) VALUES(?,?,?,?)",
            (pwd, length, complexity, datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        )
        self.conn.commit()

    def fetch_all(self):
        return self.conn.execute("SELECT * FROM history ORDER BY id DESC").fetchall()

    def delete_all(self):
        self.conn.execute("DELETE FROM history")
        self.conn.commit()

    # ---- settings/master password methods ----
    def save_master(self, master_hash_b64, salt_b64):
        # either insert or replace single-row id=1
        self.conn.execute("INSERT OR REPLACE INTO settings(id, master_hash, salt) VALUES(1,?,?)",
                          (master_hash_b64, salt_b64))
        self.conn.commit()

    def get_master(self):
        row = self.conn.execute("SELECT master_hash, salt FROM settings WHERE id=1").fetchone()
        return row if row else None

    def stats(self):
        data = self.fetch_all()
        if not data:
            return {"total":0,"avg_len":0,"most_complexity":"None","longest":0,"last":"N/A"}
        total = len(data)
        avg_len = round(sum(r[2] for r in data)/total,2)
        longest = max(r[2] for r in data)
        last = data[0][4]
        complexities = [r[3] for r in data]
        most_complexity = max(set(complexities), key=complexities.count)
        return {"total": total, "avg_len": avg_len, "most_complexity": most_complexity, "longest": longest, "last": last}


# -------------------- Crypto Helpers --------------------
def generate_salt(nbytes=16):
    return os.urandom(nbytes)

def hash_master_password(password, salt):
    # returns raw bytes of derived key
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERS)
    return dk

def b64(x: bytes) -> str:
    return base64.b64encode(x).decode("utf-8")

def ub64(s: str) -> bytes:
    return base64.b64decode(s.encode("utf-8"))


# -------------------- Core App --------------------
class PasswordGeneratorApp:
    def __init__(self, root):
        self.db = PasswordDB()
        self.root = root
        self.root.title("🔑 Ultimate Password Generator Pro")
        self.root.geometry("780x640")
        self.root.configure(bg="#1E1E2E")

        style = ttk.Style()
        style.theme_use("default")
        style.configure("TLabel", foreground="white", background="#1E1E2E", font=("Segoe UI", 11))
        style.configure("TButton", font=("Segoe UI", 11, "bold"), padding=6)
        style.configure("TCombobox", font=("Segoe UI", 11))
        style.configure("Treeview", background="#2E2E3E", foreground="white", fieldbackground="#2E2E3E", rowheight=26)
        style.map("Treeview", background=[("selected", "#00FFAB")])

        tk.Label(root, text="⚡ Next-Gen Password Generator", 
                 font=("Segoe UI Black", 22, "bold"), fg="#00FFAB", bg="#1E1E2E").pack(pady=12)

        # Notebook Tabs
        self.notebook = ttk.Notebook(root)
        self.notebook.pack(fill="both", expand=True, padx=15, pady=8)

        self.tab_gen = tk.Frame(self.notebook, bg="#1E1E2E")
        self.tab_hist = tk.Frame(self.notebook, bg="#1E1E2E")
        self.tab_stats = tk.Frame(self.notebook, bg="#1E1E2E")

        self.notebook.add(self.tab_gen, text="🔐 Generator")
        self.notebook.add(self.tab_hist, text="📜 History")
        self.notebook.add(self.tab_stats, text="📊 Statistics")

        # build UI but keep notebook disabled until login
        self.build_generator_tab()
        self.build_history_tab()
        self.build_stats_tab()

        # initially lock UI until login success
        self.lock_ui()
        # Run login workflow (setup or login)
        self.root.after(80, self.login_workflow)  # slight delay for UI draw

    # ---------------- Login / Setup Flow ----------------
    def login_workflow(self):
        # Check if master exists
        master_row = self.db.get_master()
        if not master_row:
            # no master set => setup
            self.show_master_setup()
        else:
            # prompt login
            ok = self.show_login_dialog()
            if not ok:
                # if login failed / user canceled, exit app
                self.root.quit()
                return
        # If we reach here, login succeeded
        self.unlock_ui()
        self.update_stats()
        self.load_history()

    def show_master_setup(self):
        # modal dialog to create master password
        while True:
            pwd1 = simpledialog.askstring("Create Master Password", "Enter a strong master password:", show='*', parent=self.root)
            if pwd1 is None:
                # user cancelled setup -> exit
                messagebox.showinfo("Setup required", "Master password setup is required. Exiting.")
                self.root.quit()
                return
            pwd2 = simpledialog.askstring("Confirm Master Password", "Confirm master password:", show='*', parent=self.root)
            if pwd2 is None:
                messagebox.showinfo("Setup required", "Master password setup is required. Exiting.")
                self.root.quit()
                return
            if pwd1 != pwd2:
                messagebox.showerror("Mismatch", "Passwords do not match. Try again.")
                continue
            if len(pwd1) < 6:
                if not messagebox.askyesno("Weak password", "Password length < 6. Are you sure to use this?"):
                    continue
            # create and store salted hash
            salt = generate_salt()
            dk = hash_master_password(pwd1, salt)
            self.db.save_master(b64(dk), b64(salt))
            messagebox.showinfo("Saved ✅", "Master password has been saved. You will be asked to login now.")
            break
        # now ask login immediately
        ok = self.show_login_dialog()
        if not ok:
            self.root.quit()

    def show_login_dialog(self):
        attempts = 0
        master_row = self.db.get_master()
        if not master_row:
            return False
        stored_hash_b64, salt_b64 = master_row
        stored_dk = ub64(stored_hash_b64)
        salt = ub64(salt_b64)

        while attempts < MAX_LOGIN_ATTEMPTS:
            pwd = simpledialog.askstring("Login", f"Enter master password (attempt {attempts+1}/{MAX_LOGIN_ATTEMPTS}):", show='*', parent=self.root)
            if pwd is None:
                # user cancelled
                return False
            dk_try = hash_master_password(pwd, salt)
            if dk_try == stored_dk:
                return True
            else:
                attempts += 1
                messagebox.showerror("Incorrect", f"Wrong password. {MAX_LOGIN_ATTEMPTS - attempts} attempts left.")
                # small delay on repeated failures to slow brute-force
                if attempts >= 3:
                    time.sleep(1.0 + 0.5 * (attempts - 3))
        messagebox.showerror("Locked", "Max attempts reached. Exiting for security.")
        return False

    # ---------------- UI Lock/Unlock ----------------
    def lock_ui(self):
        # disable all tabs so user can't interact before login
        self.notebook.tab(0, state="disabled")
        self.notebook.tab(1, state="disabled")
        self.notebook.tab(2, state="disabled")

    def unlock_ui(self):
        self.notebook.tab(0, state="normal")
        self.notebook.tab(1, state="normal")
        self.notebook.tab(2, state="normal")

    # ---------------- Generator Tab ----------------
    def build_generator_tab(self):
        control_frame = tk.Frame(self.tab_gen, bg="#1E1E2E")
        control_frame.pack(pady=14)

        tk.Label(control_frame, text="Password Length:", bg="#1E1E2E", fg="white").grid(row=0, column=0, padx=8)
        self.length_var = tk.StringVar()
        self.length_entry = ttk.Entry(control_frame, textvariable=self.length_var, width=10)
        self.length_entry.grid(row=0, column=1)

        tk.Label(control_frame, text="Preset Complexity:", bg="#1E1E2E", fg="white").grid(row=0, column=2, padx=8)
        self.complexity_var = tk.StringVar(value="Strong")
        self.complexity_box = ttk.Combobox(control_frame, textvariable=self.complexity_var,
                                           values=["Easy", "Medium", "Strong"], state="readonly", width=10)
        self.complexity_box.grid(row=0, column=3)

        # Character Options
        self.include_upper = tk.BooleanVar(value=True)
        self.include_lower = tk.BooleanVar(value=True)
        self.include_digits = tk.BooleanVar(value=True)
        self.include_symbols = tk.BooleanVar(value=True)

        option_frame = tk.Frame(self.tab_gen, bg="#1E1E2E")
        option_frame.pack(pady=10)
        chk_style = {"bg": "#1E1E2E", "fg": "white", "selectcolor": "#00FFAB", "activebackground": "#1E1E2E"}
        tk.Checkbutton(option_frame, text="A-Z", variable=self.include_upper, command=self.toggle_generate_btn, **chk_style).grid(row=0, column=0, padx=10)
        tk.Checkbutton(option_frame, text="a-z", variable=self.include_lower, command=self.toggle_generate_btn, **chk_style).grid(row=0, column=1, padx=10)
        tk.Checkbutton(option_frame, text="0-9", variable=self.include_digits, command=self.toggle_generate_btn, **chk_style).grid(row=0, column=2, padx=10)
        tk.Checkbutton(option_frame, text="@#$%", variable=self.include_symbols, command=self.toggle_generate_btn, **chk_style).grid(row=0, column=3, padx=10)

        # Buttons
        self.generate_btn = ttk.Button(self.tab_gen, text="🚀 Generate Password", command=self.generate_password)
        self.generate_btn.pack(pady=10)

        self.password_var = tk.StringVar()
        self.password_entry = ttk.Entry(self.tab_gen, textvariable=self.password_var, font=("Consolas", 16), justify="center", width=48)
        self.password_entry.pack(pady=10)

        btn_frame = tk.Frame(self.tab_gen, bg="#1E1E2E")
        btn_frame.pack(pady=6)
        ttk.Button(btn_frame, text="📋 Copy", command=self.copy_to_clipboard).grid(row=0, column=0, padx=10)
        ttk.Button(btn_frame, text="🔁 Regenerate", command=self.regenerate_password).grid(row=0, column=1, padx=10)

        # Strength Meter
        self.strength_var = tk.DoubleVar()
        self.strength_bar = ttk.Progressbar(self.tab_gen, variable=self.strength_var, maximum=100, length=520)
        self.strength_bar.pack(pady=12)

        self.toggle_generate_btn()

    # ---------------- History Tab ----------------
    def build_history_tab(self):
        self.tree = ttk.Treeview(self.tab_hist, columns=("Password", "Length", "Complexity", "Created At"), show="headings", height=16)
        self.tree.heading("Password", text="Password")
        self.tree.heading("Length", text="Length")
        self.tree.heading("Complexity", text="Complexity")
        self.tree.heading("Created At", text="Created At")
        self.tree.pack(fill="both", expand=True, padx=10, pady=10)

        btn_frame = tk.Frame(self.tab_hist, bg="#1E1E2E")
        btn_frame.pack(pady=8)
        ttk.Button(btn_frame, text="🔄 Refresh", command=self.load_history).grid(row=0, column=0, padx=8)
        ttk.Button(btn_frame, text="🗑 Clear All", command=self.clear_history).grid(row=0, column=1, padx=8)
        ttk.Button(btn_frame, text="💾 Export CSV", command=self.export_csv).grid(row=0, column=2, padx=8)

    # ---------------- Stats Tab ----------------
    def build_stats_tab(self):
        labels = ["Total Passwords","Average Length","Most Used Complexity","Longest Password","Last Generated"]
        self.stats_frame = tk.Frame(self.tab_stats, bg="#1E1E2E")
        self.stats_frame.pack(pady=18)
        self.stats_labels = {}
        for i,label in enumerate(labels):
            tk.Label(self.stats_frame, text=label+": ", font=("Segoe UI", 12, "bold"), bg="#1E1E2E", fg="#00FFAB").grid(row=i, column=0, sticky="w", padx=20, pady=6)
            self.stats_labels[label] = tk.Label(self.stats_frame, text="...", font=("Segoe UI", 12), bg="#1E1E2E", fg="white")
            self.stats_labels[label].grid(row=i, column=1, sticky="w", padx=20, pady=6)

        # change master password
        cp_frame = tk.Frame(self.tab_stats, bg="#1E1E2E")
        cp_frame.pack(pady=10)
        ttk.Button(cp_frame, text="🔐 Change Master Password", command=self.change_master_password).pack(padx=6, pady=6)

    # ---------------- Functions ----------------
    def generate_password(self):
        try:
            length = int(self.length_var.get())
            if length < 4:
                messagebox.showwarning("Weak Length ⚠", "Password length should be at least 4.")
                return
            complexity = self.complexity_var.get()
            pool = ""
            if self.include_upper.get(): pool += string.ascii_uppercase
            if self.include_lower.get(): pool += string.ascii_lowercase
            if self.include_digits.get(): pool += string.digits
            if self.include_symbols.get(): pool += string.punctuation
            if not pool:
                messagebox.showerror("No Options ❌", "Select at least one character set.")
                return

            # ensure each chosen category appears at least once (if possible) for stronger distribution
            password_chars = []
            chosen_sets = []
            if self.include_upper.get(): chosen_sets.append(string.ascii_uppercase)
            if self.include_lower.get(): chosen_sets.append(string.ascii_lowercase)
            if self.include_digits.get(): chosen_sets.append(string.digits)
            if self.include_symbols.get(): chosen_sets.append(string.punctuation)

            # If length >= number of chosen sets, reserve one char per chosen set for guaranteed presence
            if length >= len(chosen_sets):
                for s in chosen_sets:
                    password_chars.append(random.choice(s))
                remaining = length - len(password_chars)
                password_chars += [random.choice(pool) for _ in range(remaining)]
                random.shuffle(password_chars)
                password = ''.join(password_chars)
            else:
                # fallback: pick random from pool
                password = ''.join(random.choice(pool) for _ in range(length))

            self.password_var.set(password)
            self.update_strength(password)
            self.db.add_password(password, length, complexity)
            self.load_history()
            self.update_stats()
        except ValueError:
            messagebox.showerror("Invalid Input ❌", "Please enter a valid number for length.")

    def regenerate_password(self):
        if self.password_var.get():
            # attempt to reuse same length and options
            if not self.length_var.get():
                # set length from current password
                self.length_var.set(str(len(self.password_var.get())))
            self.generate_password()

    def copy_to_clipboard(self):
        pwd = self.password_var.get()
        if not pwd:
            messagebox.showerror("No Password", "Generate a password first.")
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(pwd)
        messagebox.showinfo("Copied 📋", "Password copied to clipboard! (Auto-clears in 30s)")

        # auto-clear clipboard after 30 seconds
        def clear_clipboard_after_delay():
            time.sleep(30)
            try:
                self.root.clipboard_clear()
            except:
                pass
        threading.Thread(target=clear_clipboard_after_delay, daemon=True).start()

    def load_history(self):
        for row in self.tree.get_children():
            self.tree.delete(row)
        for row in self.db.fetch_all():
            # row structure: (id, password, length, complexity, created_at)
            self.tree.insert("", "end", values=(row[1], row[2], row[3], row[4]))

    def clear_history(self):
        if messagebox.askyesno("Clear History ⚠", "Are you sure you want to delete all history?"):
            self.db.delete_all()
            self.load_history()
            self.update_stats()

    def export_csv(self):
        data = self.db.fetch_all()
        if not data:
            messagebox.showerror("Empty", "No history to export.")
            return
        path = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("CSV Files","*.csv")])
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["Password","Length","Complexity","Created At"])
            for row in data:
                writer.writerow(row[1:])
        messagebox.showinfo("Exported ✅", f"History saved to {path}")

    def update_strength(self, pwd):
        score = 0
        if any(c.islower() for c in pwd): score += 20
        if any(c.isupper() for c in pwd): score += 20
        if any(c.isdigit() for c in pwd): score += 20
        if any(c in string.punctuation for c in pwd): score += 20
        if len(pwd) >= 12: score += 20
        self.strength_var.set(score)

    def update_stats(self):
        stats = self.db.stats()
        self.stats_labels["Total Passwords"].config(text=stats["total"])
        self.stats_labels["Average Length"].config(text=stats["avg_len"])
        self.stats_labels["Most Used Complexity"].config(text=stats["most_complexity"])
        self.stats_labels["Longest Password"].config(text=stats["longest"])
        self.stats_labels["Last Generated"].config(text=stats["last"])

    def toggle_generate_btn(self):
        if not (self.include_upper.get() or self.include_lower.get() or self.include_digits.get() or self.include_symbols.get()):
            self.generate_btn.state(["disabled"])
        else:
            self.generate_btn.state(["!disabled"])

    # ---------------- Change master password ----------------
    def change_master_password(self):
        # verify old password
        master_row = self.db.get_master()
        if not master_row:
            messagebox.showerror("No master", "No master password found (unexpected).")
            return
        stored_hash_b64, salt_b64 = master_row
        stored_dk = ub64(stored_hash_b64)
        salt = ub64(salt_b64)

        old = simpledialog.askstring("Verify", "Enter current master password:", show='*', parent=self.root)
        if old is None:
            return
        if hash_master_password(old, salt) != stored_dk:
            messagebox.showerror("Wrong", "Current master password is incorrect.")
            return
        # get new pw twice
        new1 = simpledialog.askstring("New Master", "Enter new master password:", show='*', parent=self.root)
        if new1 is None:
            return
        new2 = simpledialog.askstring("Confirm New", "Confirm new master password:", show='*', parent=self.root)
        if new2 is None:
            return
        if new1 != new2:
            messagebox.showerror("Mismatch", "New passwords do not match.")
            return
        if len(new1) < 6 and not messagebox.askyesno("Weak", "New password is short (<6). Continue?"):
            return
        new_salt = generate_salt()
        new_dk = hash_master_password(new1, new_salt)
        self.db.save_master(b64(new_dk), b64(new_salt))
        messagebox.showinfo("Changed ✅", "Master password changed successfully.")

# -------------------- Run --------------------
if __name__ == "__main__":
    root = tk.Tk()
    app = PasswordGeneratorApp(root)
    root.mainloop()
