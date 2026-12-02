import hashlib
import http.cookiejar
import json
import os
import random
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from html import unescape

BOT_TOKEN = os.environ["BOT_TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]

BASE_URL = "https://www.teknosa.com"

# Yeni bulunan ürünlerde mesaj atma; sadece fiyat düşüşü bildirimi için False.
NOTIFY_NEW_PRODUCTS = False
# Tarama sonunda Telegram'a kısa özet mesajı göndermek için True.
SEND_SUMMARY_REPORT = True
# En az yüzde kaç indirimde bildirim gönderilsin (%10 ve üzeri için 10).
MIN_DISCOUNT_PERCENT = 10
# Tekno Club / Üyelere Özel fiyatları en az %10 indirim koşuluyla kontrol et.
CHECK_TEKNOCLUB_DISCOUNTS = True
# İlk taramada mesaj yağmuru olmaması için tek seferde gönderilecek azami yeni ürün bildirimi (0 = sınırsız)
MAX_NEW_PRODUCT_ALERTS = 25

# Telefonlar dahil tüm kategori ve arama linkleri
URLS = [
    "https://www.teknosa.com/cep-telefonu-c-100001",
    "https://www.teknosa.com/cep-telefonu-c-100001?search=telefon",
    "https://www.teknosa.com/tablet-c-100006",
    "https://www.teknosa.com/dizustu-bilgisayar-c-100003",
    "https://www.teknosa.com/masaustu-bilgisayar-c-100004",
    "https://www.teknosa.com/televizyon-c-100005",
    "https://www.teknosa.com/yapay-zeka-ile-arama?s=Kulakl%C4%B1k",
    "https://www.teknosa.com/yapay-zeka-ile-arama?s=Oyun%20konsollar%C4%B1",
    "https://www.teknosa.com/yapay-zeka-ile-arama?s=Ak%C4%B1ll%C4%B1%20saat",
    "https://www.teknosa.com/yapay-zeka-ile-arama?s=Dron",
    "https://www.teknosa.com/yapay-zeka-ile-arama?s=Powerbank",
    "https://www.teknosa.com/yapay-zeka-ile-arama?s=F%C4%B1rsatlar",
]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7",
    "Accept-Encoding": "identity",
    "Referer": f"{BASE_URL}/",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "same-origin",
    "Sec-Fetch-User": "?1",
}

DATABASE = "products.json"


def build_opener():
    cookie_jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookie_jar))
    opener.addheaders = list(HEADERS.items())
    return opener


def warmup_session(opener):
    try:
        req = urllib.request.Request(BASE_URL, headers={"Referer": ""})
        with opener.open(req, timeout=20) as response:
            response.read()
        time.sleep(random.uniform(2.0, 4.0))
    except Exception as e:
        print("Ana sayfa oturum uyarısı:", str(e))


def get_page(opener, url):
    for attempt in range(3):
        try:
            req = urllib.request.Request(url)
            with opener.open(req, timeout=25) as response:
                return response.read().decode("utf-8", errors="ignore"), None
        except urllib.error.HTTPError as e:
            print("Sayfa hatası:", url, str(e))
            if e.code == 404:
                return "", 404
            time.sleep(random.uniform(3.0, 6.0) * (attempt + 1))
        except Exception as e:
            print("Sayfa hatası:", url, str(e))
            time.sleep(random.uniform(3.0, 6.0) * (attempt + 1))
    return "", None


def clean_price(value):
    if value is None:
        return None

    value = str(value)
    value = re.sub(r"[^\d,.]", "", value)

    if not value:
        return None

    if "," in value and "." in value:
        value = value.replace(".", "").replace(",", ".")
    elif "," in value:
        value = value.replace(",", ".")

    try:
        price = float(value)
        if price > 0:
            return price
    except ValueError:
        pass

    return None


def normalize_url(link):
    if not link:
        return ""
    link = unescape(str(link)).strip()
    if link.startswith("/"):
        return BASE_URL + link
    return link


def extract_prices_from_text(text):
    matches = re.findall(r"(\d{1,3}(?:[.,]\d{3})*(?:[.,]\d{2})?)\s*TL", text, re.I)
    prices = []
    for m in matches:
        p = clean_price(m)
        if p is not None and p >= 10:
            prices.append(p)
    return prices


def extract_teknoclub_deals(html, known_products):
    """
    HTML içindeki TeknoClub / Üyelere Özel fiyat etiketlerini tarar.
    Normal fiyat ile Club fiyatı arasında >= MIN_DISCOUNT_PERCENT indirim varsa döndürür.
    """
    club_deals = {}

    # Bilinen ürün linklerini sayfa içinde bulup çevresindeki fiyat bloklarını kontrol et
    for url, prod in known_products.items():
        path = urllib.parse.urlparse(url).path
        if not path or len(path) < 5:
            continue

        for m in re.finditer(re.escape(path), html):
            start = max(0, m.start() - 1200)
            end = min(len(html), m.end() + 2500)
            snippet = html[start:end]

            plain = re.sub(r"<[^>]+>", " ", unescape(snippet))
            plain = re.sub(r"\s+", " ", plain).strip()

            if not re.search(r"tekno\s*club|üye(?:lere)?\s*özel", plain, re.I):
                continue

            club_match = re.search(
                r"(\d{1,3}(?:[.,]\d{3})*(?:[.,]\d{2})?)\s*TL\s*(?:tekno\s*club|üye(?:lere)?\s*özel)|"
                r"(?:tekno\s*club|üye(?:lere)?\s*özel)[^0-9]{0,40}(\d{1,3}(?:[.,]\d{3})*(?:[.,]\d{2})?)\s*TL",
                plain,
                re.I,
            )

            club_price = None
            if club_match:
                raw_club = club_match.group(1) or club_match.group(2)
                club_price = clean_price(raw_club)

            all_prices = extract_prices_from_text(plain)
            if not all_prices:
                continue

            if club_price is None:
                # Etiket bulunduysa ve en az 2 fiyat varsa en düşük fiyatı club fiyatı varsay
                unique_sorted = sorted(set(all_prices))
                if len(unique_sorted) >= 2:
                    club_price = unique_sorted[0]

            if club_price is None:
                continue

            # Normal/liste fiyatı: bilinen ürün fiyatı veya bloktaki en yüksek fiyat
            list_price = max(all_prices)
            if prod.get("price") and prod["price"] > club_price:
                list_price = max(list_price, float(prod["price"]))

            if list_price > club_price:
                discount_exact = (list_price - club_price) / list_price * 100
                if discount_exact >= MIN_DISCOUNT_PERCENT:
                    club_deals[url] = {
                        "name": prod["name"],
                        "url": url,
                        "list_price": list_price,
                        "club_price": club_price,
                        "discount_exact": discount_exact,
                        "discount": round(discount_exact),
                    }

    return club_deals


def load_database():
    try:
        with open(DATABASE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_database(data):
    temp_file = f"{DATABASE}.tmp"
    with open(temp_file, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(temp_file, DATABASE)


def send_telegram(message):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"

    data = urllib.parse.urlencode({
        "chat_id": CHAT_ID,
        "text": message,
        "parse_mode": "HTML",
        "disable_web_page_preview": "true",
    }).encode()

    req = urllib.request.Request(url, data=data)

    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            result = json.loads(response.read().decode())
            print("Telegram:", result.get("ok"))
            if result.get("ok", False):
                time.sleep(0.4)
            return result.get("ok", False)
    except Exception as e:
        print("Telegram gönderim hatası:", e)
        return False


def extract_products(html):
    products = {}

    scripts = re.findall(
        r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
        html,
        re.I | re.S,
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

        if "item" in obj and isinstance(obj["item"], dict):
            process_json(obj["item"])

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

                link = normalize_url(
                    offers.get("url")
                    or obj.get("url")
                    or ""
                )

                if price and name and link:
                    products[link] = {
                        "name": unescape(str(name)).strip(),
                        "price": price,
                        "url": link,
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
    opener = build_opener()
    warmup_session(opener)

    scanned_items = 0
    new_products = 0
    new_product_alerts_sent = 0
    price_drops = 0
    club_deals_sent = 0
    below_threshold_drops = 0
    price_increases = 0
    failed_pages = 0
    not_found_urls = []

    for category_url in URLS:
        print("Taranıyor:", category_url)

        html, status_code = get_page(opener, category_url)

        if not html:
            print("Sayfa alınamadı.")
            failed_pages += 1
            if status_code == 404:
                not_found_urls.append(category_url)
            time.sleep(random.uniform(2.5, 4.5))
            continue

        found = extract_products(html)
        print("Bulunan ürün:", len(found))

        club_deals = (
            extract_teknoclub_deals(html, found)
            if CHECK_TEKNOCLUB_DISCOUNTS
            else {}
        )
        if club_deals:
            print(f"%{MIN_DISCOUNT_PERCENT}+ TeknoClub fırsatı:", len(club_deals))

        scanned_items += len(found)
        now_iso = datetime.now().isoformat()

        for url, product in found.items():
            pid = product_id(url)
            price = product["price"]
            name = product["name"]
            club_info = club_deals.get(url)

            previous = database.get(pid)

            if previous is None:
                entry = {
                    "name": name,
                    "price": price,
                    "url": url,
                    "first_seen": now_iso,
                    "last_seen": now_iso,
                }
                if club_info:
                    entry["last_club_price"] = club_info["club_price"]

                database[pid] = entry
                new_products += 1

                can_send_new = NOTIFY_NEW_PRODUCTS and (
                    MAX_NEW_PRODUCT_ALERTS == 0
                    or new_product_alerts_sent < MAX_NEW_PRODUCT_ALERTS
                )

                if can_send_new:
                    new_msg = (
                        "🆕 <b>YENİ ÜRÜN BULUNDU</b>\n\n"
                        f"📦 {name}\n"
                        f"💰 Fiyat: {price:,.2f} TL\n\n"
                        f"🛒 <a href=\"{url}\">ÜRÜNÜ İNCELE</a>"
                    )
                    if send_telegram(new_msg):
                        new_product_alerts_sent += 1

                if club_info:
                    club_msg = (
                        "💳 <b>TEKNOCLUB ÜYELERE ÖZEL İNDİRİM!</b>\n\n"
                        f"📦 {name}\n\n"
                        f"🏷️ Normal fiyat: {club_info['list_price']:,.2f} TL\n"
                        f"💎 TeknoClub fiyat: {club_info['club_price']:,.2f} TL\n"
                        f"📉 İndirim: %{club_info['discount']}\n\n"
                        f"🛒 <a href=\"{url}\">ÜRÜNÜ İNCELE</a>\n\n"
                        "⚡ Üyelere özel fırsatı kaçırma!"
                    )
                    if send_telegram(club_msg):
                        club_deals_sent += 1

                continue

            old_price = float(previous.get("price", price))
            last_club_price = previous.get("last_club_price")

            if price < old_price:
                discount_exact = (old_price - price) / old_price * 100
                discount = round(discount_exact)

                if discount_exact >= MIN_DISCOUNT_PERCENT:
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
                else:
                    below_threshold_drops += 1
            elif price > old_price:
                price_increases += 1

            if club_info:
                new_club_price = club_info["club_price"]
                if last_club_price is None or new_club_price < float(last_club_price):
                    club_msg = (
                        "💳 <b>TEKNOCLUB ÜYELERE ÖZEL İNDİRİM!</b>\n\n"
                        f"📦 {name}\n\n"
                        f"🏷️ Normal fiyat: {club_info['list_price']:,.2f} TL\n"
                        f"💎 TeknoClub fiyat: {new_club_price:,.2f} TL\n"
                        f"📉 İndirim: %{club_info['discount']}\n\n"
                        f"🛒 <a href=\"{url}\">ÜRÜNÜ İNCELE</a>\n\n"
                        "⚡ Üyelere özel fırsatı kaçırma!"
                    )
                    if send_telegram(club_msg):
                        club_deals_sent += 1
                last_club_price = new_club_price

            updated_entry = {
                "name": name,
                "price": price,
                "url": url,
                "first_seen": previous.get("first_seen", now_iso),
                "last_seen": now_iso,
            }
            if last_club_price is not None:
                updated_entry["last_club_price"] = last_club_price

            database[pid] = updated_entry

        time.sleep(random.uniform(2.5, 5.0))

    save_database(database)

    if failed_pages == len(URLS):
        send_telegram(
            "⚠️ <b>TEKNOSA TARAMA UYARISI</b>\n\n"
            f"Tüm kategori sayfaları ({failed_pages}/{len(URLS)}) alınamadı. "
            "Bot engeli veya bağlantı sorunu olabilir."
        )
    elif SEND_SUMMARY_REPORT:
        summary_msg = (
            "📊 <b>TEKNOSA TARAMA ÖZETİ</b>\n\n"
            f"• Taranan kayıt: {scanned_items}\n"
            f"• Toplam tekil ürün: {len(database)}\n"
            f"• Yeni ürün: {new_products}\n"
            f"• %{MIN_DISCOUNT_PERCENT}+ indirim bildirimi: {price_drops}\n"
            f"• TeknoClub %{MIN_DISCOUNT_PERCENT}+ bildirimi: {club_deals_sent}\n"
            f"• %{MIN_DISCOUNT_PERCENT} altı düşüş: {below_threshold_drops}\n"
            f"• Başarısız sayfa: {failed_pages}/{len(URLS)}\n"
            f"• Tarih: {datetime.now().strftime('%d.%m.%Y %H:%M')}"
        )
        send_telegram(summary_msg)

    print("\n========== TARAMA RAPORU ==========")
    print("Bu turda taranan ürün kaydı:", scanned_items)
    print("Veritabanındaki toplam tekil ürün:", len(database))
    print("Yeni ürün:", new_products)
    print("Gönderilen yeni ürün bildirimi:", new_product_alerts_sent)
    print(f"%{MIN_DISCOUNT_PERCENT}+ fiyat düşüşü bildirimi:", price_drops)
    print(f"TeknoClub %{MIN_DISCOUNT_PERCENT}+ bildirimi:", club_deals_sent)
    print(f"%{MIN_DISCOUNT_PERCENT} altı fiyat düşüşü:", below_threshold_drops)
    print("Fiyat artışı:", price_increases)
    print("Başarısız sayfa:", failed_pages)
    if not_found_urls:
        print("404 veren URL'ler:", ", ".join(not_found_urls))
    print("Tarih:", datetime.now().strftime("%d.%m.%Y %H:%M"))
    print("===================================")


if __name__ == "__main__":
    scan()
