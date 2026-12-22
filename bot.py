import html
import json
import os
import re
import time

import httpx
from vinted_scraper import VintedScraper

# ===== НАЛАШТУВАННЯ: (бренд, яка річ, макс. ціна в злотих) =====
SEARCHES = [
    ("Nike", "bluza", 40),
    ("Adidas", "bluza", 40),
    ("Carhartt", "", 80),
]
VINTED_URL = "https://www.vinted.pl"
MIN_PRICE = 5   # відсікає підозріло дешеве
MAX_POSTS = 5   # постів на один пошук за один запуск
# ===============================================================

SEEN_FILE = "seen.json"
FAKE_WORDS = re.compile(
    r"(?<!\w)(replica|replika|réplique|fake|dupe|inspired|1:1|podróbka|podrobka|копія|репліка)(?!\w)",
    re.IGNORECASE,
)


def norm(text):
    return re.sub(r"\W", "", (text or "").lower())


def has_brand(item, brand):
    box = item.item_box or {}
    names = (item.brand_title, box.get("first_line"))
    return any(norm(brand) in norm(name) for name in names)


def telegram(method, data):
    token = os.environ["BOT_TOKEN"]
    r = httpx.post(f"https://api.telegram.org/bot{token}/{method}", data=data, timeout=30)
    if not r.is_success:
        print("Telegram:", r.text)
    return r.is_success


def send(item):
    price = item.total_item_price or item.price or 0
    text = (
        f"<b>{html.escape(item.title or 'Без назви')}</b>\n"
        f"{html.escape(item.brand_title or '')} {html.escape(item.size_title or '')}\n"
        f"💰 {price:.2f} {item.currency or ''}\n"
        f'<a href="{html.escape(item.url or VINTED_URL)}">Відкрити         f"{VINTED_URL}/items/{item.id}"
    )
    base = {"chat_id": os.environ["CHAT_ID"], "parse_mode": "HTML"}
    photo = item.photos[0].url if item.photos else None
    if photo and telegram("sendPhoto", {**base, "photo": photo, "caption": text}):
        return True
    return telegram("sendMessage", {**base, "text": text})


def main():
    try:
        with open(SEEN_FILE) as f:
            seen = json.load(f)
    except FileNotFoundError:
        seen = []

    scraper = VintedScraper(VINTED_URL)
    failed = 0
    report = []
    for brand, query, max_price in SEARCHES:
        try:
            items = scraper.search({
                "search_text": f"{brand} {query}".strip(),
                "order": "newest_first",
                "price_from": MIN_PRICE,
                "price_to": max_price,
                "per_page": 96,
            })
        except Exception as error:
            report.append(f"{brand}: помилка пошуку ({error})")
            print(report[-1])
            failed += 1
            continue
        new = [
            i for i in items
            if i.id not in seen
            and has_brand(i, brand)
            and MIN_PRICE <= (i.price or 0) <= max_price
            and not FAKE_WORDS.search(i.title or "")
        ]
        line = f"{brand}: отримано {len(items)}, нових {len(new)}"
        if items and not new:
            first = items[0]
            box = first.item_box or {}
            line += f" (приклад: {first.brand_title}, {first.price}, {box.get('first_line')})"
        report.append(line)
        print(line)
        for item in new[:MAX_POSTS]:
            if send(item):
                seen.append(item.id)
            time.sleep(3)

    # після ручного запуску бот пише звіт у Telegram
    if os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch":
        telegram("sendMessage", {"chat_id": os.environ["CHAT_ID"], "text": "\n".join(report)})

    with open(SEEN_FILE, "w") as f:
        json.dump(seen[-3000:], f)
    if failed == len(SEARCHES):
        raise SystemExit("Vinted не відповідає або блокує запити")


if __name__ == "__main__":
    main()
