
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

# =========================================================
# AYARLAR
# =========================================================

BOT_TOKEN = os.environ["BOT_TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]

BASE_URL = "https://www.teknosa.com"
DATABASE = "products.json"

# Yeni ürünleri bildirmek istersen True yap.
NOTIFY_NEW_PRODUCTS = False

# Her tarama sonunda Telegram özeti gönder.
SEND_SUMMARY_REPORT = True

# Tek tarama yapıp çık. GitHub Actions 5 dakikada bir başlatacak.
LOOP_MODE = False

# İndirim bildirimi alt sınırı.
MIN_DISCOUNT_PERCENT = 10

# TeknoClub etiketli indirimleri kontrol et.
CHECK_TEKNOCLUB_DISCOUNTS = True

# Yeni ürün bildirimi için üst sınır.
MAX_NEW_PRODUCT_ALERTS = 25

# Sayfa istek ayarları.
REQUEST_TIMEOUT = 15
MAX_RETRIES = 2

URLS = [
    "https://www.teknosa.com/cep-telefonu-c-100001",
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
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8",
    "Accept-Encoding": "identity",
    "Referer": BASE_URL + "/",
    "Connection": "keep-alive",
}

CLUB_BADGE_RE = re.compile(
    r"tekno\s*club|üye(?:lere)?\s*özel|tekno-?club",
    re.I,
)


# =========================================================
# BAĞLANTI
# =========================================================

def build_opener():
    cookie_jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(cookie_jar)
    )
    opener.addheaders = list(HEADERS.items())
    return opener


def warmup_session(opener):
    try:
        req = urllib.request.Request(BASE_URL)
        with opener.open(req, timeout=10) as response:
            response.read(1000)
        print("Teknosa oturumu hazır.")
    except Exception as e:
        print("Ana sayfa bağlantı uyarısı:", e)


def get_page(opener, url):
    for attempt in range(MAX_RETRIES):
        try:
            req = urllib.request.Request(url)
            with opener.open(req, timeout=REQUEST_TIMEOUT) as response:
                html = response.read().decode("utf-8", errors="ignore")
                return html, response.status

        except urllib.error.HTTPError as e:
            print("HTTP hatası:", e.code, url)

            if e.code in (404, 410):
                return "", e.code

            if e.code in (403, 429):
                time.sleep(3 + attempt * 3)
            else:
                time.sleep(2 + attempt * 2)

        except Exception as e:
            print("Sayfa bağlantı hatası:", str(e))
            time.sleep(2 + attempt * 2)

    return "", None


# =========================================================
# FİYAT VE URL İŞLEMLERİ
# =========================================================

def clean_price(value):
    if value is None:
        return None

    value = str(value).strip()
    value = re.sub(r"[^\d,.]", "", value)

    if not value:
        return None

    if "," in value and "." in value:
        if value.rfind(",") > value.rfind("."):
            value = value.replace(".", "").replace(",", ".")
        else:
            value = value.replace(",", "")

    elif "," in value:
        parts = value.split(",")
        if len(parts[-1]) == 2:
            value = value.replace(".", "").replace(",", ".")
        else:
            value = value.replace(",", "")

    elif "." in value:
        parts = value.split(".")
        if len(parts[-1]) == 3:
            value = value.replace(".", "")

    try:
        price = float(value)
        if 0 < price < 100000000:
            return price
    except ValueError:
        pass

    return None


def normalize_url(link):
    if not link:
        return ""

    link = unescape(str(link)).strip()

    if link.startswith("//"):
        link = "https:" + link
    elif link.startswith("/"):
        link = BASE_URL + link

    parsed = urllib.parse.urlparse(link)

    if parsed.netloc and "teknosa.com" not in parsed.netloc.lower():
        return ""

    # Takip parametrelerini temizle.
    clean = urllib.parse.urlunparse((
        parsed.scheme or "https",
        parsed.netloc or "www.teknosa.com",
        parsed.path,
        "",
        "",
        "",
    ))

    return clean.rstrip("/")


def product_id(url):
    return hashlib.md5(url.encode("utf-8")).hexdigest()


# =========================================================
# VERİTABANI
# =========================================================

def load_database():
    try:
        with open(DATABASE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}


def save_database(data):
    temp_file = DATABASE + ".tmp"

    with open(temp_file, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    os.replace(temp_file, DATABASE)


# =========================================================
# TELEGRAM
# =========================================================

def send_telegram(message):
    api_url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"

    data = urllib.parse.urlencode({
        "chat_id": CHAT_ID,
        "text": message,
        "parse_mode": "HTML",
        "disable_web_page_preview": "true",
    }).encode("utf-8")

    req = urllib.request.Request(api_url, data=data)

    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            result = json.loads(response.read().decode("utf-8"))

        ok = result.get("ok", False)
        print("Telegram gönderim:", ok)

        if ok:
            time.sleep(0.4)

        return ok

    except Exception as e:
        print("Telegram gönderim hatası:", e)
        return False


def safe_html(value):
    value = str(value)
    value = value.replace("&", "&amp;")
    value = value.replace("<", "&lt;")
    value = value.replace(">", "&gt;")
    return value


# =========================================================
# ÜRÜN BULMA
# =========================================================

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

        obj_type = obj.get("@type", [])

        if isinstance(obj_type, str):
            obj_type = [obj_type]

        if "@graph" in obj:
            process_json(obj["@graph"])

        if "itemListElement" in obj:
            process_json(obj["itemListElement"])

        if isinstance(obj.get("item"), dict):
            process_json(obj["item"])

        if "Product" not in obj_type:
            return

        name = obj.get("name")
        offers = obj.get("offers", {})

        if isinstance(offers, list):
            offer_list = offers
        elif isinstance(offers, dict):
            if isinstance(offers.get("@type"), list):
                offer_list = [offers]
            elif "offers" in offers:
                offer_list = offers.get("offers", [])
                if isinstance(offer_list, dict):
                    offer_list = [offer_list]
            else:
                offer_list = [offers]
        else:
            offer_list = []

        prices = []

        for offer in offer_list:
            if not isinstance(offer, dict):
                continue

            price = clean_price(
                offer.get("price")
                or offer.get("lowPrice")
                or offer.get("priceSpecification", {}).get("price")
                if isinstance(offer.get("priceSpecification", {}), dict)
                else offer.get("price") or offer.get("lowPrice")
            )

            if price:
                prices.append(price)

        if not prices:
            return

        price = min(prices)

        link = normalize_url(
            obj.get("url")
            or obj.get("@id")
            or (offer_list[0].get("url") if offer_list else "")
        )

        if not link or not name:
            return

        name = unescape(str(name)).strip()

        if len(name) < 2:
            return

        products[link] = {
            "name": name,
            "price": price,
            "url": link,
        }

    for script in scripts:
        try:
            process_json(json.loads(unescape(script)))
        except Exception:
            continue

    return products


# =========================================================
# TEKNOCLUB KONTROLÜ
# =========================================================

def extract_prices_from_text(text):
    matches = re.findall(
        r"(\d{1,3}(?:[.,]\d{3})*(?:[.,]\d{2})?)\s*(?:TL|₺)",
        text,
        re.I,
    )

    prices = []

    for match in matches:
        price = clean_price(match)
        if price and price >= 10:
            prices.append(price)

    return sorted(set(prices))


def find_product_near_badge(snippet, found_products):
    hrefs = re.findall(
        r'href=["\']([^"\']+)["\']',
        snippet,
        re.I,
    )

    for href in hrefs:
        url = normalize_url(href)

        if url in found_products:
            return found_products[url]

    return None


def extract_teknoclub_deals(html, found_products):
    deals = {}

    if not found_products:
        return deals

    for match in CLUB_BADGE_RE.finditer(html):
        start = max(0, match.start() - 1000)
        end = min(len(html), match.end() + 1000)
        snippet = html[start:end]

        product = find_product_near_badge(snippet, found_products)

        # Ürün bağlantısı bulunamazsa yanlış ürün bildirimi yapma.
        if not product:
            continue

        plain = re.sub(r"<[^>]+>", " ", snippet)
        plain = unescape(plain)
        plain = re.sub(r"\s+", " ", plain).strip()

        prices = extract_prices_from_text(plain)

        if len(prices) < 2:
            continue

        club_price = prices[0]
        normal_price = prices[-1]

        if normal_price <= club_price:
            continue

        discount = (
            (normal_price - club_price) / normal_price
        ) * 100

        if discount < MIN_DISCOUNT_PERCENT:
            continue

        url = product["url"]

        deal = {
            "name": product["name"],
            "url": url,
            "list_price": normal_price,
            "club_price": club_price,
            "discount": round(discount),
            "discount_exact": discount,
        }

        old = deals.get(url)

        if not old or discount > old["discount_exact"]:
            deals[url] = deal

    return deals


# =========================================================
# TARAMA
# =========================================================

def scan(run_number=1):
    database = load_database()
    opener = build_opener()

    warmup_session(opener)

    scanned_items = 0
    new_products = 0
    new_alerts = 0
    price_drops = 0
    club_alerts = 0
    below_threshold = 0
    price_increases = 0
    failed_pages = 0

    now_iso = datetime.now().isoformat()

    for category_url in URLS:
        print("\nTaranıyor:", category_url)

        html, status = get_page(opener, category_url)

        if not html:
            failed_pages += 1
            print("Sayfa alınamadı:", status)
            continue

        found = extract_products(html)

        print("Bulunan ürün:", len(found))

        club_deals = {}

        if CHECK_TEKNOCLUB_DISCOUNTS:
            club_deals = extract_teknoclub_deals(
                html,
                found,
            )

        if club_deals:
            print("TeknoClub fırsatı:", len(club_deals))

        scanned_items += len(found)

        for url, product in found.items():
            pid = product_id(url)

            name = product["name"]
            price = float(product["price"])
            club_info = club_deals.get(url)

            previous = database.get(pid)

            # -------------------------------------------------
            # YENİ ÜRÜN
            # -------------------------------------------------

            if previous is None:
                entry = {
                    "name": name,
                    "price": price,
                    "url": url,
                    "first_seen": now_iso,
                    "last_seen": now_iso,
                }

                database[pid] = entry
                new_products += 1

                if (
                    NOTIFY_NEW_PRODUCTS
                    and new_alerts < MAX_NEW_PRODUCT_ALERTS
                ):
                    message = (
                        "🆕 <b>YENİ TEKNOSA ÜRÜNÜ</b>\n\n"
                        f"📦 {safe_html(name)}\n"
                        f"💰 Fiyat: {price:,.2f} TL\n\n"
                        f'🛒 <a href="{url}">ÜRÜNÜ İNCELE</a>'
                    )

                    if send_telegram(message):
                        new_alerts += 1

                if club_info:
                    club_message = (
                        "💳 <b>TEKNOCLUB ÜYELERE ÖZEL İNDİRİM!</b>\n\n"
                        f"📦 {safe_html(name)}\n\n"
                        f"🏷️ Normal fiyat: "
                        f"{club_info['list_price']:,.2f} TL\n"
                        f"💎 TeknoClub fiyat: "
                        f"{club_info['club_price']:,.2f} TL\n"
                        f"📉 İndirim: %{club_info['discount']}\n\n"
                        f'🛒 <a href="{url}">ÜRÜNÜ İNCELE</a>'
                    )

                    if send_telegram(club_message):
                        entry["last_club_price"] = club_info["club_price"]
                        club_alerts += 1

                continue

            # -------------------------------------------------
            # MEVCUT ÜRÜN / FİYAT DEĞİŞİMİ
            # -------------------------------------------------

            old_price = float(previous.get("price", price))
            last_club_price = previous.get("last_club_price")

            saved_price = price

            if price < old_price:
                discount_exact = (
                    (old_price - price) / old_price
                ) * 100

                if discount_exact >= MIN_DISCOUNT_PERCENT:
                    message = (
                        "🔥 <b>TEKNOSA FİYAT DÜŞÜŞÜ!</b>\n\n"
                        f"📦 {safe_html(name)}\n\n"
                        f"❌ Önceki fiyat: {old_price:,.2f} TL\n"
                        f"✅ Yeni fiyat: {price:,.2f} TL\n"
                        f"📉 İndirim: %{round(discount_exact)}\n\n"
                        f'🛒 <a href="{url}">ÜRÜNÜ İNCELE</a>\n\n'
                        "⚡ Fırsatı kaçırma!"
                    )

                    if send_telegram(message):
                        price_drops += 1
                    else:
                        # Bildirim gitmediyse sonraki taramada tekrar dene.
                        saved_price = old_price

                else:
                    below_threshold += 1

            elif price > old_price:
                price_increases += 1

            # -------------------------------------------------
            # TEKNOCLUB FİYAT DEĞİŞİMİ
            # -------------------------------------------------

            if club_info:
                new_club_price = float(club_info["club_price"])

                should_notify_club = (
                    last_club_price is None
                    or new_club_price < float(last_club_price)
                )

                if should_notify_club:
                    club_message = (
                        "💳 <b>TEKNOCLUB ÜYELERE ÖZEL İNDİRİM!</b>\n\n"
                        f"📦 {safe_html(name)}\n\n"
                        f"🏷️ Normal fiyat: "
                        f"{club_info['list_price']:,.2f} TL\n"
                        f"💎 TeknoClub fiyat: "
                        f"{new_club_price:,.2f} TL\n"
                        f"📉 İndirim: %{club_info['discount']}\n\n"
                        f'🛒 <a href="{url}">ÜRÜNÜ İNCELE</a>'
                    )

                    if send_telegram(club_message):
                        club_alerts += 1
                        last_club_price = new_club_price

            # -------------------------------------------------
            # KAYDI GÜNCELLE
            # -------------------------------------------------

            updated_entry = {
                "name": name,
                "price": saved_price,
                "url": url,
                "first_seen": previous.get("first_seen", now_iso),
                "last_seen": now_iso,
            }

            if last_club_price is not None:
                updated_entry["last_club_price"] = last_club_price

            database[pid] = updated_entry

        # Siteye gereksiz yük bindirmemek için kısa bekleme.
        time.sleep(random.uniform(0.5, 1.2))

    # Tarama bitince kayıtları kaydet.
    save_database(database)

    # ---------------------------------------------------------
    # ÖZET
    # ---------------------------------------------------------

    if failed_pages == len(URLS):
        send_telegram(
            "⚠️ <b>TEKNOSA TARAMA UYARISI</b>\n\n"
            "Tüm kategori sayfaları alınamadı. "
            "Teknosa bağlantıyı engelliyor olabilir."
        )

    elif SEND_SUMMARY_REPORT:
        summary = (
            "📊 <b>TEKNOSA TARAMA ÖZETİ</b>\n\n"
            f"• Tur: #{run_number}\n"
            f"• Taranan ürün kaydı: {scanned_items}\n"
            f"• Toplam kayıtlı ürün: {len(database)}\n"
            f"• Yeni ürün: {new_products}\n"
            f"• Yeni ürün bildirimi: {new_alerts}\n"
            f"• %{MIN_DISCOUNT_PERCENT}+ fiyat düşüşü: {price_drops}\n"
            f"• TeknoClub bildirimi: {club_alerts}\n"
            f"• Eşik altı fiyat düşüşü: {below_threshold}\n"
            f"• Fiyat artışı: {price_increases}\n"
            f"• Başarısız sayfa: {failed_pages}/{len(URLS)}\n"
            f"• Tarih: {datetime.now().strftime('%d.%m.%Y %H:%M')}"
        )

        send_telegram(summary)

    print("\n========== TARAMA RAPORU ==========")
    print("Taranan ürün kaydı:", scanned_items)
    print("Toplam kayıtlı ürün:", len(database))
    print("Yeni ürün:", new_products)
    print("Yeni ürün bildirimi:", new_alerts)
    print("Fiyat düşüşü bildirimi:", price_drops)
    print("TeknoClub bildirimi:", club_alerts)
    print("Eşik altı düşüş:", below_threshold)
    print("Fiyat artışı:", price_increases)
    print("Başarısız sayfa:", failed_pages)
    print("Tarih:", datetime.now().strftime("%d.%m.%Y %H:%M"))
    print("===================================")


# =========================================================
# BAŞLAT
# =========================================================

def main():
    print("Teknosa fırsat botu başlatıldı.")
    print("Tarama aralığı: GitHub Actions tarafından 5 dakika.")
    print("İndirim eşiği: %", MIN_DISCOUNT_PERCENT)

    try:
        scan(run_number=1)
    except Exception as e:
        print("Beklenmeyen tarama hatası:", repr(e))
        raise


if __name__ == "__main__":
    main()
