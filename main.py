import os
import sys
import time
import threading
import requests
from flask import Flask
from collections import Counter, deque
from typing import List, Tuple, Dict, Any, Optional
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackContext, CallbackQueryHandler

# ==============================
# 🌍 CONFIGURATION
# ==============================

BOT_TOKEN = os.getenv("7749310168:AAGdG4pNRBzCpTYmdxfzP4MXW05jhfPaK-w")  # Securely stored on Render
API_URL = "https://draw.ar-lottery01.com/WinGo/WinGo_30S/GetHistoryIssuePage.json?ts={}"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 10)",
    "Referer": "https://hgnice.biz"
}

# ==============================
# 🎨 COLORS (Console log)
# ==============================
class _Colors:
    RESET = "\033[0m"
    BOLD = "\033[1m"
    CYAN = "\033[96m"
    YELLOW = "\033[93m"
    MAGENTA = "\033[95m"
    GREEN = "\033[92m"
    RED = "\033[91m"

# ==============================
# ⚙️ UTILITY FUNCTIONS
# ==============================

def get_big_small(number: str) -> str:
    try:
        num = int(number)
        if 0 <= num <= 9:
            return "BIG" if num >= 5 else "SMALL"
        return "UNKNOWN"
    except ValueError:
        return "UNKNOWN"

def fetch_latest() -> List[Dict[str, Any]]:
    try:
        ts = int(time.time() * 1000)
        response = requests.get(API_URL.format(ts), headers=HEADERS, timeout=10)
        response.raise_for_status()
        data = response.json().get("data", {})
        return data.get("list", [])
    except Exception as e:
        print(f"{_Colors.RED}Fetch error: {e}{_Colors.RESET}")
        return []

# ==============================
# 🧠 SMART PREDICTOR
# ==============================

class SmartPredictor:
    def __init__(self, memory_size: int = 5000):
        self.history: deque = deque(maxlen=memory_size)
        self.pattern_memory: Counter = Counter()
        self.last_side: Optional[str] = None
        self.momentum: float = 0.0

    def learn(self, results: List[int]):
        if len(results) < 6:
            return
        side_results = [get_big_small(str(r)) for r in results]
        last5_sides = tuple(side_results[-6:-1])
        outcome = side_results[-1]
        weight = 1.0 + (len(results) / 5000) * 0.2
        self.pattern_memory[(last5_sides, outcome)] += weight

    def predict(self, last_results: List[int]) -> str:
        if len(last_results) < 5:
            return "BIG"
        side_results = [get_big_small(str(r)) for r in last_results]
        recent_pattern = tuple(side_results[-5:])
        candidates = []
        for key, count in self.pattern_memory.items():
            pattern, outcome = key
            similarity = sum(1 for a, b in zip(pattern[1:], recent_pattern[:-1]) if a == b)
            if similarity >= 3:
                candidates.append((outcome, count * (similarity / 5.0)))
        if candidates:
            score: Counter[str] = Counter()
            for out, val in candidates:
                score[out] += val
            predicted = score.most_common(1)[0][0]
            self.last_side = predicted
            return predicted
        else:
            return self._hybrid_fallback(side_results)

    def _hybrid_fallback(self, side: List[str]) -> str:
        streak = 1
        current_side = side[-1]
        for i in range(len(side) - 2, -1, -1):
            if side[i] == current_side:
                streak += 1
            else:
                break
        big_count = side.count("BIG")
        small_count = side.count("SMALL")
        bias = big_count - small_count
        bias_ratio = bias / len(side) if side else 0.0
        if streak >= 3:
            self.momentum = -0.4 if current_side == "BIG" else 0.4
            return "SMALL" if current_side == "BIG" else "BIG"
        elif abs(bias_ratio) > 0.15:
            self.momentum += bias_ratio * 0.2
            return "SMALL" if bias_ratio > 0 else "BIG"
        else:
            if abs(self.momentum) > 0.2:
                return "BIG" if self.momentum > 0 else "SMALL"
            return current_side

# ==============================
# 🤖 TELEGRAM BOT
# ==============================

ai = SmartPredictor()
last_results: List[int] = []
seen_periods = set()
prediction: Optional[Dict[str, Any]] = None
user_list = set()
wins = losses = total = 0

def build_keyboard():
    keyboard = [[InlineKeyboardButton("🎯 Get Result", callback_data="get_result")]]
    return InlineKeyboardMarkup(keyboard)

async def start(update: Update, context: CallbackContext):
    user_list.add(update.effective_user.id)
    await update.message.reply_text(
        f"🤖 Welcome to *DIABLO ML PREDICTOR v2.0*\nPowered by @BN_OWNER\n\nClick below to get prediction 👇",
        parse_mode="Markdown",
        reply_markup=build_keyboard()
    )

async def button_handler(update: Update, context: CallbackContext):
    query = update.callback_query
    await query.answer()
    if prediction:
        msg = f"🎯 *Next Period:* `{prediction['period']}`\n🔮 *Prediction:* `{prediction['prediction']}`"
    else:
        msg = "⚙️ Fetching prediction... Please wait."
    await query.edit_message_text(text=msg, parse_mode="Markdown", reply_markup=build_keyboard())

async def broadcast_result(app: Application, message: str):
    for uid in list(user_list):
        try:
            await app.bot.send_message(uid, message, parse_mode="Markdown")
        except Exception:
            continue

# ==============================
# 🔄 BACKGROUND PREDICTION LOOP
# ==============================

def prediction_loop(app: Application):
    global prediction, wins, losses, total

    print(f"{_Colors.CYAN}Starting background prediction loop...{_Colors.RESET}")

    while True:
        data = fetch_latest()
        if not data:
            time.sleep(5)
            continue

        latest = data[0]
        current_period = str(latest.get("issueNumber", ""))
        number_str = str(latest.get("number", ""))

        try:
            num = int(number_str)
            if not last_results or last_results[-1] != num:
                last_results.append(num)
                ai.learn(last_results)
        except ValueError:
            pass

        if prediction and prediction["period"] == current_period:
            side = get_big_small(number_str)
            if side != "UNKNOWN":
                win = side == prediction["prediction"]
                total += 1
                if win:
                    wins += 1
                else:
                    losses += 1
                rate = (wins / total) * 100
                status = "✅ *WIN*" if win else "❌ *LOSS*"
                msg = f"🎉 *Period:* `{current_period}`\nResult: `{side}`\n{status}\n📊 Win Rate: `{rate:.2f}%`"
                print(f"{_Colors.GREEN if win else _Colors.RED}{msg}{_Colors.RESET}")
                app.create_task(broadcast_result(app, msg))
                prediction = None

        if not prediction and current_period not in seen_periods:
            seen_periods.add(current_period)
            try:
                next_period = str(int(current_period) + 1)
            except:
                time.sleep(3)
                continue
            next_pred = ai.predict(last_results)
            prediction = {"period": next_period, "prediction": next_pred}
            msg = f"🧠 *Next Period:* `{next_period}`\n🔮 *Prediction:* `{next_pred}`"
            app.create_task(broadcast_result(app, msg))
            print(f"{_Colors.YELLOW}{msg}{_Colors.RESET}")

        time.sleep(3)

# ==============================
# 🌐 KEEP-ALIVE WEB SERVER
# ==============================

app_flask = Flask(__name__)

@app_flask.route('/')
def home():
    return "🧠 DIABLO ML Predictor Bot is Online!"

def run_web():
    app_flask.run(host="0.0.0.0", port=8080)

# ==============================
# 🚀 MAIN
# ==============================

def main():
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(button_handler))
    threading.Thread(target=prediction_loop, args=(app,), daemon=True).start()
    threading.Thread(target=run_web, daemon=True).start()
    print(f"{_Colors.GREEN}✅ DIABLO ML Telegram Bot Started! Running Online...{_Colors.RESET}")
    app.run_polling()

if __name__ == "__main__":
    main()