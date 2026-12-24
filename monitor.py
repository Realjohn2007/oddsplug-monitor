import os
import re
import json
import requests
from playwright.sync_api import sync_playwright

LOGIN_URL = "https://oddsplug.com/login"  # adjust if the login page differs
HOME_URL = "https://oddsplug.com/"
MIN_PROFIT = 5.0
BLOCKED_BOOKMAKERS = ["livescorebet"]
SEEN_FILE = "seen.json"

# Names shown in alerts, keyed by the logo file name.
BOOKMAKER_NAMES = {
    "livescorebet": "LiveScore Bet",
    "betgr8": "Betgr8",
    "msport": "Msport",
    "sportybet": "Sportybet",
    "ilot": "I Lot",
    "nairabet": "Nairabet",
    "1xbet": "1xbet",
    "ginjabet": "Ginjabet",
    "betking": "Betking",
}

EMAIL = os.environ["ODDSPLUG_EMAIL"]
PASSWORD = os.environ["ODDSPLUG_PASSWORD"]
TG_TOKEN = os.environ["TELEGRAM_TOKEN"]
TG_CHAT = os.environ["TELEGRAM_CHAT_ID"]

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)


def send_telegram(text):
    requests.post(
        f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
        data={"chat_id": TG_CHAT, "text": text, "disable_web_page_preview": True},
        timeout=20,
    )


def load_seen():
    try:
        with open(SEEN_FILE) as f:
            return set(json.load(f))
    except FileNotFoundError:
        return set()


def save_seen(seen):
    with open(SEEN_FILE, "w") as f:
        json.dump(sorted(seen)[-500:], f)


def bookmaker_key(src):
    """Return the logo key, e.g. '1xbet' from .../bookmakers/_1xbet.jpg."""
    m = re.search(r"/bookmakers/_?([^/?#]+?)\.(?:png|jpe?g|svg|webp)", src, re.I)
    return m.group(1).lower() if m else "unknown"


def bookmaker_label(key):
    return BOOKMAKER_NAMES.get(key, key.title())


def is_blocked(a):
    return any(bookmaker_key(s) in BLOCKED_BOOKMAKERS for s in a["bookies"])


def format_alert(a):
    keys = [bookmaker_key(s) for s in a["bookies"]]
    # Standalone decimal numbers on the page are the odds, in leg order.
    odds = [l.strip() for l in a["text"].split("\n") if re.fullmatch(r"\d+\.\d+", l.strip())]
    lines = ["🆕 New Arbitrage Opportunity 🆕", f"Profit: {a['profit']}%"]

    # Event details: the first lines of the row are the time, league and market.
    details = [l.strip() for l in a["text"].split("\n") if l.strip()]
    if details:
        lines.append("Details:")
        lines.extend(details[:6])
    lines.append("")

    if len(odds) >= len(keys):
        for i, (key, odd) in enumerate(zip(keys, odds), start=1):
            lines.append(f"👉 Bet {i}: {odd} on {bookmaker_label(key)}")
    else:
        # Fallback: if the odds can't be matched, send the raw text instead.
        lines.append(a["text"])
    return "\n".join(lines)


def scrape_alerts():
    """Log in, load the arbs page, and return a list of alert dicts."""
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(user_agent=USER_AGENT)
        page.set_default_timeout(60000)

        page.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(3000)
        # Adjust these selectors to the real login form if they differ.
        page.fill("input[type='email'], input[name='email'], input[name='username']", EMAIL)
        page.fill("input[type='password']", PASSWORD)
        page.click("button[type='submit']")
        page.wait_for_timeout(5000)

        page.goto(HOME_URL, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(8000)

        # Each arb row is a block containing a profit % and two legs with bookmaker logos.
        rows = page.evaluate("""() => {
            const out = [];
            document.querySelectorAll('div').forEach(el => {
                const text = el.innerText || '';
                const m = text.match(/(\\d+(?:\\.\\d+)?)%/);
                if (!m || el.children.length < 2 || text.length > 600) return;
                const imgs = [...el.querySelectorAll('img')].map(i => i.src);
                const bookies = imgs.filter(s => s.includes('/bookmakers/'));
                if (bookies.length >= 2) {
                    out.push({profit: parseFloat(m[1]), bookies: bookies, text: text.slice(0, 600)});
                }
            });
            return out;
        }""")
        browser.close()
        return rows


def main():
    seen = load_seen()
    alerts = scrape_alerts()
    for a in alerts:
        if a["profit"] < MIN_PROFIT:
            continue
        if is_blocked(a):
            continue
        key = a["text"]
        if key in seen:
            continue
        seen.add(key)
        send_telegram(format_alert(a))
    save_seen(seen)


if __name__ == "__main__":
    main()

