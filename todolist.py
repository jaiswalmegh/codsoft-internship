import tkinter as tk
from tkinter import messagebox, simpledialog
import datetime
import threading
import os

TASK_FILE = "tasks.txt"

class ToDoApp:
    def __init__(self, root):
        self.root = root
        self.root.title("To-Do List with Reminders")
        self.tasks = []

        self.frame = tk.Frame(root, bg="#f0f8ff", padx=20, pady=20)
        self.frame.pack(padx=10, pady=10)

        self.title_label = tk.Label(self.frame, text="To-Do List", font=("Arial", 18, "bold"), bg="#f0f8ff")
        self.title_label.pack()

        self.task_listbox = tk.Listbox(self.frame, width=50, height=10, font=("Arial", 12))
        self.task_listbox.pack(pady=10)

        self.entry = tk.Entry(self.frame, font=("Arial", 12), width=35)
        self.entry.pack(pady=5)

        self.button_frame = tk.Frame(self.frame, bg="#f0f8ff")
        self.button_frame.pack()

        tk.Button(self.button_frame, text="Add Task", command=self.add_task, bg="#c1f0c1").grid(row=0, column=0, padx=5)
        tk.Button(self.button_frame, text="Delete Task", command=self.delete_task, bg="#f08080").grid(row=0, column=1, padx=5)
        tk.Button(self.button_frame, text="Mark Done", command=self.mark_done, bg="#fdfd96").grid(row=0, column=2, padx=5)
        tk.Button(self.button_frame, text="Set Reminder", command=self.set_reminder, bg="#add8e6").grid(row=0, column=3, padx=5)

        self.status_label = tk.Label(self.frame, text="", fg="green", bg="#f0f8ff", font=("Arial", 10, "italic"))
        self.status_label.pack()

        self.load_tasks()

    def add_task(self):
        task = self.entry.get().strip()
        if task:
            self.tasks.append((task, False))  # (task_text, is_done)
            self.entry.delete(0, tk.END)
            self.update_listbox()
            self.save_tasks()
        else:
            messagebox.showwarning("Empty", "Task cannot be empty.")

    def delete_task(self):
        try:
            index = self.task_listbox.curselection()[0]
            del self.tasks[index]
            self.update_listbox()
            self.save_tasks()
        except IndexError:
            messagebox.showwarning("Select Task", "Please select a task to delete.")

    def mark_done(self):
        try:
            index = self.task_listbox.curselection()[0]
            task, _ = self.tasks[index]
            self.tasks[index] = (task, True)
            self.update_listbox()
            self.save_tasks()
        except IndexError:
            messagebox.showwarning("Select Task", "Please select a task to mark as done.")

    def set_reminder(self):
        try:
            index = self.task_listbox.curselection()[0]
            time_input = simpledialog.askstring("Reminder", "Enter reminder time (HH:MM 24hr format):")
            if time_input:
                try:
                    reminder_time = datetime.datetime.strptime(time_input, "%H:%M").time()
                    task_text = self.tasks[index][0]
                    threading.Thread(target=self.reminder_thread, args=(reminder_time, task_text), daemon=True).start()
                    self.status_label.config(text=f"Reminder set for '{task_text}' at {reminder_time.strftime('%H:%M')}")
                except ValueError:
                    messagebox.showerror("Invalid Time", "Time format must be HH:MM (24-hour).")
        except IndexError:
            messagebox.showwarning("Select Task", "Please select a task to set reminder.")

    def reminder_thread(self, reminder_time, task_text):
        while True:
            now = datetime.datetime.now().time()
            if now >= reminder_time:
                messagebox.showinfo("Reminder!", f"Reminder for task:\n{task_text}")
                break

    def update_listbox(self):
        self.task_listbox.delete(0, tk.END)
        for task, done in self.tasks:
            display = f"[Done] {task}" if done else task
            self.task_listbox.insert(tk.END, display)

    def save_tasks(self):
        with open(TASK_FILE, "w") as f:
            for task, done in self.tasks:
                f.write(f"{task}|{done}\n")

    def load_tasks(self):
        if os.path.exists(TASK_FILE):
            with open(TASK_FILE, "r") as f:
                for line in f:
                    task, done = line.strip().split("|")
                    self.tasks.append((task, done == "True"))
            self.update_listbox()

# Run the app
if __name__ == "__main__":
    root = tk.Tk()
    app = ToDoApp(root)
    root.mainloop()
