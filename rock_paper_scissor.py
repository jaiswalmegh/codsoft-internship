import customtkinter as ctk
import tkinter as tk
import random
import time
import threading
from playsound import playsound

# -------------------- GAME DATA --------------------
choices = ["Rock", "Paper", "Scissors"]
rules = {
    "Rock": ["Scissors"],
    "Paper": ["Rock"],
    "Scissors": ["Paper"]
}

player_score = 0
computer_score = 0
max_score = 5
games_played = 0
games_won = 0
games_lost = 0
games_tied = 0

# -------------------- APP SETUP --------------------
ctk.set_appearance_mode("light")  # can be toggled to "dark"
ctk.set_default_color_theme("blue")

root = ctk.CTk()
root.title("⚡ Rock-Paper-Scissors ⚡")
root.geometry("900x650")

frames = {}

def switch_frame(frame_name):
    for f in frames.values():
        f.pack_forget()
    frames[frame_name].pack(fill="both", expand=True)

def animated_text(label, text, delay=70):
    def run():
        label.configure(text="")
        for ch in text:
            label.configure(text=label.cget("text") + ch)
            time.sleep(delay / 1000)
    threading.Thread(target=run, daemon=True).start()

def play_sound(path):
    threading.Thread(target=lambda: playsound(path), daemon=True).start()

# -------------------- WELCOME --------------------
def show_welcome():
    switch_frame("welcome")
    lbl = ctk.CTkLabel(frames["welcome"], text="", font=("Arial Black", 36))
    lbl.pack(pady=200)
    animated_text(lbl, "🎮 Welcome to Rock-Paper-Scissors!", 80)
    root.after(3000, show_menu)

# -------------------- MENU --------------------
def show_menu():
    switch_frame("menu")
    for widget in frames["menu"].winfo_children():
        widget.destroy()

    ctk.CTkLabel(frames["menu"], text="MAIN MENU", font=("Arial Black", 32)).pack(pady=40)

    ctk.CTkButton(frames["menu"], text="▶ Start Game", font=("Arial", 22, "bold"),
                  command=show_score_selection, width=300, height=50).pack(pady=20)

    ctk.CTkButton(frames["menu"], text="📊 Statistics", font=("Arial", 22, "bold"),
                  command=show_stats, width=300, height=50).pack(pady=20)

    ctk.CTkButton(frames["menu"], text="🌞/🌙 Toggle Theme", font=("Arial", 22, "bold"),
                  command=toggle_theme, width=300, height=50).pack(pady=20)

    ctk.CTkButton(frames["menu"], text="❌ Exit", font=("Arial", 22, "bold"),
                  fg_color="red", hover_color="#800000", command=root.quit, width=300, height=50).pack(pady=20)

# -------------------- THEME --------------------
def toggle_theme():
    current = ctk.get_appearance_mode()
    ctk.set_appearance_mode("dark" if current == "Light" else "light")

# -------------------- STATS --------------------
def show_stats():
    switch_frame("stats")
    for widget in frames["stats"].winfo_children():
        widget.destroy()

    text = (
        f"📊 Games Played: {games_played}\n\n"
        f"🏆 Games Won: {games_won}\n"
        f"💔 Games Lost: {games_lost}\n"
        f"🤝 Games Tied: {games_tied}\n"
    )
    ctk.CTkLabel(frames["stats"], text="STATISTICS", font=("Arial Black", 30)).pack(pady=30)
    ctk.CTkLabel(frames["stats"], text=text, font=("Arial", 20)).pack(pady=40)
    ctk.CTkButton(frames["stats"], text="🔙 Back to Menu", font=("Arial", 20, "bold"), command=show_menu).pack(pady=20)

# -------------------- SCORE SELECTION --------------------
def show_score_selection():
    switch_frame("score")
    for widget in frames["score"].winfo_children():
        widget.destroy()

    ctk.CTkLabel(frames["score"], text="🎯 Select Max Score to Win", font=("Arial Black", 28)).pack(pady=60)
    for score in [3, 5, 10]:
        ctk.CTkButton(frames["score"], text=f"First to {score}", font=("Arial", 22, "bold"),
                      command=lambda s=score: start_game(s), width=300, height=60).pack(pady=20)

# -------------------- GAME --------------------
def start_game(selected_score):
    global max_score, player_score, computer_score
    max_score = selected_score
    player_score = computer_score = 0
    update_game_screen()
    switch_frame("game")

def update_game_screen():
    for widget in frames["game"].winfo_children():
        widget.destroy()

    ctk.CTkLabel(frames["game"], text=f"First to {max_score} points wins!",
                 font=("Arial Black", 24)).pack(pady=20)

    score_lbl = ctk.CTkLabel(frames["game"], text=f"Player: {player_score}   Computer: {computer_score}",
                             font=("Arial", 20))
    score_lbl.pack(pady=10)

    result_lbl = ctk.CTkLabel(frames["game"], text="", font=("Arial", 18))
    result_lbl.pack(pady=20)

    def make_move(player_choice):
        global player_score, computer_score, games_played, games_won, games_lost, games_tied

        computer_choice = random.choice(choices)
        play_sound("click.mp3")  # add your sound file path here

        if player_choice == computer_choice:
            result = f"🤝 It's a tie! Both chose {player_choice}"
            games_tied += 1
        elif computer_choice in rules[player_choice]:
            result = f"🎉 You win this round! {player_choice} beats {computer_choice}"
            player_score += 1
        else:
            result = f"💔 You lose this round! {computer_choice} beats {player_choice}"
            computer_score += 1

        score_lbl.configure(text=f"Player: {player_score}   Computer: {computer_score}")
        result_lbl.configure(text=result)

        if player_score >= max_score:
            games_played += 1; games_won += 1
            show_end("win")
        elif computer_score >= max_score:
            games_played += 1; games_lost += 1
            show_end("lose")

    for ch, emoji in zip(choices, ["🪨 Rock", "📄 Paper", "✂️ Scissors"]):
        ctk.CTkButton(frames["game"], text=emoji, font=("Arial", 20, "bold"),
                      width=250, height=60, command=lambda c=ch: make_move(c)).pack(pady=15)

# -------------------- END --------------------
def show_end(status):
    switch_frame("end")
    for widget in frames["end"].winfo_children():
        widget.destroy()

    msg = "🎉 Congratulations! You won the game!" if status == "win" else "😢 Sorry, you lost. Try again!"
    color = "green" if status == "win" else "red"

    lbl = ctk.CTkLabel(frames["end"], text="", font=("Arial Black", 28), text_color=color)
    lbl.pack(pady=180)
    animated_text(lbl, msg, 70)

    ctk.CTkButton(frames["end"], text="🔁 Play Again", font=("Arial", 22, "bold"),
                  width=300, height=60, command=show_menu).pack(pady=30)

# -------------------- FRAMES --------------------
frames["welcome"] = ctk.CTkFrame(root)
frames["menu"] = ctk.CTkFrame(root)
frames["score"] = ctk.CTkFrame(root)
frames["game"] = ctk.CTkFrame(root)
frames["end"] = ctk.CTkFrame(root)
frames["stats"] = ctk.CTkFrame(root)

# -------------------- RUN APP --------------------
show_welcome()
root.mainloop()
