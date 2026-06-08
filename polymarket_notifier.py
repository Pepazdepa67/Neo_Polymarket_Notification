#!/usr/bin/env python3
"""
Polymarket Wallet Position Notifier with Telegram bot commands.
"""

import json
import time
import requests
import threading
from datetime import datetime, timezone

# --- CONFIG ---
TELEGRAM_TOKEN = "8940623284:AAECqSO5IqxSj5pethQJ21IqQi_gyJtYS1U"
TELEGRAM_CHAT_ID = "1610933579"
WALLET = "0x6297b93ea37ff92a57fd636410f3b71ebf74517e"
SEEN_FILE = "seen_trades.json"
STATE_FILE = "state.json"

ACTIVITY_API = f"https://data-api.polymarket.com/activity?user={WALLET}&limit=50&type=TRADE"
POSITIONS_API = f"https://data-api.polymarket.com/positions?user={WALLET}&sizeThreshold=.1"

# --- STATE ---
state = {
    "paused": False,
    "interval": 15 * 60,  # seconds
    "last_trade": None,
    "started_at": None,
}

def load_state():
    global state
    try:
        with open(STATE_FILE, "r") as f:
            saved = json.load(f)
            state.update(saved)
    except (FileNotFoundError, json.JSONDecodeError):
        pass

def save_state():
    with open(STATE_FILE, "w") as f:
        json.dump(state, f)

def load_seen():
    try:
        with open(SEEN_FILE, "r") as f:
            return set(json.load(f))
    except (FileNotFoundError, json.JSONDecodeError):
        return set()

def save_seen(seen):
    with open(SEEN_FILE, "w") as f:
        json.dump(list(seen), f)

def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

def send_telegram(message, chat_id=None):
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    payload = {
        "chat_id": chat_id or TELEGRAM_CHAT_ID,
        "text": message,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    try:
        r = requests.post(url, json=payload, timeout=10)
        r.raise_for_status()
    except Exception as e:
        print(f"[{now()}] Failed to send Telegram message: {e}")

def fetch_activity():
    try:
        r = requests.get(ACTIVITY_API, timeout=15)
        r.raise_for_status()
        return r.json()
    except Exception as e:
        print(f"[{now()}] Failed to fetch activity: {e}")
        return []

def fetch_positions():
    try:
        r = requests.get(POSITIONS_API, timeout=15)
        r.raise_for_status()
        return r.json()
    except Exception as e:
        print(f"[{now()}] Failed to fetch positions: {e}")
        return []

def fix_encoding(text):
    try:
        return text.encode('latin1').decode('utf-8')
    except:
        return text

def format_trade_message(trade):
    title = fix_encoding(trade.get("title", "Unknown market"))
    outcome = trade.get("outcome", "?")
    side = trade.get("side", "?")
    usdc_size = trade.get("usdcSize", 0)
    price = trade.get("price", 0)
    event_slug = trade.get("eventSlug", "")

    side_emoji = "🟢" if side == "BUY" else "🔴"
    action = "Bought" if side == "BUY" else "Sold"
    link = f"https://polymarket.com/event/{event_slug}" if event_slug else f"https://polymarket.com/profile/{WALLET}"

    return "\n".join([
        f"{side_emoji} <b>{action} {outcome}</b>",
        f"📊 {title}",
        f"💵 Size: <b>${float(usdc_size):,.2f}</b>",
        f"📈 Price: <b>{float(price)*100:.1f}¢</b>",
        f"🔗 {link}",
    ])

# --- COMMAND HANDLERS ---

def cmd_help(chat_id):
    send_telegram(
        "🤖 <b>Available commands:</b>\n\n"
        "/status — is the tracker running?\n"
        "/pause — pause notifications\n"
        "/resume — resume notifications\n"
        "/lasttrade — show the last detected trade\n"
        "/positions — show all open positions\n"
        "/interval [minutes] — change check frequency (e.g. /interval 5)\n"
        "/help — show this message",
        chat_id
    )

def cmd_status(chat_id):
    interval_min = state["interval"] // 60
    paused_str = "⏸ Paused" if state["paused"] else "▶️ Running"
    started = state.get("started_at") or "unknown"
    send_telegram(
        f"📡 <b>Tracker Status</b>\n\n"
        f"State: {paused_str}\n"
        f"Checking every: {interval_min} min\n"
        f"Watching: <b>neobrother</b>\n"
        f"Started: {started}",
        chat_id
    )

def cmd_pause(chat_id):
    state["paused"] = True
    save_state()
    send_telegram("⏸ Notifications <b>paused</b>. Send /resume to turn back on.", chat_id)

def cmd_resume(chat_id):
    state["paused"] = False
    save_state()
    send_telegram("▶️ Notifications <b>resumed</b>!", chat_id)

def cmd_lasttrade(chat_id):
    if state["last_trade"]:
        send_telegram("🕐 <b>Last detected trade:</b>\n\n" + format_trade_message(state["last_trade"]), chat_id)
    else:
        send_telegram("No trades detected yet this session.", chat_id)

def cmd_positions(chat_id):
    send_telegram("🔍 Fetching positions...", chat_id)
    positions = fetch_positions()
    if not positions:
        send_telegram("No open positions found (or API error).", chat_id)
        return

    lines = ["📋 <b>neobrother's Open Positions:</b>\n"]
    for p in positions[:15]:  # cap at 15
        title = fix_encoding(p.get("title", "Unknown"))
        outcome = p.get("outcome", "?")
        size = p.get("currentValue") or p.get("value") or p.get("size") or 0
        avg_price = p.get("avgPrice") or p.get("price") or 0
        event_slug = p.get("eventSlug", "")
        link = f"https://polymarket.com/event/{event_slug}" if event_slug else ""

        try:
            size_str = f"${float(size):,.2f}"
        except:
            size_str = str(size)
        try:
            price_str = f"{float(avg_price)*100:.1f}¢"
        except:
            price_str = str(avg_price)

        line = f"• <b>{outcome}</b> — {title}\n  💵 {size_str} @ {price_str}"
        if link:
            line += f"\n  🔗 {link}"
        lines.append(line)

    if len(positions) > 15:
        lines.append(f"\n...and {len(positions) - 15} more.")

    send_telegram("\n\n".join(lines), chat_id)

def cmd_interval(chat_id, args):
    try:
        minutes = int(args[0])
        if minutes < 1:
            raise ValueError
        state["interval"] = minutes * 60
        save_state()
        send_telegram(f"⏱ Check interval set to <b>{minutes} minute(s)</b>.", chat_id)
    except (IndexError, ValueError):
        send_telegram("Usage: /interval [minutes] — e.g. /interval 5", chat_id)

# --- TELEGRAM POLLING ---

def handle_update(update):
    msg = update.get("message") or update.get("edited_message")
    if not msg:
        return
    chat_id = str(msg["chat"]["id"])
    text = msg.get("text", "").strip()
    if not text.startswith("/"):
        return

    parts = text.split()
    command = parts[0].lower().split("@")[0]  # handle /cmd@botname format
    args = parts[1:]

    print(f"[{now()}] Command received: {command}")

    if command == "/help":
        cmd_help(chat_id)
    elif command == "/status":
        cmd_status(chat_id)
    elif command == "/pause":
        cmd_pause(chat_id)
    elif command == "/resume":
        cmd_resume(chat_id)
    elif command == "/lasttrade":
        cmd_lasttrade(chat_id)
    elif command == "/positions":
        cmd_positions(chat_id)
    elif command == "/interval":
        cmd_interval(chat_id, args)
    else:
        send_telegram("Unknown command. Send /help for a list of commands.", chat_id)

def poll_telegram():
    offset = None
    while True:
        try:
            url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/getUpdates"
            params = {"timeout": 30, "offset": offset}
            r = requests.get(url, params=params, timeout=40)
            data = r.json()
            for update in data.get("result", []):
                offset = update["update_id"] + 1
                handle_update(update)
        except Exception as e:
            print(f"[{now()}] Polling error: {e}")
            time.sleep(5)

# --- MAIN TRACKER LOOP ---

def check_new_trades(seen):
    trades = fetch_activity()
    new_trades = []
    for trade in trades:
        tx = trade.get("transactionHash")
        if not tx or tx in seen:
            continue
        new_trades.append(trade)
        seen.add(tx)
    return new_trades, seen

def main():
    load_state()
    state["started_at"] = now()
    save_state()

    print(f"[{now()}] Wallet tracker started for {WALLET}")

    # Start Telegram command polling in background thread
    t = threading.Thread(target=poll_telegram, daemon=True)
    t.start()

    seen = load_seen()

    # Seed on first run
    if not seen:
        print(f"[{now()}] First run — seeding existing trades.")
        trades = fetch_activity()
        for trade in trades:
            tx = trade.get("transactionHash")
            if tx:
                seen.add(tx)
        save_seen(seen)
        send_telegram(
            f"✅ <b>Polymarket Tracker is running!</b>\n"
            f"👤 Watching: <b>neobrother</b> (<code>{WALLET[:8]}...{WALLET[-6:]}</code>)\n"
            f"⏱ Checking every {state['interval']//60} minutes.\n\n"
            f"Send /help to see available commands."
        )
        print(f"[{now()}] Seeded. Waiting...")
        time.sleep(state["interval"])

    while True:
        if not state["paused"]:
            print(f"[{now()}] Checking for new trades...")
            new_trades, seen = check_new_trades(seen)

            if new_trades:
                print(f"[{now()}] Found {len(new_trades)} new trade(s)!")
                for trade in new_trades:
                    state["last_trade"] = trade
                    save_state()
                    msg = format_trade_message(trade)
                    send_telegram(msg)
                    print(f"[{now()}] Notified: {trade.get('title','?')} — {trade.get('side')} {trade.get('outcome')}")
                    time.sleep(1)
                save_seen(seen)
            else:
                print(f"[{now()}] No new trades.")
        else:
            print(f"[{now()}] Paused, skipping check.")

        time.sleep(state["interval"])

if __name__ == "__main__":
    main()
