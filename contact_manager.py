import sqlite3
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import csv, json, os, sys, datetime, webbrowser
from difflib import SequenceMatcher

DB_PATH = "contacts.db"

# ----------------------- DATABASE LAYER -----------------------
class ContactDB:
    def __init__(self, path=DB_PATH):
        self.conn = sqlite3.connect(path)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS contacts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                phone TEXT NOT NULL UNIQUE,
                email TEXT,
                address TEXT
            )
        """)
        self.conn.commit()
        self._migrate()

    def _has_column(self, table, column):
        cur = self.conn.execute(f"PRAGMA table_info({table})")
        cols = [r[1] for r in cur.fetchall()]
        return column in cols

    def _migrate(self):
        # favorite flag
        if not self._has_column("contacts", "favorite"):
            self.conn.execute("ALTER TABLE contacts ADD COLUMN favorite INTEGER DEFAULT 0")
            self.conn.commit()
        # tags text
        if not self._has_column("contacts", "tags"):
            self.conn.execute("ALTER TABLE contacts ADD COLUMN tags TEXT DEFAULT ''")
            self.conn.commit()
        # created_at timestamp text
        if not self._has_column("contacts", "created_at"):
            self.conn.execute("ALTER TABLE contacts ADD COLUMN created_at TEXT DEFAULT ''")
            # backfill current time for existing rows
            now = datetime.datetime.now().isoformat(timespec="seconds")
            self.conn.execute("UPDATE contacts SET created_at=? WHERE created_at=''", (now,))
            self.conn.commit()

    # ---------- CRUD ----------
    def add_contact(self, name, phone, email, address, favorite=0, tags=""):
        try:
            now = datetime.datetime.now().isoformat(timespec="seconds")
            self.conn.execute(
                "INSERT INTO contacts (name, phone, email, address, favorite, tags, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (name.strip(), phone.strip(), email.strip(), address.strip(), int(bool(favorite)), tags.strip(), now)
            )
            self.conn.commit()
            return True, "Contact added."
        except sqlite3.IntegrityError:
            return False, "Phone must be unique. A contact with this phone already exists."

    def update_contact(self, contact_id, name, phone, email, address, favorite=0, tags=""):
        try:
            self.conn.execute(
                "UPDATE contacts SET name=?, phone=?, email=?, address=?, favorite=?, tags=? WHERE id=?",
                (name.strip(), phone.strip(), email.strip(), address.strip(), int(bool(favorite)), tags.strip(), contact_id)
            )
            self.conn.commit()
            return True, "Contact updated."
        except sqlite3.IntegrityError:
            return False, "Phone must be unique. A contact with this phone already exists."

    def delete_contact(self, contact_id):
        self.conn.execute("DELETE FROM contacts WHERE id=?", (contact_id,))
        self.conn.commit()

    # ---------- Fetch / Search ----------
    def fetch_all(self, only_favorites=False, order_by="name", ascending=True):
        allowed = {"id","name","phone","email","address","favorite","tags","created_at"}
        order_by = order_by if order_by in allowed else "name"
        direction = "ASC" if ascending else "DESC"
        q = "SELECT id, name, phone, email, address, favorite, tags, created_at FROM contacts"
        params = ()
        if only_favorites:
            q += " WHERE favorite=1"
        q += f" ORDER BY {order_by} COLLATE NOCASE {direction}" if order_by in {"name","email","address","tags"} else f" ORDER BY {order_by} {direction}"
        cur = self.conn.execute(q, params)
        return cur.fetchall()

    def search(self, field, query, match_type="contains", only_favorites=False, order_by="name", ascending=True):
        field_map = {
            "All": ["name","phone","email","address","tags"],
            "Name": ["name"],
            "Phone": ["phone"],
            "Email": ["email"],
            "Address": ["address"],
            "Tags": ["tags"]
        }
        cols = field_map.get(field, ["name","phone","email","address","tags"])
        base = "SELECT id, name, phone, email, address, favorite, tags, created_at FROM contacts"
        where = []
        params = []
        like_val = query.strip()
        if match_type == "contains":
            like_val = f"%{like_val}%"
        elif match_type == "starts":
            like_val = f"{like_val}%"
        # exact: as-is

        if field == "All":
            sub = []
            for c in cols:
                if match_type == "exact":
                    sub.append(f"{c} = ?")
                    params.append(query.strip())
                else:
                    sub.append(f"{c} LIKE ?")
                    params.append(like_val)
            where.append("(" + " OR ".join(sub) + ")")
        else:
            c = cols[0]
            if match_type == "exact":
                where.append(f"{c} = ?")
                params.append(query.strip())
            else:
                where.append(f"{c} LIKE ?")
                params.append(like_val)

        if only_favorites:
            where.append("favorite=1")

        if where:
            base += " WHERE " + " AND ".join(where)

        allowed = {"id","name","phone","email","address","favorite","tags","created_at"}
        order_by = order_by if order_by in allowed else "name"
        direction = "ASC" if ascending else "DESC"
        base += f" ORDER BY {order_by} COLLATE NOCASE {direction}" if order_by in {"name","email","address","tags"} else f" ORDER BY {order_by} {direction}"
        cur = self.conn.execute(base, tuple(params))
        return cur.fetchall()

    # ---------- Utilities ----------
    def find_potential_duplicates(self, name, email, threshold=0.85):
        name = (name or "").strip()
        email = (email or "").strip()
        rows = self.fetch_all()
        dupes = []
        for rid, rname, rphone, remail, raddr, fav, tags, created in rows:
            score = SequenceMatcher(None, name.lower(), (rname or "").lower()).ratio()
            same_email = (email and remail and email.strip().lower() == remail.strip().lower())
            if score >= threshold or same_email:
                dupes.append((rid, rname, rphone, remail, raddr, score))
        return dupes

    # import helpers
    def upsert_many(self, records, dedupe=True):
        """
        records: list of dicts with keys: name, phone, email, address, favorite, tags
        If dedupe=True, skip if phone exists; else update.
        """
        added, updated, skipped = 0, 0, 0
        for r in records:
            name = (r.get("name") or "").strip()
            phone = (r.get("phone") or "").strip()
            email = (r.get("email") or "").strip()
            address = (r.get("address") or "").strip()
            favorite = int(bool(r.get("favorite", 0)))
            tags = (r.get("tags") or "").strip()

            if not name or not phone:
                skipped += 1
                continue

            cur = self.conn.execute("SELECT id FROM contacts WHERE phone=?", (phone,))
            row = cur.fetchone()
            if row:
                # update existing
                self.conn.execute("UPDATE contacts SET name=?, email=?, address=?, favorite=?, tags=? WHERE id=?",
                                  (name, email, address, favorite, tags, row[0]))
                updated += 1
            else:
                now = datetime.datetime.now().isoformat(timespec="seconds")
                self.conn.execute(
                    "INSERT INTO contacts (name, phone, email, address, favorite, tags, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (name, phone, email, address, favorite, tags, now)
                )
                added += 1
        self.conn.commit()
        return added, updated, skipped


# ----------------------- UI APPLICATION -----------------------
class ContactManagerApp:
    def __init__(self, root):
        self.root = root
        self.root.title("📒 Next-Gen Contact Manager (SQLite)")
        self.root.geometry("1200x720")
        self.root.minsize(1040, 660)
        self.root.configure(bg="#0b1220")

        self.db = ContactDB()

        # state
        self.selected_id = None
        self.current_sort_col = "name"
        self.current_sort_asc = True

        self._build_layout()
        self._build_sidebar()
        self._build_content()
        self.show_dashboard()

    # ------------------- Layout -------------------
    def _build_layout(self):
        self.title_label = tk.Label(
            self.root, text="📞 Contact Manager",
            font=("Segoe UI Semibold", 26), bg="#0b1220", fg="#67e8f9"
        )
        self.title_label.pack(side="top", fill="x", pady=(14, 4))

        self.body = tk.Frame(self.root, bg="#0b1220")
        self.body.pack(fill="both", expand=True, padx=14, pady=10)

        self.sidebar = tk.Frame(self.body, bg="#0f172a", width=270, bd=0, highlightthickness=0)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)

        self.content = tk.Frame(self.body, bg="#0b1220")
        self.content.pack(side="right", fill="both", expand=True)

    # ------------------- Sidebar -------------------
    def _build_sidebar(self):
        def nav_button(text, cmd, emoji=""):
            btn = tk.Button(
                self.sidebar,
                text=f"{emoji}  {text}",
                font=("Segoe UI", 13, "bold"),
                bg="#1e293b", fg="#e2e8f0",
                activebackground="#334155", activeforeground="#ffffff",
                bd=0, relief="flat", padx=16, pady=12,
                command=cmd, anchor="w"
            )
            btn.pack(fill="x", padx=12, pady=6)
            def on_enter(e): btn.configure(bg="#2a384e")
            def on_leave(e): btn.configure(bg="#1e293b")
            btn.bind("<Enter>", on_enter)
            btn.bind("<Leave>", on_leave)
            return btn

        hdr = tk.Label(self.sidebar, text="Navigation", font=("Segoe UI", 12, "bold"),
                       bg="#0f172a", fg="#94a3b8")
        hdr.pack(anchor="w", padx=16, pady=(14, 8))

        nav_button("Dashboard", self.show_dashboard, "🏠")
        nav_button("Add Contact", self.show_add, "➕")
        nav_button("View All", self.show_view, "📋")
        nav_button("Search", self.show_search, "🔍")
        nav_button("Update", self.show_update, "✏️")
        nav_button("Delete", self.show_delete, "🗑")

        tk.Label(self.sidebar, bg="#0f172a").pack(pady=6)

        # Favorites quick filter
        self.show_favs_var = tk.IntVar(value=0)
        chk = tk.Checkbutton(
            self.sidebar, text="Show Favorites Only ⭐", variable=self.show_favs_var,
            bg="#0f172a", fg="#e2e8f0", activebackground="#0f172a",
            selectcolor="#0f172a", font=("Segoe UI", 11), command=self._refresh_if_viewing_tables
        )
        chk.pack(anchor="w", padx=16, pady=(0, 6))

        # Export / Import
        tk.Label(self.sidebar, text="Data", font=("Segoe UI", 12, "bold"),
                 bg="#0f172a", fg="#94a3b8").pack(anchor="w", padx=16, pady=(10, 4))
        nav_button("Export (CSV)", self.export_csv, "⤴️")
        nav_button("Export (JSON)", self.export_json, "⤴️")
        nav_button("Import (CSV/JSON)", self.import_data, "⤵️")

        tk.Label(self.sidebar, bg="#0f172a").pack(expand=True, fill="both")

        exit_btn = tk.Button(
            self.sidebar,
            text="❌  Exit Application",
            font=("Segoe UI", 15, "bold"),
            bg="#ef4444", fg="white",
            activebackground="#b91c1c", activeforeground="white",
            bd=0, relief="flat", padx=14, pady=14,
            command=self.root.quit
        )
        exit_btn.pack(fill="x", padx=12, pady=14)

    # ------------------- Content helpers -------------------
    def _clear_content(self):
        for w in self.content.winfo_children():
            w.destroy()

    def _card(self, parent, title, subtitle=None):
        card = tk.Frame(parent, bg="#111827", bd=0, highlightbackground="#1f2937", highlightthickness=1)
        card.pack(fill="x", padx=8, pady=6)
        tk.Label(card, text=title, font=("Segoe UI Semibold", 14), bg="#111827", fg="#e5e7eb").pack(anchor="w", padx=14, pady=(10, 2))
        if subtitle:
            tk.Label(card, text=subtitle, font=("Segoe UI", 10), bg="#111827", fg="#9ca3af").pack(anchor="w", padx=14, pady=(0, 10))
        return card

    def _build_content(self):
        pass

    # ------------------- Views -------------------
    def show_dashboard(self):
        self._clear_content()
        wrapper = tk.Frame(self.content, bg="#0b1220")
        wrapper.pack(fill="both", expand=True, padx=8, pady=8)

        title = tk.Label(wrapper, text="Welcome 👋", font=("Segoe UI Semibold", 22),
                         bg="#0b1220", fg="#a5f3fc")
        title.pack(anchor="w", pady=(0, 10))

        all_contacts = self.db.fetch_all(only_favorites=bool(self.show_favs_var.get()))
        total = len(all_contacts)
        total_fav = len([r for r in all_contacts if r[5] == 1])

        stats = tk.Frame(wrapper, bg="#0b1220")
        stats.pack(fill="x")

        def stat_box(label, value):
            box = tk.Frame(stats, bg="#111827", highlightbackground="#1f2937", highlightthickness=1)
            box.pack(side="left", padx=6, pady=6, fill="x", expand=True)
            tk.Label(box, text=label, font=("Segoe UI", 11), bg="#111827", fg="#9ca3af").pack(pady=(10, 2))
            tk.Label(box, text=value, font=("Segoe UI Black", 24), bg="#111827", fg="#f0f9ff").pack(pady=(0, 12))

        stat_box("Total Contacts", total)
        stat_box("Favorites ⭐", total_fav)
        stat_box("Unique Phones", len({c[2] for c in all_contacts}))
        stat_box("Data Source", "SQLite")

        self._card(wrapper, "Tip",
                   "Use the left sidebar to Add, View, Search, Update, or Delete contacts.\n"
                   "New: Favorites ⭐, Tags, Advanced Search, CSV/JSON Export-Import, Sorting, Merge Duplicates, and Click-to-Email/WhatsApp.")

    # ---------- Add ----------
    def show_add(self):
        self._clear_content()
        frm = tk.Frame(self.content, bg="#0b1220")
        frm.pack(fill="both", expand=True, padx=8, pady=8)

        tk.Label(frm, text="➕ Add Contact", font=("Segoe UI Semibold", 20),
                 bg="#0b1220", fg="#a7f3d0").pack(anchor="w", pady=(0, 10))

        form = self._card(frm, "Contact Details")
        grid = tk.Frame(form, bg="#111827")
        grid.pack(fill="x", padx=14, pady=10)

        self.add_name = self._labeled_entry(grid, "Name", 0)
        self.add_phone = self._labeled_entry(grid, "Phone", 1)
        self.add_email = self._labeled_entry(grid, "Email", 2)
        self.add_address = self._labeled_entry(grid, "Address", 3, width=60)
        self.add_tags = self._labeled_entry(grid, "Tags (comma-separated)", 4, width=60)
        # favorite checkbox
        self.add_fav_var = tk.IntVar(value=0)
        tk.Checkbutton(grid, text="Mark as Favorite ⭐", variable=self.add_fav_var,
                       bg="#111827", fg="#e5e7eb", selectcolor="#111827").grid(row=5, column=1, sticky="w", pady=6)

        tk.Button(form, text="💾 Save", font=("Segoe UI", 12, "bold"),
                  bg="#22c55e", fg="white", activebackground="#16a34a",
                  bd=0, padx=14, pady=10, command=self._add_contact_action).pack(padx=14, pady=(0, 14), anchor="e")

    def _labeled_entry(self, parent, label, row, width=40):
        tk.Label(parent, text=f"{label}:", font=("Segoe UI", 11), bg="#111827", fg="#e5e7eb").grid(row=row, column=0, sticky="w", padx=(0, 10), pady=6)
        entry = tk.Entry(parent, font=("Segoe UI", 11), width=width, bg="#0b1220", fg="#e5e7eb", insertbackground="white", relief="flat")
        entry.grid(row=row, column=1, sticky="we", pady=6)
        parent.grid_columnconfigure(1, weight=1)
        return entry

    def _add_contact_action(self):
        name = self.add_name.get().strip()
        phone = self.add_phone.get().strip()
        email = self.add_email.get().strip()
        address = self.add_address.get().strip()
        tags = self.add_tags.get().strip()
        favorite = int(self.add_fav_var.get())
        if not name or not phone:
            messagebox.showwarning("Missing Info", "Name and Phone are required.")
            return

        # duplicate check
        dupes = self.db.find_potential_duplicates(name, email)
        if dupes:
            if messagebox.askyesno("Possible Duplicates",
                                   "Similar contact(s) found. Do you want to review & merge before saving?"):
                self._open_merge_tool(pending_new={"name": name, "phone": phone, "email": email, "address": address, "favorite": favorite, "tags": tags})
                return

        ok, msg = self.db.add_contact(name, phone, email, address, favorite, tags)
        if ok:
            messagebox.showinfo("Success", "Contact saved.")
            for e in (self.add_name, self.add_phone, self.add_email, self.add_address, self.add_tags):
                e.delete(0, tk.END)
            self.add_fav_var.set(0)
        else:
            messagebox.showerror("Error", msg)

    # ---------- View ----------
    def show_view(self):
        self._clear_content()
        frm = tk.Frame(self.content, bg="#0b1220")
        frm.pack(fill="both", expand=True, padx=8, pady=8)

        tk.Label(frm, text="📋 All Contacts", font=("Segoe UI Semibold", 20),
                 bg="#0b1220", fg="#fde68a").pack(anchor="w", pady=(0, 10))

        # Sort controls
        sort_card = self._card(frm, "Sorting")
        row = tk.Frame(sort_card, bg="#111827")
        row.pack(fill="x", padx=14, pady=10)

        tk.Label(row, text="Sort by:", font=("Segoe UI", 11), bg="#111827", fg="#e5e7eb").grid(row=0, column=0, padx=(0,8))
        self.sort_field = ttk.Combobox(row, state="readonly", values=["name","phone","email","address","favorite","tags","created_at","id"], width=18)
        self.sort_field.set(self.current_sort_col)
        self.sort_field.grid(row=0, column=1, padx=(0,12))
        self.sort_dir = ttk.Combobox(row, state="readonly", values=["Ascending","Descending"], width=12)
        self.sort_dir.set("Ascending" if self.current_sort_asc else "Descending")
        self.sort_dir.grid(row=0, column=2, padx=(0,12))
        ttk.Button(row, text="Apply", command=self._apply_sort_view).grid(row=0, column=3)

        table_card = self._card(frm, "Saved Contacts", "Click column headers to sort • Double-click a row to load into Update • Right-click for actions")
        table_frame = tk.Frame(table_card, bg="#111827")
        table_frame.pack(fill="both", expand=True, padx=12, pady=12)

        self.tree = self._build_tree(table_frame, with_created=True)
        self._populate_tree(self.db.fetch_all(only_favorites=bool(self.show_favs_var.get()),
                                              order_by=self.current_sort_col, ascending=self.current_sort_asc))
        self.tree.bind("<Double-1>", self._on_tree_double_click)
        self._attach_tree_context_menu(self.tree)

    def _apply_sort_view(self):
        self.current_sort_col = self.sort_field.get()
        self.current_sort_asc = self.sort_dir.get() == "Ascending"
        self._refresh_if_viewing_tables()

    def _build_tree(self, parent, with_created=False):
        style = ttk.Style()
        style.configure("Treeview", background="#0b1220", fieldbackground="#0b1220", foreground="#e5e7eb", rowheight=28, font=("Segoe UI", 10))
        style.configure("Treeview.Heading", font=("Segoe UI Semibold", 10), background="#1f2937", foreground="#e5e7eb")
        style.map("Treeview", background=[("selected", "#334155")])

        cols = ("id", "name", "phone", "email", "address", "favorite", "tags")
        if with_created:
            cols += ("created_at",)

        tree = ttk.Treeview(parent, columns=cols, show="headings", selectmode="browse")
        headings = {
            "id":"ID", "name":"Name", "phone":"Phone", "email":"Email", "address":"Address", "favorite":"⭐", "tags":"Tags", "created_at":"Created"
        }
        widths = {
            "id":60, "name":200, "phone":140, "email":220, "address":320, "favorite":60, "tags":180, "created_at":160
        }
        anchors = {"id":"center","favorite":"center"}

        for c in cols:
            tree.heading(c, text=headings[c], command=lambda col=c: self._tree_sort_by(col))
            tree.column(c, width=widths[c], anchor=anchors.get(c,"w"))

        vsb = ttk.Scrollbar(parent, orient="vertical", command=tree.yview)
        hsb = ttk.Scrollbar(parent, orient="horizontal", command=tree.xview)
        tree.configure(yscroll=vsb.set, xscroll=hsb.set)

        tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        parent.grid_rowconfigure(0, weight=1)
        parent.grid_columnconfigure(0, weight=1)
        return tree

    def _tree_sort_by(self, col):
        # toggle sort if clicking same col
        if self.current_sort_col == col:
            self.current_sort_asc = not self.current_sort_asc
        else:
            self.current_sort_col = col
            self.current_sort_asc = True
        self._refresh_if_viewing_tables()

    def _populate_tree(self, rows):
        for r in getattr(self, "tree", []).get_children():
            self.tree.delete(r)
        for rid, name, phone, email, address, fav, tags, created in rows:
            star = "⭐" if fav else ""
            self.tree.insert("", "end", values=(rid, name, phone, email, address, star, tags, created if hasattr(self, "tree") and "created_at" in self.tree["columns"] else None))

    def _on_tree_double_click(self, _event):
        sel = self.tree.selection()
        if not sel:
            return
        values = self.tree.item(sel[0], "values")
        self.selected_id = int(values[0])
        self.show_update(prefill=(values[1], values[2], values[3], values[4], 1 if values[5] == "⭐" else 0, values[6]))

    def _attach_tree_context_menu(self, tree):
        menu = tk.Menu(tree, tearoff=0, bg="#1f2937", fg="#e5e7eb")
        menu.add_command(label="Copy Phone", command=lambda: self._copy_selected(tree, idx=2))
        menu.add_command(label="Copy Email", command=lambda: self._copy_selected(tree, idx=3))
        menu.add_separator()
        menu.add_command(label="Open Email", command=lambda: self._open_email_selected(tree))
        menu.add_command(label="Open WhatsApp Web", command=lambda: self._open_whatsapp_selected(tree))
        menu.add_separator()
        menu.add_command(label="Toggle Favorite ⭐", command=lambda: self._toggle_favorite_selected(tree))

        def do_popup(event):
            try:
                tree.selection_set(tree.identify_row(event.y))
                menu.tk_popup(event.x_root, event.y_root)
            finally:
                menu.grab_release()
        tree.bind("<Button-3>", do_popup)

    def _copy_selected(self, tree, idx):
        sel = tree.selection()
        if not sel: return
        val = tree.item(sel[0], "values")[idx]
        self.root.clipboard_clear()
        self.root.clipboard_append(val or "")
        messagebox.showinfo("Copied", f"Copied: {val}")

    def _open_email_selected(self, tree):
        sel = tree.selection()
        if not sel: return
        email = tree.item(sel[0], "values")[3]
        if email:
            webbrowser.open(f"mailto:{email}")
        else:
            messagebox.showinfo("Email", "No email set for this contact.")

    def _open_whatsapp_selected(self, tree):
        sel = tree.selection()
        if not sel: return
        phone = tree.item(sel[0], "values")[2]
        if phone:
            # WhatsApp Web pattern (user may need to include country code)
            webbrowser.open(f"https://wa.me/{phone}")
        else:
            messagebox.showinfo("WhatsApp", "No phone set for this contact.")

    def _toggle_favorite_selected(self, tree):
        sel = tree.selection()
        if not sel: return
        vals = tree.item(sel[0], "values")
        cid = int(vals[0])
        is_star = vals[5] == "⭐"
        # fetch existing fields
        # use update with flipped favorite
        rows = [r for r in self.db.fetch_all() if r[0] == cid]
        if not rows: return
        rid, name, phone, email, address, fav, tags, created = rows[0]
        self.db.update_contact(cid, name, phone, email, address, 0 if is_star else 1, tags)
        self._refresh_if_viewing_tables()

    # ---------- Search ----------
    def show_search(self):
        self._clear_content()
        frm = tk.Frame(self.content, bg="#0b1220")
        frm.pack(fill="both", expand=True, padx=8, pady=8)

        tk.Label(frm, text="🔍 Advanced Search", font=("Segoe UI Semibold", 20),
                 bg="#0b1220", fg="#c4b5fd").pack(anchor="w", pady=(0, 10))

        card = self._card(frm, "Find contacts with filters")
        row = tk.Frame(card, bg="#111827")
        row.pack(fill="x", padx=14, pady=12)

        tk.Label(row, text="Field:", font=("Segoe UI", 11), bg="#111827", fg="#e5e7eb").grid(row=0, column=0, padx=(0, 10))
        self.search_field = ttk.Combobox(row, state="readonly",
                                         values=["All","Name","Phone","Email","Address","Tags"], width=14)
        self.search_field.set("All")
        self.search_field.grid(row=0, column=1, padx=(0, 12))

        tk.Label(row, text="Match:", font=("Segoe UI", 11), bg="#111827", fg="#e5e7eb").grid(row=0, column=2)
        self.match_type = ttk.Combobox(row, state="readonly",
                                       values=["contains","starts","exact"], width=10)
        self.match_type.set("contains")
        self.match_type.grid(row=0, column=3, padx=(6, 12))

        tk.Label(row, text="Query:", font=("Segoe UI", 11), bg="#111827", fg="#e5e7eb").grid(row=0, column=4)
        self.search_entry = tk.Entry(row, font=("Segoe UI", 11), width=34, bg="#0b1220", fg="#e5e7eb", insertbackground="white", relief="flat")
        self.search_entry.grid(row=0, column=5, sticky="we")
        row.grid_columnconfigure(5, weight=1)

        self.live_var = tk.IntVar(value=1)
        tk.Checkbutton(row, text="Live filter", variable=self.live_var,
                       bg="#111827", fg="#e5e7eb", selectcolor="#111827").grid(row=0, column=6, padx=(12,0))

        tk.Button(card, text="Search", font=("Segoe UI", 11, "bold"), bg="#3b82f6", fg="white",
                  activebackground="#1d4ed8", bd=0, padx=12, pady=8,
                  command=self._perform_search).pack(anchor="e", padx=14, pady=(0, 12))

        table_frame = tk.Frame(card, bg="#111827")
        table_frame.pack(fill="both", expand=True, padx=12, pady=12)
        self.search_tree = self._build_tree(table_frame, with_created=False)

        # live search binding
        def on_key(_e):
            if self.live_var.get():
                self._perform_search()
        self.search_entry.bind("<KeyRelease>", on_key)

    def _perform_search(self):
        q = self.search_entry.get().strip()
        field = self.search_field.get()
        mtype = self.match_type.get()
        rows = self.db.search(field, q, match_type=mtype,
                              only_favorites=bool(self.show_favs_var.get()),
                              order_by=self.current_sort_col, ascending=self.current_sort_asc) if q else []
        for r in getattr(self, "search_tree", []).get_children():
            self.search_tree.delete(r)
        for rid, name, phone, email, address, fav, tags, created in rows:
            self.search_tree.insert("", "end", values=(rid, name, phone, email, address, "⭐" if fav else "", tags))

        if q and not rows:
            messagebox.showinfo("No Results", "No matching contacts found.")

    # ---------- Update ----------
    def show_update(self, prefill=None):
        self._clear_content()
        frm = tk.Frame(self.content, bg="#0b1220")
        frm.pack(fill="both", expand=True, padx=8, pady=8)

        tk.Label(frm, text="✏️ Update Contact", font=("Segoe UI Semibold", 20),
                 bg="#0b1220", fg="#fca5a5").pack(anchor="w", pady=(0, 10))

        card = self._card(frm, "Select a contact from 'View All' or Search (double-click), or manually fill ID and fields.")
        grid = tk.Frame(card, bg="#111827")
        grid.pack(fill="x", padx=14, pady=10)

        tk.Label(grid, text="Contact ID:", font=("Segoe UI", 11), bg="#111827", fg="#e5e7eb").grid(row=0, column=0, sticky="w", padx=(0, 10), pady=6)
        self.upd_id_entry = tk.Entry(grid, font=("Segoe UI", 11), width=15, bg="#0b1220", fg="#e5e7eb", relief="flat", insertbackground="white")
        self.upd_id_entry.grid(row=0, column=1, sticky="w", pady=6)

        self.upd_name = self._labeled_entry(grid, "Name", 1)
        self.upd_phone = self._labeled_entry(grid, "Phone", 2)
        self.upd_email = self._labeled_entry(grid, "Email", 3)
        self.upd_address = self._labeled_entry(grid, "Address", 4, width=60)
        self.upd_tags = self._labeled_entry(grid, "Tags", 5, width=60)

        self.upd_fav_var = tk.IntVar(value=0)
        tk.Checkbutton(grid, text="Favorite ⭐", variable=self.upd_fav_var,
                       bg="#111827", fg="#e5e7eb", selectcolor="#111827").grid(row=6, column=1, sticky="w", pady=6)

        if prefill:
            self.upd_name.insert(0, prefill[0] or "")
            self.upd_phone.insert(0, prefill[1] or "")
            self.upd_email.insert(0, prefill[2] or "")
            self.upd_address.insert(0, prefill[3] or "")
            self.upd_fav_var.set(int(prefill[4] or 0))
            self.upd_tags.insert(0, prefill[5] or "")
            if self.selected_id:
                self.upd_id_entry.insert(0, str(self.selected_id))

        tk.Button(card, text="💾 Save Changes", font=("Segoe UI", 12, "bold"),
                  bg="#f59e0b", fg="black", activebackground="#d97706",
                  bd=0, padx=14, pady=10, command=self._update_action).pack(padx=14, pady=(0, 14), anchor="e")

        # Quick actions card
        qa = self._card(frm, "Quick Actions")
        qaf = tk.Frame(qa, bg="#111827")
        qaf.pack(fill="x", padx=14, pady=10)
        ttk.Button(qaf, text="Open Email", command=lambda: webbrowser.open(f"mailto:{self.upd_email.get()}") if self.upd_email.get().strip() else messagebox.showinfo("Email","Enter/Load an email first.")).pack(side="left", padx=(0,10))
        ttk.Button(qaf, text="Open WhatsApp Web", command=lambda: webbrowser.open(f"https://wa.me/{self.upd_phone.get().strip()}") if self.upd_phone.get().strip() else messagebox.showinfo("WhatsApp","Enter/Load a phone first.")).pack(side="left")

    def _update_action(self):
        cid = self.selected_id
        if not cid:
            typed = self.upd_id_entry.get().strip()
            if typed.isdigit():
                cid = int(typed)
        if not cid:
            messagebox.showwarning("No Contact Selected", "Please select a contact from 'View All' (double-click) or enter a valid Contact ID.")
            return

        name = self.upd_name.get().strip()
        phone = self.upd_phone.get().strip()
        email = self.upd_email.get().strip()
        address = self.upd_address.get().strip()
        favorite = int(self.upd_fav_var.get())
        tags = self.upd_tags.get().strip()
        if not name or not phone:
            messagebox.showwarning("Missing Info", "Name and Phone are required.")
            return

        # duplicate check (excluding the same id)
        dupes = [d for d in self.db.find_potential_duplicates(name, email) if d[0] != cid]
        if dupes:
            if messagebox.askyesno("Possible Duplicates", "Similar contact(s) found. Review & merge first?"):
                # load current as "new" baseline to merge
                self._open_merge_tool(existing_id=cid)
                return

        ok, msg = self.db.update_contact(cid, name, phone, email, address, favorite, tags)
        if ok:
            messagebox.showinfo("Updated", "Contact updated successfully.")
        else:
            messagebox.showerror("Error", msg)

    # ---------- Delete ----------
    def show_delete(self):
        self._clear_content()
        frm = tk.Frame(self.content, bg="#0b1220")
        frm.pack(fill="both", expand=True, padx=8, pady=8)

        tk.Label(frm, text="🗑 Delete Contact", font=("Segoe UI Semibold", 20),
                 bg="#0b1220", fg="#f87171").pack(anchor="w", pady=(0, 10))

        card = self._card(frm, "Select a contact to delete from the table")
        table_frame = tk.Frame(card, bg="#111827")
        table_frame.pack(fill="both", expand=True, padx=12, pady=12)

        self.del_tree = self._build_tree(table_frame, with_created=False)
        self._populate_generic(self.del_tree, self.db.fetch_all(only_favorites=bool(self.show_favs_var.get()),
                                                                order_by=self.current_sort_col, ascending=self.current_sort_asc))

        tk.Button(card, text="Delete Selected", font=("Segoe UI", 12, "bold"),
                  bg="#ef4444", fg="white", activebackground="#b91c1c",
                  bd=0, padx=14, pady=10, command=self._delete_selected).pack(padx=14, pady=(0, 14), anchor="e")

    def _populate_generic(self, tree, rows):
        for r in tree.get_children():
            tree.delete(r)
        for rid, name, phone, email, address, fav, tags, created in rows:
            tree.insert("", "end", values=(rid, name, phone, email, address, "⭐" if fav else "", tags))

    def _delete_selected(self):
        sel = self.del_tree.selection()
        if not sel:
            messagebox.showwarning("Select", "Please select a contact to delete.")
            return
        values = self.del_tree.item(sel[0], "values")
        cid, name = int(values[0]), values[1]
        if messagebox.askyesno("Confirm Delete", f"Delete contact '{name}' (ID {cid})?"):
            self.db.delete_contact(cid)
            self._populate_generic(self.del_tree, self.db.fetch_all(order_by=self.current_sort_col, ascending=self.current_sort_asc))
            messagebox.showinfo("Deleted", "Contact removed.")

    # ---------- Merge Tool (simple) ----------
    def _open_merge_tool(self, existing_id=None, pending_new=None):
        """
        existing_id: open with a specific contact selected for merging
        pending_new: dict with a brand-new entry to possibly merge before add
        """
        top = tk.Toplevel(self.root)
        top.title("Merge Duplicates")
        top.configure(bg="#0b1220")
        top.geometry("880x520")

        tk.Label(top, text="Merge Duplicates", font=("Segoe UI Semibold", 18),
                 bg="#0b1220", fg="#a5f3fc").pack(anchor="w", padx=10, pady=8)

        host_frame = tk.Frame(top, bg="#0b1220")
        host_frame.pack(fill="both", expand=True, padx=10, pady=8)

        # table of possible duplicates (based on current list)
        table_card = self._card(host_frame, "Potential Duplicates", "Select two rows to merge (keep left/update with right), or merge a selection with the pending new entry.")
        table_frame = tk.Frame(table_card, bg="#111827")
        table_frame.pack(fill="both", expand=True, padx=12, pady=12)

        tree = self._build_tree(table_frame, with_created=False)
        self._populate_generic(tree, self.db.fetch_all())

        # pending new preview
        if pending_new:
            pn = pending_new
            pn_text = f"Pending New → Name: {pn['name']} | Phone: {pn['phone']} | Email: {pn.get('email','')} | Tags: {pn.get('tags','')}"
            tk.Label(table_card, text=pn_text, bg="#111827", fg="#cbd5e1", font=("Segoe UI",10)).pack(anchor="w", padx=14, pady=(0,8))

        # merge buttons
        btns = tk.Frame(table_card, bg="#111827")
        btns.pack(fill="x", padx=12, pady=(0,12))

        def merge_selected():
            sel = tree.selection()
            if len(sel) != 2:
                messagebox.showinfo("Merge", "Select exactly TWO rows to merge.\nLeft (keeper) will be the first clicked.")
                return
            vals1 = tree.item(sel[0], "values")
            vals2 = tree.item(sel[1], "values")
            self._perform_merge(int(vals1[0]), int(vals2[0]))
            self._refresh_if_viewing_tables()
            top.destroy()

        def merge_with_new():
            if not pending_new:
                messagebox.showinfo("Merge", "No pending new contact to merge with.")
                return
            sel = tree.selection()
            if len(sel) != 1:
                messagebox.showinfo("Merge", "Select ONE existing contact to merge with the pending new entry.")
                return
            existing = tree.item(sel[0], "values")
            self._merge_dict_into_id(int(existing[0]), pending_new)
            messagebox.showinfo("Merged", "Merged pending new data into selected contact.")
            top.destroy()

        def save_new_anyway():
            if not pending_new:
                top.destroy()
                return
            ok, msg = self.db.add_contact(pending_new["name"], pending_new["phone"], pending_new.get("email",""),
                                          pending_new.get("address",""), int(bool(pending_new.get("favorite",0))),
                                          pending_new.get("tags",""))
            if ok:
                messagebox.showinfo("Saved", "New contact saved.")
            else:
                messagebox.showerror("Error", msg)
            top.destroy()

        ttk.Button(btns, text="Merge Selected (keep left)", command=merge_selected).pack(side="left", padx=(0,8))
        ttk.Button(btns, text="Merge Selected with Pending New", command=merge_with_new).pack(side="left", padx=(0,8))
        ttk.Button(btns, text="Save Pending New As-Is", command=save_new_anyway).pack(side="left")

    def _perform_merge(self, keep_id, drop_id):
        # Simple merge rule: if keep field is empty, fill from drop; always keep keep_id's phone to preserve unique
        rows = {r[0]: r for r in self.db.fetch_all()}
        if keep_id not in rows or drop_id not in rows:
            messagebox.showerror("Merge", "Invalid selection.")
            return
        kr = rows[keep_id]
        dr = rows[drop_id]
        # rows: id, name, phone, email, address, favorite, tags, created
        name = kr[1] if kr[1] else dr[1]
        phone = kr[2]  # always keep
        email = kr[3] if kr[3] else dr[3]
        address = kr[4] if kr[4] else dr[4]
        favorite = kr[5] or dr[5]
        tags = (kr[6] or "")
        if dr[6]:
            tags = ",".join(sorted({t.strip() for t in (tags + "," + dr[6]).split(",") if t.strip()}))
        self.db.update_contact(keep_id, name, phone, email, address, int(bool(favorite)), tags)
        self.db.delete_contact(drop_id)
        messagebox.showinfo("Merged", f"Merged contact {drop_id} into {keep_id}.")

    def _merge_dict_into_id(self, keep_id, data):
        rows = {r[0]: r for r in self.db.fetch_all()}
        if keep_id not in rows:
            return
        kr = rows[keep_id]
        name = kr[1] if kr[1] else data.get("name","")
        phone = kr[2]  # keep
        email = kr[3] if kr[3] else data.get("email","")
        address = kr[4] if kr[4] else data.get("address","")
        favorite = kr[5] or int(bool(data.get("favorite",0)))
        tags = (kr[6] or "")
        if data.get("tags"):
            tags = ",".join(sorted({t.strip() for t in (tags + "," + data.get("tags","")).split(",") if t.strip()}))
        self.db.update_contact(keep_id, name, phone, email, address, int(bool(favorite)), tags)

    # ---------- Export / Import ----------
    def export_csv(self):
        path = filedialog.asksaveasfilename(defaultextension=".csv",
                                            filetypes=[("CSV","*.csv")],
                                            title="Export Contacts to CSV")
        if not path: return
        rows = self.db.fetch_all(order_by=self.current_sort_col, ascending=self.current_sort_asc)
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["id","name","phone","email","address","favorite","tags","created_at"])
            writer.writerows(rows)
        messagebox.showinfo("Export", f"Exported {len(rows)} contacts to CSV:\n{path}")

    def export_json(self):
        path = filedialog.asksaveasfilename(defaultextension=".json",
                                            filetypes=[("JSON","*.json")],
                                            title="Export Contacts to JSON")
        if not path: return
        rows = self.db.fetch_all(order_by=self.current_sort_col, ascending=self.current_sort_asc)
        payload = []
        for rid, name, phone, email, address, fav, tags, created in rows:
            payload.append({
                "id": rid, "name": name, "phone": phone, "email": email, "address": address,
                "favorite": int(bool(fav)), "tags": tags, "created_at": created
            })
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        messagebox.showinfo("Export", f"Exported {len(rows)} contacts to JSON:\n{path}")

    def import_data(self):
        path = filedialog.askopenfilename(filetypes=[("CSV or JSON","*.csv *.json"),("All files","*.*")],
                                          title="Import Contacts")
        if not path: return
        records = []
        try:
            if path.lower().endswith(".csv"):
                with open(path, newline="", encoding="utf-8") as f:
                    reader = csv.DictReader(f)
                    for r in reader:
                        records.append({
                            "name": r.get("name") or r.get("Name",""),
                            "phone": r.get("phone") or r.get("Phone",""),
                            "email": r.get("email") or r.get("Email",""),
                            "address": r.get("address") or r.get("Address",""),
                            "favorite": int(r.get("favorite") or r.get("Favorite",0) or 0),
                            "tags": r.get("tags") or r.get("Tags",""),
                        })
            elif path.lower().endswith(".json"):
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
                    for r in data:
                        records.append({
                            "name": r.get("name",""),
                            "phone": r.get("phone",""),
                            "email": r.get("email",""),
                            "address": r.get("address",""),
                            "favorite": int(bool(r.get("favorite",0))),
                            "tags": r.get("tags",""),
                        })
            else:
                messagebox.showerror("Import", "Unsupported file type.")
                return
        except Exception as e:
            messagebox.showerror("Import", f"Failed to read file:\n{e}")
            return

        if not records:
            messagebox.showinfo("Import", "No valid records found.")
            return

        added, updated, skipped = self.db.upsert_many(records)
        messagebox.showinfo("Import", f"Import finished.\nAdded: {added}\nUpdated: {updated}\nSkipped: {skipped}")
        self._refresh_if_viewing_tables()

    # ---------- helpers ----------
    def _refresh_if_viewing_tables(self):
        # refresh for view/search/delete if those screens are active
        # We detect by checking if a tree exists in current content and reload
        for w in self.content.winfo_children():
            # If current view has a Treeview, re-show that view to refresh
            if isinstance(w, tk.Frame):
                # heuristic: try to recall last opened major view
                # simplest: if tree attribute exists, refresh view page
                break
        # Re-render based on last opened (we don't store router, so refresh common ones)
        # Try to refresh whichever table is present
        # Priority: view -> search -> delete -> dashboard fallback
        if hasattr(self, "tree") and self._widget_in_content(self.tree):
            self.show_view()
        elif hasattr(self, "search_tree") and self._widget_in_content(self.search_tree):
            self.show_search()
        elif hasattr(self, "del_tree") and self._widget_in_content(self.del_tree):
            self.show_delete()
        else:
            self.show_dashboard()

    def _widget_in_content(self, widget):
        # checks whether widget is still contained in current content tree
        parent = widget
        while parent is not None:
            if parent is self.content:
                return True
            parent = parent.master
        return False


# ----------------------- RUN APP -----------------------
if __name__ == "__main__":
    root = tk.Tk()
    app = ContactManagerApp(root)
    root.mainloop()
