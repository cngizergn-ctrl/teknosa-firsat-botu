
import os
import re
import json
import time
import hashlib
import urllib.request
import urllib.parse
import urllib.error
from html import unescape
from datetime import datetime

BOT_TOKEN = os.environ["BOT_TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]

BASE_URL = "https://www.teknosa.com"

URLS = [
    "https://www.teknosa.com/cep-telefonu-c-100001",
    "https://www.teknosa.com/tablet-c-100006",
    "https://www.teknosa.com/dizustu-bilgisayar-c-100003",
    "https://www.teknosa.com/masaustu-bilgisayar-c-100004",
    "https://www.teknosa.com/televizyon-c-100005",
    "https://www.teknosa.com/kulaklik-c-100008",
    "https://www.teknosa.com/beyaz-esya-c-100010",
    "https://www.teknosa.com/kucuk-ev-aletleri-c-100011",
    "https://www.teknosa.com/oyun-konsollari-c-100012",
    "https://www.teknosa.com/akilli-saat-c-100009",
]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.8",
}

DATABASE = "products.json"


def get_page(url):
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=25) as response:
                return response.read().decode("utf-8", errors="ignore")
        except Exception as e:
            print("Sayfa hatası:", url, str(e))
            time.sleep(3 * (attempt + 1))
    return ""


def clean_price(value):
    if value is None:
        return None

    value = str(value)
    value = re.sub(r"[^\d,.]", "", value)

    if not value:
        return None

    value = value.replace(".", "").replace(",", ".")

    try:
        price = float(value)
        if price > 0:
            return price
    except ValueError:
        pass

    return None


def load_database():
    try:
        with open(DATABASE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_database(data):
    with open(DATABASE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def send_telegram(message):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"

    data = urllib.parse.urlencode({
        "chat_id": CHAT_ID,
        "text": message,
        "parse_mode": "HTML",
        "disable_web_page_preview": "true"
    }).encode()

    req = urllib.request.Request(url, data=data)

    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            result = json.loads(response.read().decode())
            print("Telegram:", result.get("ok"))
            return result.get("ok", False)
    except Exception as e:
        print("Telegram gönderim hatası:", e)
        return False


def extract_products(html):
    products = {}

    # JSON-LD ürün verileri
    scripts = re.findall(
        r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
        html,
        re.I | re.S
    )

    def process_json(obj):
        if isinstance(obj, list):
            for item in obj:
                process_json(item)
            return

        if not isinstance(obj, dict):
            return

        if "@graph" in obj:
            process_json(obj["@graph"])

        if obj.get("@type") == "ItemList":
            process_json(obj.get("itemListElement", []))

        if obj.get("@type") == "Product" or (
            isinstance(obj.get("@type"), list)
            and "Product" in obj["@type"]
        ):
            name = obj.get("name", "")
            offers = obj.get("offers", {})

            if isinstance(offers, list):
                offers = offers[0] if offers else {}

            if isinstance(offers, dict):
                price = clean_price(
                    offers.get("price")
                    or offers.get("lowPrice")
                )

                link = (
                    offers.get("url")
                    or obj.get("url")
                    or ""
                )

                if price and name and link:
                    if link.startswith("/"):
                        link = BASE_URL + link

                    products[link] = {
                        "name": unescape(str(name)),
                        "price": price,
                        "url": link
                    }

    for script in scripts:
        try:
            process_json(json.loads(unescape(script)))
        except Exception:
            pass

    return products


def product_id(url):
    return hashlib.md5(url.encode()).hexdigest()


def scan():
    database = load_database()

    total = 0
    new_products = 0
    price_drops = 0

    for category_url in URLS:
        print("Taranıyor:", category_url)

        html = get_page(category_url)

        if not html:
            print("Sayfa alınamadı.")
            continue

        found = extract_products(html)
        print("Bulunan ürün:", len(found))

        total += len(found)

        for url, product in found.items():
            pid = product_id(url)
            price = product["price"]
            name = product["name"]

            previous = database.get(pid)

            if previous is None:
                database[pid] = {
                    "name": name,
                    "price": price,
                    "url": url,
                    "first_seen": datetime.now().isoformat()
                }
                new_products += 1
                continue

            old_price = float(previous.get("price", price))

            if price < old_price:
                discount = round(
                    (old_price - price) / old_price * 100
                )

                message = (
                    "🔥 <b>TEKNOSA FİYAT DÜŞÜŞÜ!</b>\n\n"
                    f"📦 {name}\n\n"
                    f"❌ Önceki fiyat: {old_price:,.2f} TL\n"
                    f"✅ Yeni fiyat: {price:,.2f} TL\n"
                    f"📉 İndirim: %{discount}\n\n"
                    f"🛒 <a href=\"{url}\">ÜRÜNÜ İNCELE</a>\n\n"
                    "⚡ Fırsatı kaçırma!"
                )

                if send_telegram(message):
                    price_drops += 1

            database[pid] = {
                "name": name,
                "price": price,
                "url": url,
                "last_seen": datetime.now().isoformat()
            }

        time.sleep(2)

    save_database(database)

    print("\n========== TARAMA RAPORU ==========")
    print("Toplam bulunan ürün:", total)
    print("Yeni ürün:", new_products)
    print("Fiyat düşüşü bildirimi:", price_drops)
    print("Tarih:", datetime.now().strftime("%d.%m.%Y %H:%M"))
    print("===================================")


if __name__ == "__main__":
    scan()
