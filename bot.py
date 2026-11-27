
import os
import re
import json
import time
import hashlib
import urllib.request
import urllib.parse
from html import unescape
from datetime import datetime

BOT_TOKEN = os.environ["BOT_TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]

URLS = [
    "https://www.teknosa.com/cep-telefonu-c-100001",
    "https://www.teknosa.com/tablet-c-100002",
    "https://www.teknosa.com/bilgisayar-c-116001",
    "https://www.teknosa.com/televizyon-c-100003",
    "https://www.teknosa.com/kulaklik-c-100004",
    "https://www.teknosa.com/"
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
    "Accept-Language": "tr-TR,tr;q=0.9"
}

DATA_FILE = "products.json"


def telegram(message):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    data = urllib.parse.urlencode({
        "chat_id": CHAT_ID,
        "text": message,
        "disable_web_page_preview": False
    }).encode()

    req = urllib.request.Request(url, data=data)
    with urllib.request.urlopen(req, timeout=20) as response:
        print("Telegram:", response.status)


def fetch(url):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=30) as response:
        return response.read().decode("utf-8", errors="ignore")


def extract_products(html):
    products = []
    pattern = r'<a[^>]+href=["\']([^"\']*p-[^"\']+)["\'][^>]*>(.*?)</a>'

    for match in re.finditer(pattern, html, re.I | re.S):
        link, content = match.groups()
        title = re.sub(r"<[^>]+>", " ", content)
        title = unescape(re.sub(r"\s+", " ", title)).strip()

        if len(title) < 5:
            continue

        price_match = re.search(
            r'([\d.]+,\d{2})\s*(?:TL|₺)',
            content,
            re.I
        )

        if not price_match:
            continue

        try:
            price = float(
                price_match.group(1).replace(".", "").replace(",", ".")
            )
        except ValueError:
            continue

        if price <= 0:
            continue

        if link.startswith("/"):
            link = "https://www.teknosa.com" + link
        elif not link.startswith("http"):
            continue

        products.append({
            "title": title,
            "price": price,
            "url": link
        })

    return products


def load_data():
    if not os.path.exists(DATA_FILE):
        return {}

    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_data(data):
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def main():
    old_data = load_data()
    new_data = old_data.copy()
    found = 0
    notifications = 0

    for url in URLS:
        print("Taranıyor:", url)

        try:
            html = fetch(url)
            products = extract_products(html)
            print("Bulunan ürün:", len(products))
                    try:
            html = fetch(url)
            products = extract_products(html)
            print("Bulunan ürün:", len(products))

            # Buraya ekle:
            if len(products) == 0:
                print("HTML uzunluğu:", len(html))
                print("İlk 500 karakter:", html[:500])

            for product in products:
                found += 1

                key = hashlib.md5(
                    product["url"].encode()
                ).hexdigest()

                previous = old_data.get(key)

                new_data[key] = product

                if previous is None:
                    continue

                old_price = float(previous["price"])
                new_price = product["price"]

                if new_price < old_price:
                    discount = (old_price - new_price) / old_price * 100

                    message = (
                        "🔥 TEKNOSA FİYAT DÜŞÜŞÜ\n\n"
                        f"Ürün: {product['title']}\n"
                        f"Eski fiyat: {old_price:,.2f} TL\n"
                        f"Yeni fiyat: {new_price:,.2f} TL\n"
                        f"İndirim: %{discount:.1f}\n\n"
                        f"Ürün bağlantısı:\n{product['url']}"
                    )

                    telegram(message)
                    notifications += 1

        except Exception as e:
            print("HATA:", url, str(e))

    save_data(new_data)

    print("Toplam bulunan:", found)
    print("Gönderilen bildirim:", notifications)
    print("Tarama tamamlandı:", datetime.now())


if __name__ == "__main__":
    main()
