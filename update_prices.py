#!/usr/bin/env python3
"""
PAPOU VAULT — relevé quotidien des cotes PSA 10.

Même mécanisme qu'avant (runners GitHub Actions, pas la machine de dev) :
  eBay ventes réussies Europe + Monde, médiane robuste, filtres de titre.
Extensions :
  - pas de nouveau point d'historique s'il n'y a pas de nouvelle vente
  - un prix nul ou une source en échec ne remplace jamais un prix connu
  - 10 dernières ventes conservées (l'UI en montre 5), avec date si eBay l'écrit
  - population PSA et fiche Cardmarket en best-effort, sinon repli manuel
  - liste de souhaits lue dans vault.json
  - alertes : issue GitHub si un seuil est franchi ou si une vente apparaît
  - cache local des photos quand PSA les sert (sinon le site garde le hotlink)

Les blocages anti-bot ne sont pas contournés : on note l'échec et on garde
la dernière valeur correcte.
"""

import base64
import io
import json
import os
import random
import re
import statistics
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

import requests
from bs4 import BeautifulSoup

# ═══════════════════════════════════════════════════════════════════
CARDS = [
    {
        "id": "charizard-v-ssv",
        "name": "Dracaufeu V",
        "cert": "145866913",
        "image": "https://www.psacard.com/cert/145866913/psa/image/57DoD5MGc0a45T7rZvOBbw",
        "cardmarket_url": "https://www.cardmarket.com/fr/Pokemon/Products/Singles/Shiny-Star-V/Charizard-V-s4a307?language=7",
        "url_eu": "https://www.ebay.fr/sch/i.html?_nkw=PSA+10+Charizard+V+307%2F190+Shiny+Star+V+Japanese&_sacat=0&_from=R40&_trksid=m570.l1313&_odkw=PSA+10+Umbreon+ex+217%2F187+SV8a+Terastal+Festival+Japanese&_osacat=0&_sop=13&LH_PrefLoc=3&LH_Sold=1",
        "url_ww": "https://www.ebay.fr/sch/i.html?_nkw=PSA+10+Charizard+V+307%2F190+Shiny+Star+V+Japanese&_sacat=0&_from=R40&_sop=13&LH_Sold=1&rt=nc&LH_PrefLoc=2",
        "must_contain": ["psa 10", "charizard|dracaufeu|glurak", "307"],
        "must_match_one": ["shiny star", "s4a", "190", "ssv"],
        "price_min": 100,
        "price_max": 600,
        "ppt_search": "Charizard V",
        "ppt_name": "charizard",
        "ppt_number": "307",
        "ppt_set": "shiny star",
    },
    {
        "id": "mentali-v-eh",
        "name": "Mentali V",
        "cert": "95360955",
        "image": "https://www.psacard.com/cert/95360955/psa/image/vWfFGLoOfkGbq605JlutgQ",
        "cardmarket_url": "https://www.cardmarket.com/fr/Pokemon/Products/Singles/Eevee-Heroes/Espeon-V-V3-s6a081?language=7",
        "url_eu": "https://www.ebay.fr/sch/i.html?_from=R40&_nkw=PSA+10+Espeon+V+081%2F069+Eevee+Heroes+Japanese&LH_Sold=1&LH_Complete=1&_sop=13&rt=nc&LH_PrefLoc=3",
        "url_ww": "https://www.ebay.fr/sch/i.html?_from=R40&_nkw=PSA+10+Espeon+V+081%2F069+Eevee+Heroes+Japanese&LH_Sold=1&LH_Complete=1&_sop=13&rt=nc&LH_PrefLoc=2",
        "must_contain": ["psa 10", "espeon|mentali|psiana", "81"],
        "must_match_one": ["eevee heroes", "s6a", "69"],
        "price_min": 150,
        "price_max": 700,
        "ppt_search": "Espeon V",
        "ppt_name": "espeon",
        "ppt_number": "81",
        "ppt_set": "eevee heroes",
    },
    {
        "id": "dracaufeu-ex-151",
        "name": "Dracaufeu ex",
        "cert": "102215566",
        "image": "https://www.psacard.com/cert/102215566/psa/image/VCCjBrZ3AES-hPUcUnHh2Q",
        "cardmarket_url": "https://www.cardmarket.com/fr/Pokemon/Products/Singles/Pokemon-Card-151/Charizard-ex-V3-sv2a201?language=7",
        "url_eu": "https://www.ebay.fr/sch/i.html?_from=R40&_nkw=PSA+10+Charizard+ex+201%2F165+SV2a+151+Japanese&LH_Sold=1&LH_PrefLoc=3&_sop=13&rt=nc",
        "url_ww": "https://www.ebay.fr/sch/i.html?_from=R40&_nkw=PSA+10+Charizard+ex+201%2F165+SV2a+151+Japanese&LH_Sold=1&_sop=13&LH_PrefLoc=2&rt=nc",
        "must_contain": ["psa 10", "charizard|dracaufeu|glurak", "201"],
        "must_match_one": ["151", "sv2a", "165"],
        "price_min": 400,
        "price_max": 1500,
        "ppt_search": "Charizard ex",
        "ppt_name": "charizard",
        "ppt_number": "201",
        "ppt_set": "151",
    },
    {
        "id": "pikachu-ex-sv8",
        "name": "Pikachu ex",
        "cert": "102618365",
        "image": "https://www.psacard.com/cert/102618365/psa/image/sLvYjXjxt0yZrUKGPYGTDw",
        "cardmarket_url": "https://www.cardmarket.com/fr/Pokemon/Products/Singles/Super-Electric-Breaker/Pikachu-ex-V3-sv8132?language=7",
        "url_eu": "https://www.ebay.fr/sch/i.html?_from=R40&_nkw=PSA+10+Pikachu+ex+132%2F106+SV8+Super+Electric+Breaker+Japanese&LH_Sold=1&_sop=13&rt=nc&LH_PrefLoc=3",
        "url_ww": "https://www.ebay.fr/sch/i.html?_from=R40&_nkw=PSA+10+Pikachu+ex+132%2F106+SV8+Super+Electric+Breaker+Japanese&LH_Sold=1&_sop=13&rt=nc&LH_PrefLoc=2",
        "must_contain": ["psa 10", "pikachu", "132"],
        "must_match_one": ["electric breaker", "sv8", "106"],
        "price_min": 500,
        "price_max": 1500,
        "ppt_search": "Pikachu ex",
        "ppt_name": "pikachu",
        "ppt_number": "132",
        "ppt_set": "electric breaker",
    },
    {
        "id": "umbreon-ex-sv8a",
        "name": "Noctali ex",
        "cert": "109838459",
        "image": "https://www.psacard.com/cert/109838459/psa/image/Ure9Ck43B0KUOT_Bfgneeg",
        "cardmarket_url": "https://www.cardmarket.com/fr/Pokemon/Products/Singles/Terastal-Festival-ex/Umbreon-ex-V2-sv8a217?language=7",
        "url_eu": "https://www.ebay.fr/sch/i.html?_from=R40&_nkw=PSA+10+Umbreon+ex+217%2F187+SV8a+Terastal+Festival+Japanese&LH_Sold=1&_sop=13&LH_PrefLoc=3&rt=nc&LH_Complete=1",
        "url_ww": "https://www.ebay.fr/sch/i.html?_from=R40&_nkw=PSA+10+Umbreon+ex+217%2F187+SV8a+Terastal+Festival+Japanese&LH_Sold=1&_sop=13&rt=nc&LH_PrefLoc=2",
        "must_contain": ["psa 10", "umbreon|noctali|nachtara", "217"],
        "must_match_one": ["terastal", "sv8a", "187"],
        "price_min": 400,
        "price_max": 1500,
        "ppt_search": "Umbreon ex",
        "ppt_name": "umbreon",
        "ppt_number": "217",
        "ppt_set": "terastal",
    },
]

MAX_HISTORY = 400
# Dernier run qui a vraiment lu des ventes (10/10 médianes). Le suivant,
# le 27 juillet, ne recevait plus que la page « Se connecter ».
LAST_REAL_READ = "2026-07-20"
UNMEASURED_THROUGH = "2026-10-17"
INSIGHTS_SCOPE = "https://api.ebay.com/oauth/api_scope/buy.marketplace.insights"
BROWSE_SCOPE = "https://api.ebay.com/oauth/api_scope/buy.browse"
EBAY_TOKEN_URL = "https://api.ebay.com/identity/v1/oauth2/token"
INSIGHTS_URL = "https://api.ebay.com/buy/marketplace_insights/v1_beta/item_sales/search"
BROWSE_URL = "https://api.ebay.com/buy/browse/v1/item_summary/search"
EBAY_CATEGORY = "183454"
# itemLocationCountry n'accepte qu'UN pays : la liste FR|DE|... était invalide.
# Région équivalente au filtre « Union européenne » du site (LH_PrefLoc=3).
EU_REGION = "EUROPEAN_UNION"
MAX_VALID_RESULTS = 10
AUCTION_WINDOW_HOURS = 12   # enchères qui se terminent dans les 12 prochaines heures
AUCTION_MIN_BIDS = 5        # au moins 5 enchères : le prix a déjà été disputé
FIXED_POOL = 40             # achats immédiats lus, du moins cher au plus cher
SUSPECT_RATIO = 0.5         # sous la moitié de la médiane des annonces : prix douteux, écarté
FLOOR_COUNT = 2             # cote = moyenne des 2 annonces crédibles les moins chères
MAX_ITEMS_TO_SCAN = 100
MAX_SALES_STORED = 10

BASE_URL = "https://www.ebay.fr"

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": (
        "text/html,application/xhtml+xml,application/xml;q=0.9,"
        "image/avif,image/webp,image/apng,*/*;q=0.8,"
        "application/signed-exchange;v=b3;q=0.7"
    ),
    "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8",
    "Accept-Encoding": "gzip, deflate, br",
    "Cache-Control": "max-age=0",
    "Sec-Ch-Ua": '"Not_A Brand";v="8", "Chromium";v="120", "Google Chrome";v="120"',
    "Sec-Ch-Ua-Mobile": "?0",
    "Sec-Ch-Ua-Platform": '"macOS"',
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Sec-Fetch-User": "?1",
    "Upgrade-Insecure-Requests": "1",
}

MONTHS = {
    "jan": 1, "janv": 1, "janvier": 1,
    "feb": 2, "fev": 2, "fevr": 2, "février": 2, "fevrier": 2,
    "mar": 3, "mars": 3,
    "apr": 4, "avr": 4, "avril": 4,
    "may": 5, "mai": 5,
    "jun": 6, "juin": 6,
    "jul": 7, "juil": 7, "juillet": 7,
    "aug": 8, "aou": 8, "août": 8, "aout": 8,
    "sep": 9, "sept": 9, "septembre": 9,
    "oct": 10, "octobre": 10,
    "nov": 11, "novembre": 11,
    "dec": 12, "déc": 12, "decembre": 12, "décembre": 12,
}


def normalize(text):
    """Lowercase + retire accents pour matching robuste."""
    if not text:
        return ""
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    return text.lower()


def keyword_to_pattern(kw):
    """Convertit un mot-cle en regex.
    - Numerique ('81') -> \\b0*81\\b matche '081', '0081', '81'.
    - Texte avec espace ('psa 10') -> tolerance 0+ espaces ('PSA10' OK).
    """
    kw_norm = normalize(kw)
    if kw_norm.isdigit():
        return re.compile(r"\b0*" + kw_norm + r"\b")
    escaped = re.escape(kw_norm).replace(r"\ ", r"\s*")
    return re.compile(escaped)


def title_matches_card(title, must_contain, must_match_one):
    """True si title contient TOUS les must_contain ET au moins un must_match_one."""
    title_norm = normalize(title)
    for kw in must_contain:
        # « a|b|c » : un des noms suffit (anglais, français, allemand).
        if not any(keyword_to_pattern(alt).search(title_norm) for alt in str(kw).split("|") if alt.strip()):
            return False
    if must_match_one:
        if not any(keyword_to_pattern(kw).search(title_norm) for kw in must_match_one):
            return False
    return True


def warm_up(session):
    print(f"Warm-up: GET {BASE_URL}/ ...")
    try:
        r = session.get(BASE_URL + "/", headers=BROWSER_HEADERS, timeout=30)
        print(f"  HTTP {r.status_code}, {len(r.content)} bytes, {len(session.cookies)} cookies")
        if r.status_code != 200:
            return False
        time.sleep(random.uniform(3, 5))
        r = session.get(BASE_URL + "/sch/i.html?_nkw=pokemon", headers=BROWSER_HEADERS, timeout=30)
        print(f"  warmup search: HTTP {r.status_code}, {len(session.cookies)} cookies")
        time.sleep(random.uniform(2, 4))
        return r.status_code == 200
    except requests.RequestException as e:
        print(f"  warmup ERREUR: {e}")
        return False


def parse_price(text, price_min, price_max):
    """Parse un texte eBay et renvoie le prix s'il est dans la fourchette."""
    if not text:
        return None
    if " to " in text.lower() or " à " in text:
        return None
    cleaned = text.replace("\xa0", " ").replace(",", ".").replace("€", "").replace("EUR", "")
    m = re.search(r"(\d+(?:\.\d+)?)", cleaned)
    if not m:
        return None
    try:
        num = float(m.group(1))
        if num <= 0:
            return None
        if price_min <= num <= price_max:
            return num
    except ValueError:
        pass
    return None


def parse_sold_date(text):
    """Extrait une date AAAA-MM-JJ si le texte eBay en contient une. Sinon None."""
    if not text:
        return None
    raw = normalize(text).replace(".", " ")
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", raw)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    m = re.search(r"(\d{1,2})\s+([a-z]+)\s+(\d{4})", raw)
    if not m:
        m = re.search(r"([a-z]+)\s+(\d{1,2}),?\s+(\d{4})", raw)
        if m:
            month = MONTHS.get(m.group(1)[:3]) or MONTHS.get(m.group(1))
            if not month:
                return None
            day = int(m.group(2))
            year = int(m.group(3))
        else:
            return None
    else:
        day = int(m.group(1))
        token = m.group(2)
        month = MONTHS.get(token) or MONTHS.get(token[:3]) or MONTHS.get(token[:4])
        year = int(m.group(3))
    if not month or not (1 <= day <= 31) or not (2015 <= year <= 2100):
        return None
    return f"{year:04d}-{month:02d}-{day:02d}"


def extract_items(soup):
    selectors = [
        "ul.srp-results > li",
        "li.s-item",
        "div.s-item",
        ".srp-results__list > li",
        "[class*='s-item__wrapper']",
        "[data-view*='iid']",
    ]
    for sel in selectors:
        items = soup.select(sel)
        if items:
            return items, sel
    return [], None


def diagnose(soup, html):
    title = soup.find("title")
    title_text = title.get_text(strip=True) if title else ""
    if title:
        print(f"  <title>: {title_text[:100]}")
    # Le mot « captcha » est aussi dans la page de connexion. Le titre tranche.
    low_title = title_text.lower()
    if "se connecter" in low_title or "sign in" in low_title or "s'inscrire" in low_title:
        print("  → Signal: page de connexion eBay")
        return "page de connexion eBay"
    lower = html.lower()
    for marker, meaning in [
        ("se connecter", "page de connexion eBay"),
        ("sign in", "page de connexion eBay"),
        ("pas de correspondance", "aucun résultat eBay"),
        ("no exact matches", "aucun résultat exact"),
        ("pardon our interruption", "challenge PerimeterX"),
        ("captcha", "CAPTCHA détecté"),
        ("robot", "anti-bot détecté"),
        ("access denied", "accès refusé"),
    ]:
        if marker in lower:
            print(f"  → Signal: {meaning}")
            return meaning
    return None


def fetch_url_filtered(session, url, label, card):
    """Fetch + 3 filtres. Renvoie (ventes, erreur). Une vente = {price, date, title}."""
    print(f"  [{label}] GET {url[:130]}...")
    headers = dict(BROWSER_HEADERS)
    headers["Referer"] = BASE_URL + "/"
    headers["Sec-Fetch-Site"] = "same-origin"

    r = None
    for attempt in range(1, 4):
        try:
            r = session.get(url, headers=headers, timeout=30)
            if r.status_code == 200:
                break
            if r.status_code in (403, 429, 503):
                wait = 3 ** attempt + random.uniform(0, 2)
                print(f"  HTTP {r.status_code}, retry dans {wait:.1f}s ({attempt}/3)")
                time.sleep(wait)
                continue
            print(f"  HTTP {r.status_code} inattendu, abandon")
            return [], f"HTTP {r.status_code}"
        except requests.RequestException as e:
            wait = 3 ** attempt
            print(f"  ERREUR {e}, retry dans {wait}s ({attempt}/3)")
            time.sleep(wait)

    if r is None or r.status_code != 200:
        code = r.status_code if r is not None else "aucun"
        return [], f"HTTP {code}, prix conservé"

    print(f"  HTTP {r.status_code}, {len(r.content)} bytes")

    soup = BeautifulSoup(r.text, "html.parser")
    items, used_sel = extract_items(soup)
    if not items:
        print("  0 items trouvés")
        meaning = diagnose(soup, r.text)
        return [], meaning or "aucun résultat, prix conservé"
    print(f"  {len(items)} items via '{used_sel}'")

    mc = card["must_contain"]
    mmo = card.get("must_match_one", [])
    pmin = card["price_min"]
    pmax = card["price_max"]

    sales = []
    scanned = 0
    rejected_title = 0
    rejected_price = 0
    title_examples = []
    price_examples = []

    for item in items:
        if scanned >= MAX_ITEMS_TO_SCAN:
            break

        title_el = (
            item.select_one(".s-item__title")
            or item.select_one("[class*='s-item__title']")
            or item.select_one("h3")
            or item.select_one("[role='heading']")
        )
        if not title_el:
            continue
        title = title_el.get_text(strip=True)
        if not title or title.lower() in ("shop on ebay", "achetez sur ebay"):
            continue

        scanned += 1

        if not title_matches_card(title, mc, mmo):
            rejected_title += 1
            if len(title_examples) < 3:
                title_examples.append(title[:80])
            continue

        price_el = (
            item.select_one(".s-item__price")
            or item.select_one("span.POSITIVE")
            or item.select_one(".prc")
            or item.select_one("[class*='price']")
        )
        if not price_el:
            continue
        price_text = price_el.get_text(strip=True)
        price = parse_price(price_text, pmin, pmax)
        if price is None:
            rejected_price += 1
            if len(price_examples) < 3:
                price_examples.append(f"{title[:60]} → {price_text[:30]}")
            continue

        date_el = (
            item.select_one(".s-item__caption--signal")
            or item.select_one(".s-item__caption")
            or item.select_one(".s-item__title--tag")
            or item.select_one(".POSITIVE")
        )
        date_text = date_el.get_text(" ", strip=True) if date_el else ""
        if not parse_sold_date(date_text):
            blob = item.get_text(" ", strip=True)
            if re.search(r"vendu|sold", blob, re.I):
                date_text = blob
        sales.append({
            "price": price,
            "date": parse_sold_date(date_text),
            "title": title[:140],
        })
        if len(sales) >= MAX_VALID_RESULTS:
            break

    print(
        f"  → scannés:{scanned} | rejetés titre:{rejected_title} | "
        f"rejetés prix:{rejected_price} | conservés:{len(sales)} (range {pmin}-{pmax}€)"
    )
    if title_examples:
        print("  Rejetés (titre):")
        for ex in title_examples:
            print(f"    × {ex}")
    if price_examples:
        print("  Rejetés (prix hors range):")
        for ex in price_examples:
            print(f"    × {ex}")

    if not sales:
        return [], "aucune vente dans la fourchette, prix conservé"
    return sales, None


def robust_median(prices):
    if not prices:
        return None
    if len(prices) <= 2:
        return statistics.median(prices)
    mean = statistics.mean(prices)
    stdev = statistics.stdev(prices)
    if stdev == 0:
        return statistics.median(prices)
    filtered = [p for p in prices if abs(p - mean) <= 2 * stdev]
    return statistics.median(filtered) if filtered else statistics.median(prices)


def load_json(path, default):
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            pass
    return default


def sale_signature(sale):
    title = normalize(sale.get("title") or "")[:48]
    date = sale.get("date") or ""
    price = int(round(sale["price"]))
    return f"{date}|{price}|{title}"


def append_snapshot(entry, hist_key, dated_key, price, today):
    dated = list(entry.get(dated_key) or [])
    if dated and dated[-1].get("d") == today:
        dated[-1]["p"] = int(price)
    else:
        dated.append({"d": today, "p": int(price)})
    entry[dated_key] = dated[-MAX_HISTORY:]
    entry[hist_key] = [pt["p"] for pt in entry[dated_key]]


def apply_market(entry, market, sales, now_iso, empty_reason, measured_empty=False, basis=None, direct_price=None):
    """Met à jour un marché sans jamais écraser un bon prix par 0 ou par un échec.

    measured_empty=True : la source a répondu, il n'y a juste pas de vente nouvelle.
    Sans ce drapeau, une liste vide est un échec de relevé.
    direct_price : médiane déjà calculée, sans lignes de ventes à inventer.
    """
    price_key = f"price_{market}"
    hist_key = f"history_{market}"
    dated_key = f"history_{market}_dated"
    sales_key = f"sales_{market}"
    count_key = f"sales_count_{market}"
    status_key = f"source_{market}"
    today = now_iso[:10]
    old_raw = entry.get(price_key)
    old_price = old_raw if isinstance(old_raw, (int, float)) and old_raw > 0 else None
    result = {
        "ok": False,
        "kept": True,
        "old_price": old_price,
        "new_price": old_price,
        "fresh": [],
        "detail": empty_reason or "prix conservé",
        "basis": basis,
    }

    def stamp(ok, detail, kept_previous):
        entry[status_key] = {
            "ok": ok,
            "kept_previous": kept_previous,
            "detail": detail,
            "checked_at": now_iso,
            "basis": basis if ok else None,
            "failed_since": None if ok else (entry.get(status_key) or {}).get("failed_since") or LAST_REAL_READ,
        }
        result.update(ok=ok, kept=kept_previous, detail=detail, basis=basis if ok else None)
        return result

    def keep(detail):
        result["detail"] = detail
        return stamp(False, detail, True)

    if not sales and direct_price is None:
        if measured_empty:
            detail = empty_reason or "pas de nouvelle vente, dernier prix conservé"
            return stamp(True, detail, True)
        return keep(empty_reason or "échec du relevé, dernier prix conservé")

    if direct_price is not None:
        # Cote venue d'ailleurs ; les lignes éventuelles ne servent qu'à l'affichage.
        entry[sales_key] = [
            {
                "price": int(round(s["price"])),
                "date": s.get("date"),
                "title": (s.get("title") or "")[:140],
                **({"url": s["url"]} if s.get("url") else {}),
            }
            for s in sorted(sales, key=lambda x: x["price"])[:MAX_SALES_STORED]
        ]
        entry[count_key] = len(sales)
        try:
            median = int(round(float(direct_price)))
        except (TypeError, ValueError):
            return keep("médiane invalide, prix conservé")
        if median <= 0:
            return keep("prix nul rejeté, ancien prix conservé")
        if old_price == median:
            return stamp(True, "aucune nouvelle vente, dernier prix conservé", True)
        entry[price_key] = median
        append_snapshot(entry, hist_key, dated_key, median, today)
        if market == "eu":
            entry["price"] = median
            entry["history"] = list(entry.get(hist_key) or [])
        if basis == "ventes-ppt":
            detail = PPT_RECENT_MARK + " (ventes conclues), annonces en cours affichées"
        else:
            detail = "cote = moyenne des 2 annonces les moins chères"
        result.update(new_price=median, fresh=[])
        return stamp(True, detail, False)

    prices = [s["price"] for s in sales if isinstance(s.get("price"), (int, float)) and s["price"] > 0]
    median = robust_median(prices)
    if median is None:
        return keep("médiane invalide, prix conservé")
    median = int(round(median))
    if median <= 0:
        return keep("prix nul rejeté, ancien prix conservé")

    old_sales = entry.get(sales_key) or []
    had_sales = isinstance(old_sales, list) and len(old_sales) > 0
    old_keys = {sale_signature(s) for s in old_sales} if had_sales else set()
    new_keys = {sale_signature(s) for s in sales}
    fresh = [s for s in sales if sale_signature(s) not in old_keys] if had_sales else []
    same = had_sales and new_keys == old_keys

    entry[sales_key] = [
        {
            "price": int(round(s["price"])),
            "date": s.get("date"),
            "title": (s.get("title") or "")[:140],
            **({"url": s["url"]} if s.get("url") else {}),
            **({"bids": s["bids"]} if s.get("bids") else {}),
        }
        for s in sales[:MAX_SALES_STORED]
    ]
    entry[count_key] = len(sales)

    if same and old_price:
        result.update(new_price=old_price, fresh=[])
        return stamp(True, "aucune nouvelle vente, dernier prix conservé", True)

    entry[price_key] = median
    append_snapshot(entry, hist_key, dated_key, median, today)
    if market == "eu":
        entry["price"] = median
        entry["history"] = list(entry.get(hist_key) or [])
        entry["sales_count"] = len(sales)
    detail = "référence initiale des ventes" if not had_sales else "nouvelles ventes intégrées"
    result.update(new_price=median, fresh=[] if not had_sales else fresh)
    return stamp(True, detail, False)


def positive_int(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    n = int(round(value))
    return n if n > 0 else None


def threshold_alerts(card_name, cid, market, old_price, new_price, vault_card, alert_log, now_iso):
    alerts = []
    if old_price is None or new_price is None or old_price == new_price:
        return alerts
    label = "Europe" if market == "eu" else "Monde"
    checks = (
        ("below", "alert_below", "sous", lambda old, new, t: old >= t > new),
        ("above", "alert_above", "au-dessus de", lambda old, new, t: old <= t < new),
    )
    for kind, field, word, crossed in checks:
        threshold = positive_int(vault_card.get(field))
        if not threshold:
            continue
        key = f"{cid}:{market}:{kind}:{threshold}"
        if crossed(old_price, new_price, threshold):
            if alert_log.get(key) != new_price:
                alerts.append({
                    "key": key,
                    "title": f"[Vault] {card_name} — {label} {word} {threshold} €",
                    "body": (
                        f"La cote PSA 10 **{label}** de **{card_name}** est passée "
                        f"de {int(old_price)} € à {int(new_price)} € "
                        f"et a franchi le seuil de {threshold} €.\n\n"
                        f"Réglage : `vault.json` → `{field}`.\n\n"
                        f"Collection : https://cgform-source.github.io/Poke/\n"
                    ),
                })
                alert_log[key] = new_price
        elif kind == "below" and new_price >= threshold and key in alert_log:
            del alert_log[key]
        elif kind == "above" and new_price <= threshold and key in alert_log:
            del alert_log[key]
    return alerts


def sale_alerts(card_name, cid, market, fresh, alert_log, now_iso):
    alerts = []
    label = "Europe" if market == "eu" else "Monde"
    for sale in fresh:
        key = f"{cid}:{market}:sale:{sale_signature(sale)}"
        if key in alert_log:
            continue
        when = sale.get("date") or "date non indiquée par eBay"
        alerts.append({
            "key": key,
            "title": f"[Vault] {card_name} — nouvelle vente {label} {int(round(sale['price']))} €",
            "body": (
                f"Nouvelle vente relevée pour **{card_name}** ({label}).\n\n"
                f"- Prix : {int(round(sale['price']))} €\n"
                f"- Date : {when}\n"
                f"- Titre : {sale.get('title') or '—'}\n\n"
                f"Collection : https://cgform-source.github.io/Poke/\n"
            ),
        })
        alert_log[key] = now_iso
    return alerts


def github_json(method, url, payload=None):
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    repo = os.environ.get("GITHUB_REPOSITORY")
    if not token or not repo:
        return None
    data = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    req.add_header("User-Agent", "papou-vault-prices")
    if data:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            body = response.read().decode()
            return response.status, json.loads(body) if body else {}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode()[:400]
        print(f"  GitHub HTTP {exc.code}: {detail}")
        return exc.code, detail


def publish_alerts(alerts):
    repo = os.environ.get("GITHUB_REPOSITORY")
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not alerts:
        return
    if not token or not repo:
        print(f"{len(alerts)} alerte(s) non envoyée(s) : pas de GITHUB_TOKEN (normal hors Actions).")
        for alert in alerts:
            print(f"  · {alert['title']}")
        return
    existing = set()
    listed = github_json(
        "GET",
        f"https://api.github.com/repos/{repo}/issues?state=open&per_page=50",
    )
    if listed and isinstance(listed[1], list):
        existing = {item.get("title") for item in listed[1]}
    for alert in alerts:
        if alert["title"] in existing:
            print(f"  issue déjà ouverte : {alert['title']}")
            continue
        body = alert["body"] + (
            "\n---\nPour recevoir ces alertes : sur GitHub, **Watch** → Custom → "
            "**Issues**, avec les notifications e-mail activées, ou l'application GitHub."
        )
        created = github_json(
            "POST",
            f"https://api.github.com/repos/{repo}/issues",
            {"title": alert["title"], "body": body, "labels": ["alerte-vault"]},
        )
        if created and created[0] == 422:
            created = github_json(
                "POST",
                f"https://api.github.com/repos/{repo}/issues",
                {"title": alert["title"], "body": body},
            )
        if created and created[0] in (200, 201):
            print(f"  issue ouverte : {alert['title']}")
        else:
            print(f"  échec issue : {alert['title']}")


def blocked(html, status):
    if status != 200:
        return True
    low = html.lower()
    return any(
        marker in low
        for marker in ("just a moment", "cf-challenge", "challenge-platform", "cf-mitigated")
    )


def parse_population(html):
    patterns = (
        r'"grade"\s*:\s*"?10"?.{0,160}?"population"\s*:\s*"?(\d+)"?',
        r'"population"\s*:\s*"?(\d+)"?.{0,160}?"grade"\s*:\s*"?10"?',
        r'GEM[\s-]*MT[^0-9]{0,40}(\d{1,7})',
    )
    for pattern in patterns:
        match = re.search(pattern, html, re.I | re.S)
        if not match:
            continue
        count = int(match.group(1))
        if 1 <= count <= 500000:
            return count
    return None


def fetch_population(cert):
    if not cert:
        return None, "certificat absent"
    url = f"https://www.psacard.com/cert/{cert}/psa"
    try:
        response = requests.get(url, headers=BROWSER_HEADERS, timeout=25)
    except requests.RequestException as exc:
        return None, f"PSA indisponible ({exc.__class__.__name__}), saisie manuelle"
    if blocked(response.text, response.status_code):
        return None, f"page PSA illisible (HTTP {response.status_code}), saisie manuelle"
    count = parse_population(response.text)
    if count:
        return count, None
    return None, "population introuvable sur la fiche PSA, saisie manuelle"


def dig_price(node):
    if isinstance(node, dict):
        if "price" in node and not isinstance(node["price"], (dict, list)):
            try:
                value = float(str(node["price"]).replace(",", "."))
                if value > 0:
                    return value
            except ValueError:
                pass
        for key in ("offers", "lowPrice"):
            if key in node:
                found = dig_price(node[key])
                if found:
                    return found
        for value in node.values():
            found = dig_price(value)
            if found:
                return found
    elif isinstance(node, list):
        for value in node:
            found = dig_price(value)
            if found:
                return found
    return None


# Pays vendeurs européens, identifiants publics Cardmarket (filtre sellerCountry).
EU_SELLER_COUNTRIES = (
    1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20,
    21, 22, 23, 24, 25, 26, 27, 28, 30, 31, 35, 37,
)
GRADED_RE = re.compile(
    r"\b(psa|bgs|cgc|sgc|pca|cga|graad|graded|gradee|gradée|gem\s*mt|beckett)\b",
    re.I,
)


def cardmarket_loose_url(url):
    """Fiche produit filtrée : japonais, vendeurs européens. Pas de contournement."""
    parts = urllib.parse.urlsplit(url)
    query = urllib.parse.parse_qs(parts.query, keep_blank_values=True)
    query["language"] = ["7"]
    query["sellerCountry"] = [str(code) for code in EU_SELLER_COUNTRIES]
    pairs = []
    for key, values in query.items():
        for value in values:
            pairs.append((key, value))
    return urllib.parse.urlunsplit((
        parts.scheme, parts.netloc, parts.path, urllib.parse.urlencode(pairs), ""
    ))


def parse_euro_amount(text):
    if not text:
        return None
    raw = text.replace("\xa0", " ").replace(" ", "")
    match = re.search(r"(\d{1,3}(?:\.\d{3})+,\d{2}|\d+,\d{2}|\d+\.\d{2})", raw)
    if not match:
        return None
    token = match.group(1)
    if "," in token:
        token = token.replace(".", "").replace(",", ".")
    try:
        value = float(token)
    except ValueError:
        return None
    return value if value > 0 else None


def cheapest_loose_price(html):
    """Offre la moins chère dont le texte ne mentionne pas une carte gradée."""
    soup = BeautifulSoup(html, "html.parser")
    rows = soup.select(".article-row, div[id^='articleRow'], [class*='article-row']")
    found = []
    for row in rows:
        if GRADED_RE.search(row.get_text(" ", strip=True)):
            continue
        price_el = (
            row.select_one(".price-container .color-primary")
            or row.select_one(".price-container")
            or row.select_one("[class*='price']")
        )
        if not price_el:
            continue
        amount = parse_euro_amount(price_el.get_text(" ", strip=True))
        if amount:
            found.append(amount)
    if not found:
        return None
    return round(min(found), 2)


def fetch_cardmarket(url):
    """Prix loose le moins cher d'un vendeur européen. Cloudflare n'est pas contourné."""
    if not url:
        return None, "Cardmarket indisponible"
    target = cardmarket_loose_url(url)
    headers = dict(BROWSER_HEADERS)
    headers["Accept-Language"] = "fr-FR,fr;q=0.9,en;q=0.8"
    headers["Referer"] = "https://www.cardmarket.com/fr/Pokemon"
    print(f"  [CM] GET {target[:160]}...")
    try:
        response = requests.get(target, headers=headers, timeout=25)
    except requests.RequestException as exc:
        return None, f"Cardmarket indisponible ({exc.__class__.__name__})"
    if blocked(response.text, response.status_code):
        return None, "Cardmarket indisponible"
    price = cheapest_loose_price(response.text)
    if price:
        return price, None
    return None, "Cardmarket indisponible"


def apply_population(entry, fetched, error, manual):
    if isinstance(fetched, int) and fetched > 0:
        entry["population"] = fetched
        entry["population_source"] = "psa"
        entry["population_error"] = None
        return True
    if (
        isinstance(entry.get("population"), int)
        and entry["population"] > 0
        and entry.get("population_source") == "psa"
    ):
        entry["population_error"] = error
        return False
    manual_n = positive_int(manual)
    if manual_n:
        entry["population"] = manual_n
        entry["population_source"] = "manuel"
        entry["population_error"] = error
        return False
    if isinstance(entry.get("population"), int) and entry["population"] > 0:
        entry["population_error"] = error
        return False
    entry["population"] = None
    entry["population_source"] = None
    entry["population_error"] = error
    return False


def positive_amount(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    amount = round(float(value), 2)
    return amount if amount > 0 else None


def apply_cardmarket(entry, auto_price, error, manual):
    manual_n = positive_amount(manual)
    if manual_n:
        entry["price_cm"] = manual_n
        entry["price_cm_source"] = "manuel"
        entry["price_cm_error"] = error
        return False
    if isinstance(auto_price, (int, float)) and auto_price > 0:
        entry["price_cm"] = round(float(auto_price), 2)
        entry["price_cm_source"] = "loose"
        entry["price_cm_note"] = "Carte non gradée, offre la moins chère d'un vendeur européen."
        entry["price_cm_error"] = None
        return True
    if isinstance(entry.get("price_cm"), (int, float)) and entry["price_cm"] > 0:
        entry["price_cm_error"] = error
        return False
    entry["price_cm"] = None
    entry["price_cm_source"] = None
    entry["price_cm_error"] = error
    return False


def cache_image(card):
    url = card.get("image")
    if not url:
        return False
    os.makedirs("images", exist_ok=True)
    dest = os.path.join("images", card["id"] + ".webp")
    if os.path.exists(dest) and os.path.getsize(dest) > 2000:
        print(f"  image déjà en cache {dest}")
        return True
    headers = dict(BROWSER_HEADERS)
    headers["Accept"] = "image/avif,image/webp,image/*,*/*"
    headers["Sec-Fetch-Dest"] = "image"
    if card.get("cert"):
        headers["Referer"] = f"https://www.psacard.com/cert/{card['cert']}/psa"
    try:
        response = requests.get(url, headers=headers, timeout=25)
    except requests.RequestException as exc:
        print(f"  image {card['id']}: {exc.__class__.__name__}")
        return False
    ctype = (response.headers.get("content-type") or "").lower()
    if response.status_code != 200 or "html" in ctype or response.content[:1] == b"<":
        print(f"  image {card['id']} non récupérée (HTTP {response.status_code}, {ctype or 'type inconnu'})")
        return False
    try:
        from PIL import Image

        image = Image.open(io.BytesIO(response.content))
        image = image.convert("RGB")
        image.thumbnail((900, 1300))
        image.save(dest, "WEBP", quality=80, method=4)
        print(f"  image {dest} ({os.path.getsize(dest)} o)")
        return True
    except Exception as exc:
        print(f"  image {card['id']} illisible ({exc.__class__.__name__})")
        return False


def wishlist_card(item):
    return {
        "id": item["id"],
        "name": item.get("name") or item["id"],
        "url_eu": item.get("url_eu") or "",
        "url_ww": item.get("url_ww") or "",
        "must_contain": item.get("must_contain") or ["psa 10"],
        "must_match_one": item.get("must_match_one") or [],
        "price_min": item.get("price_min") or 20,
        "price_max": item.get("price_max") or 20000,
    }


def run_selftest():
    assert parse_sold_date("Vendu le 12 oct. 2026") == "2026-10-12"
    assert parse_sold_date("Sold Oct 3, 2026") == "2026-10-03"
    assert parse_sold_date("rien") is None
    assert parse_price("0,00 EUR", 10, 100) is None
    assert title_matches_card("PSA 10 Charizard V 307/190 Shiny Star", ["psa 10", "charizard", "307"], ["shiny star"])

    entry = {"price_eu": 265, "history_eu": [255, 265], "history_eu_dated": [{"d": "2026-10-01", "p": 255}, {"d": "2026-10-12", "p": 265}]}
    kept = apply_market(entry, "eu", [], "2026-10-17T06:15:00+00:00", "HTTP 403, prix conservé")
    assert kept["ok"] is False and entry["price_eu"] == 265 and entry["history_eu"] == [255, 265]

    zero = apply_market(entry, "eu", [{"price": 0, "date": None, "title": "x"}], "2026-10-17T06:15:00+00:00", "")
    assert zero["ok"] is False and entry["price_eu"] == 265

    first = {"price_eu": 265, "history_eu_dated": [{"d": "2026-10-12", "p": 265}]}
    seeded = apply_market(
        first,
        "eu",
        [{"price": 270, "date": "2026-10-16", "title": "PSA 10 Charizard"}],
        "2026-10-17T06:15:00+00:00",
        "",
    )
    assert seeded["fresh"] == [] and first["price_eu"] == 270
    assert first["history_eu_dated"][-1] == {"d": "2026-10-17", "p": 270}

    again = apply_market(
        first,
        "eu",
        [{"price": 270, "date": "2026-10-16", "title": "PSA 10 Charizard"}],
        "2026-10-18T06:15:00+00:00",
        "",
    )
    assert again["kept"] is True and again["fresh"] == []
    assert first["price_eu"] == 270
    assert first["history_eu_dated"][-1]["d"] == "2026-10-17"

    moved = apply_market(
        first,
        "eu",
        [
            {"price": 270, "date": "2026-10-16", "title": "PSA 10 Charizard"},
            {"price": 250, "date": "2026-10-18", "title": "PSA 10 Charizard new"},
        ],
        "2026-10-18T06:15:00+00:00",
        "",
    )
    assert moved["fresh"] and moved["new_price"] == 260
    assert first["price_eu"] == 260

    log = {}
    alerts = threshold_alerts("Dracaufeu V", "charizard-v-ssv", "eu", 265, 240, {"alert_below": 250}, log, "2026-10-18T00:00:00+00:00")
    assert len(alerts) == 1 and "sous 250" in alerts[0]["title"]
    assert threshold_alerts("Dracaufeu V", "charizard-v-ssv", "eu", 240, 230, {"alert_below": 250}, log, "2026-10-19T00:00:00+00:00") == []
    assert parse_population('{"grade":"10","population":1234}') == 1234
    assert parse_population("<html>Just a moment") is None
    sample = cardmarket_loose_url("https://www.cardmarket.com/fr/Pokemon/Products/Singles/X?language=1")
    assert "language=7" in sample and "sellerCountry=12" in sample and "sellerCountry=7" in sample
    html = """
    <div class="article-row"><span class="price-container"><span class="color-primary">80,00 €</span></span> PSA 10</div>
    <div class="article-row"><span class="price-container"><span class="color-primary">9,00 €</span></span> EX</div>
    <div class="article-row"><span class="price-container"><span class="color-primary">4,50 €</span></span> Near Mint</div>
    """
    assert cheapest_loose_price(html) == 4.5
    assert cheapest_loose_price('<div class="article-row"><span class="price-container">12,00 €</span> BGS 10</div>') is None
    assert blocked("<html>Just a moment", 403)
    login_html = "<html><title>Se connecter ou s'inscrire | eBay</title><body>captcha</body></html>"
    assert diagnose(BeautifulSoup(login_html, "html.parser"), login_html) == "page de connexion eBay"
    quiet_entry = {"price_eu": 265, "history_eu_dated": [{"d": "2026-07-20", "p": 265}]}
    quiet = apply_market(
        quiet_entry, "eu", [], "2026-10-18T00:00:00+00:00",
        "pas de nouvelle vente, dernier prix conservé", measured_empty=True, basis="ventes",
    )
    assert quiet["ok"] is True and quiet_entry["source_eu"]["failed_since"] is None
    direct_entry = {"price_ww": 219}
    direct = apply_market(
        direct_entry, "ww", [], "2026-10-18T00:00:00+00:00", "",
        basis="ventes-ppt", direct_price=230,
    )
    assert direct["ok"] is True and direct_entry["price_ww"] == 230 and not direct_entry.get("sales_ww")
    assert to_eur(100, "USD", 0.9) == 90
    assert to_eur(10, "GBP", 0.9) is None
    assert ebay_q({"must_contain": ["psa 10", "charizard|dracaufeu|glurak", "307"]}) == "(psa,psa10) (charizard,dracaufeu,glurak) 307"
    assert ebay_q({"must_contain": ["psa 10", "espeon|mentali|psiana", "81"]}) == "(psa,psa10) (espeon,mentali,psiana) 081"
    assert ebay_q({"must_contain": ["psa", "10", "lugia", "alt"]}) == "(psa,psa10) lugia alt"
    assert title_matches_card("Dracaufeu ex 201/165 SV2a PSA 10", ["psa 10", "charizard|dracaufeu|glurak", "201"], ["sv2a"])
    hist = {
        "history_eu_dated": [{"d": "2026-07-20", "p": 265}, {"d": "2026-10-12", "p": 265}],
        "history_ww_dated": [{"d": "2026-07-13", "p": 219}, {"d": "2026-08-03", "p": 219}],
    }
    assert drop_unmeasured_history(hist) == 2
    assert hist["history_eu_dated"] == [{"d": "2026-07-20", "p": 265}]
    assert [pt["d"] for pt in hist["history_ww_dated"]] == ["2026-07-13"]
    rows = [{"name": "Charizard V", "cardNumber": "307/190", "setName": "Shiny Star V"}]
    assert match_ppt(rows, {"ppt_name": "charizard", "ppt_number": "307", "ppt_set": "shiny star"})["name"] == "Charizard V"
    assert match_ppt(
        [{"name": "Charizard", "cardNumber": "4", "setName": "Base"}],
        {"ppt_name": "charizard", "ppt_number": "307", "ppt_set": "shiny star"},
    ) is None
    listings = [{"price": p, "title": "x"} for p in (100, 320, 260, 270, 280, 300, 350, 400)]
    low = credible_cheapest(listings)
    assert [x["price"] for x in low][:3] == [260, 270, 280], low
    assert floor_price(low) == 265
    assert floor_price([{"price": 618}]) == 618
    assert lively_auction({"bidCount": 5}) and not lively_auction({"bidCount": 2}) and not lively_auction({})
    assert price_browse({"currentBidPrice": {"value": "180", "currency": "EUR"}, "price": {"value": "1", "currency": "EUR"}}) == ("180", "EUR")
    assert date_browse({"itemEndDate": "2026-12-04T10:00:00.000Z"}) == "2026-12-04"
    assert auction_cutoff(datetime(2026, 12, 3, 20, 0, tzinfo=timezone.utc)) == "2026-12-04T08:00:00Z"
    card = {"must_contain": ["psa 10", "charizard"], "must_match_one": [], "price_min": 50, "price_max": 900}
    rows = [
        {"title": "PSA 10 Charizard", "currentBidPrice": {"value": "40", "currency": "EUR"}, "bidCount": 9},
        {"title": "PSA 10 Charizard", "currentBidPrice": {"value": "240", "currency": "EUR"}, "bidCount": 2},
        {"title": "PSA 10 Charizard", "currentBidPrice": {"value": "250", "currency": "EUR"}, "bidCount": 12,
         "itemWebUrl": "https://www.ebay.fr/itm/1?x=1", "itemEndDate": "2026-12-04T01:00:00Z"},
    ]
    got = collect_sales(rows, card, None, price_browse, date_browse, accept=lively_auction)
    assert got == [{"price": 250.0, "date": "2026-12-04", "title": "PSA 10 Charizard", "url": "https://www.ebay.fr/itm/1", "bids": 12}], got
    dc = {"must_contain": ["psa 10", "charizard", "201"], "must_match_one": ["151", "sv2a", "165"], "ppt_number": "201"}
    assert unwanted_listing("PSA 10 Charizard Blastoise Venusaur ex SAR 201 202 200 Pokemon 151 Jap", dc)
    assert unwanted_listing("Charizard ex 201/165 SAR PSA10 Pokemon 151 SV2a Japon PRÉCOMMANDE", dc)
    assert not unwanted_listing("Pokemon PSA 10 Charizard Ex #201 SAR 151 2023 Japonais", dc)
    uc = {"must_contain": ["psa 10", "umbreon", "217"], "must_match_one": ["terastal", "sv8a", "187"], "ppt_number": "217"}
    assert unwanted_listing("Pokemon Nachtara ex Umbreon sv8a 217 Terastal Festival ex coréen PSA10", uc)
    assert not unwanted_listing("Umbreon ex 217/187 SAR PSA 10 GEM MINT 2024 Japanese Terastal Festival", uc)
    ec = {"must_contain": ["psa 10", "espeon", "81"], "must_match_one": ["eevee heroes", "s6a", "69"], "ppt_number": "81"}
    assert not unwanted_listing("2021 Espeon V 081/069 Eevee Heroes Pokemon Japanese PSA 10", ec)
    assert ppt_recent_price({"medianPrice": 180}) == (None, None)
    assert ppt_recent_price({"smartMarketPrice": {"price": 300, "daysUsed": 30, "confidence": "high"}})[0] == 300
    assert ppt_recent_price({"smartMarketPrice": None, "marketPrice7Day": 280})[0] == 280
    shown_entry = {"price_ww": 219, "sales_ww": [{"price": 100, "title": "vieux"}]}
    apply_market(shown_entry, "ww", [{"price": 260, "title": "a", "url": "https://www.ebay.fr/itm/2"}],
                 "2026-12-04T00:00:00+00:00", "", basis="ventes-ppt", direct_price=250)
    assert shown_entry["price_ww"] == 250 and shown_entry["sales_ww"][0]["title"] == "a"
    assert ppt_read_today({"source_ww": {"ok": True, "basis": "ventes-ppt", "detail": PPT_RECENT_MARK + " x", "checked_at": "2026-12-04T03:00:00+00:00"}}, "2026-12-04T09:00:00+00:00")
    assert not ppt_read_today({"source_ww": {"ok": True, "basis": "ventes-ppt", "detail": "médiane PSA 10 mise à jour, détail des ventes non fourni", "checked_at": "2026-12-04T03:00:00+00:00"}}, "2026-12-04T09:00:00+00:00")
    assert not ppt_read_today({"source_ww": {"ok": True, "basis": "ventes-ppt", "checked_at": "2026-12-03T23:00:00+00:00"}}, "2026-12-04T09:00:00+00:00")
    print("selftest OK")


def drop_unmeasured_history(entry):
    """Retire les points recopiés après le dernier vrai relevé (20 juil. → 17 oct. 2026)."""
    removed = 0
    for market in ("eu", "ww"):
        key = f"history_{market}_dated"
        dated = entry.get(key)
        if not isinstance(dated, list):
            continue
        kept = []
        for pt in dated:
            day = str((pt or {}).get("d") or "")[:10]
            if LAST_REAL_READ < day <= UNMEASURED_THROUGH:
                removed += 1
                continue
            kept.append(pt)
        entry[key] = kept
        entry[f"history_{market}"] = [
            pt["p"] for pt in kept if isinstance(pt, dict) and isinstance(pt.get("p"), (int, float))
        ]
    if isinstance(entry.get("history_eu"), list):
        entry["history"] = list(entry["history_eu"])
    return removed


def ebay_q(card):
    """Mots-clés eBay : espaces = ET, (a,b) = OU.

    « (psa,psa10) » attrape « PSA 10 » comme « PSA10 ». Les noms anglais,
    français et allemands sont cherchés ensemble. Le numéro est écrit sur
    3 chiffres comme sur la carte (81 -> 081). Le filtre local sur le titre
    fait ensuite le tri fin (PSA 10, extension, lots, langues)."""
    parts = ["(psa,psa10)"]
    nums = []
    for kw in card.get("must_contain") or []:
        k = normalize(str(kw)).strip()
        if k in ("psa 10", "psa10", "psa", "10") or not k:
            continue
        if k.isdigit():
            nums.append(k)
            continue
        alts = [a.strip() for a in k.split("|") if a.strip()]
        parts.append(alts[0] if len(alts) == 1 else "(" + ",".join(alts) + ")")
    if nums:
        parts.append(nums[0].zfill(3))
    return " ".join(parts)


def to_eur(amount, currency, fx):
    try:
        value = float(amount)
    except (TypeError, ValueError):
        return None
    if value <= 0:
        return None
    cur = (currency or "EUR").upper()
    if cur == "EUR":
        return value
    if cur == "USD" and fx:
        return value * float(fx)
    return None


def ebay_app_token(client_id, secret, scope):
    if not client_id or not secret:
        return None, "secrets EBAY_CLIENT_ID / EBAY_CLIENT_SECRET absents"
    basic = base64.b64encode(f"{client_id}:{secret}".encode()).decode()
    try:
        response = requests.post(
            EBAY_TOKEN_URL,
            headers={
                "Authorization": f"Basic {basic}",
                "Content-Type": "application/x-www-form-urlencoded",
            },
            data={"grant_type": "client_credentials", "scope": scope},
            timeout=25,
        )
    except requests.RequestException as exc:
        return None, f"jeton eBay injoignable ({exc.__class__.__name__})"
    if response.status_code != 200:
        return None, f"jeton eBay refusé HTTP {response.status_code} ({scope.rsplit('/', 1)[-1]})"
    token = (response.json() or {}).get("access_token")
    if not token:
        return None, "jeton eBay vide"
    return token, None


def api_fault(response):
    try:
        body = response.json()
    except ValueError:
        return f"HTTP {response.status_code}"
    errors = body.get("errors") or []
    if not errors:
        return f"HTTP {response.status_code}"
    err = errors[0]
    message = str(err.get("message") or "")[:160]
    return f"HTTP {response.status_code} {err.get('errorId') or ''} {message}".strip()


UNWANTED = re.compile(
    r"\b(lot|lots|bundle|set of|precommande|pre ?order|pre ?sale|presale|proxy|custom|fake|replica|replique"
    r"|korean|coreen|kor|chinese|chinois|simplified|english|anglais|anglaise)\b"
)


def allowed_numbers(card):
    nums = {"10"}
    for kw in (card.get("must_contain") or []) + (card.get("must_match_one") or []) + [str(card.get("ppt_number") or "")]:
        for n in re.findall(r"\d+", str(kw)):
            nums.add(n.lstrip("0") or "0")
    return nums


def unwanted_listing(title, card):
    """Lots, précommandes, versions coréenne/chinoise/anglaise, ou autre carte citée dans le titre."""
    norm = normalize(title)
    if UNWANTED.search(norm):
        return True
    allowed = allowed_numbers(card)
    for n in re.findall(r"(?<![\w])\d{2,3}(?![\w])", norm):
        if (n.lstrip("0") or "0") not in allowed:
            return True
    return False


def collect_sales(rows, card, fx, price_of, date_of, accept=None, limit=MAX_VALID_RESULTS):
    sales = []
    for row in rows:
        title = row.get("title") or ""
        if not title_matches_card(title, card.get("must_contain") or [], card.get("must_match_one") or []):
            continue
        if unwanted_listing(title, card):
            continue
        if accept is not None and not accept(row):
            continue
        amount, currency = price_of(row)
        euros = to_eur(amount, currency, fx)
        if euros is None or not (card["price_min"] <= euros <= card["price_max"]):
            continue
        sale = {"price": round(euros, 2), "date": date_of(row), "title": title}
        link = row.get("itemWebUrl") or row.get("itemAffiliateWebUrl")
        if isinstance(link, str) and link.startswith("https://"):
            sale["url"] = link.split("?")[0]
        bids = positive_int(row.get("bidCount"))
        if bids:
            sale["bids"] = bids
        sales.append(sale)
        if len(sales) >= limit:
            break
    return sales


def auction_cutoff(now=None):
    now = now or datetime.now(timezone.utc)
    end = now.replace(microsecond=0) + timedelta(hours=AUCTION_WINDOW_HOURS)
    return end.strftime("%Y-%m-%dT%H:%M:%SZ")


def lively_auction(row):
    return (positive_int(row.get("bidCount")) or 0) >= AUCTION_MIN_BIDS


def credible_cheapest(sales):
    """Achats immédiats triés du moins cher au plus cher, sans les prix douteux."""
    prices = sorted(s["price"] for s in sales if isinstance(s.get("price"), (int, float)) and s["price"] > 0)
    if not prices:
        return []
    mid = prices[len(prices) // 2]
    return sorted((s for s in sales if s["price"] >= SUSPECT_RATIO * mid), key=lambda s: s["price"])


def floor_price(sales):
    """Cote au plus près du moins cher : moyenne des 2 annonces crédibles les moins chères."""
    low = [s["price"] for s in sales[:FLOOR_COUNT]]
    return round(sum(low) / len(low), 2) if low else None


def ebay_search(url, token, card, market, list_key, price_of, date_of, fx, mode=None):
    """mode=None : tout ; "auction" : enchères finissantes disputées ; "fixed" : achats immédiats."""
    filt = f"price:[{int(card['price_min'])}..{int(card['price_max'])}],priceCurrency:EUR"
    if market == "eu":
        filt += f",itemLocationRegion:{EU_REGION}"
    accept = None
    limit = MAX_VALID_RESULTS
    if mode == "auction":
        filt += f",buyingOptions:{{AUCTION}},itemEndDate:[..{auction_cutoff()}]"
        accept = lively_auction
    elif mode in ("fixed", "show"):
        filt += ",buyingOptions:{FIXED_PRICE}"
        limit = FIXED_POOL
    params = {"q": ebay_q(card), "category_ids": EBAY_CATEGORY, "limit": "200", "filter": filt}
    if mode == "auction":
        params["sort"] = "endingSoonest"
    elif mode in ("fixed", "show"):
        # Du moins cher au plus cher : les bonnes affaires ne passent plus sous le seuil des 40 lues.
        params["sort"] = "price"
    try:
        response = requests.get(
            url,
            headers={
                "Authorization": f"Bearer {token}",
                "X-EBAY-C-MARKETPLACE-ID": "EBAY_FR",
                "Accept": "application/json",
                "Accept-Language": "fr-FR",
            },
            params=params,
            timeout=30,
        )
    except requests.RequestException as exc:
        return [], f"{exc.__class__.__name__}", False
    if response.status_code != 200:
        return [], api_fault(response), False
    try:
        payload = response.json()
    except ValueError:
        return [], "réponse non JSON", False
    if list_key not in payload:
        # eBay omet la liste quand rien ne correspond : c'est un relevé vide, pas une panne.
        if "total" in payload:
            print(f"    0 résultat eBay pour « {params['q']} »")
            return [], None, True
        return [], "réponse sans liste de résultats", False
    rows = payload.get(list_key) or []
    print(f"    q=« {params['q']} »")
    sales = collect_sales(rows, card, fx, price_of, date_of, accept=accept, limit=limit)
    print(f"    {len(rows)} lignes, {len(sales)} retenues")
    if mode in ("fixed", "show"):
        sales = credible_cheapest(sales)[:MAX_VALID_RESULTS]
        if sales:
            print(f"    moins chères : {', '.join(str(int(x['price'])) for x in sales[:4])} €")
    return sales, None, True


def price_insights(row):
    money = row.get("lastSoldPrice") or {}
    return money.get("value"), money.get("currency")


def date_insights(row):
    raw = row.get("lastSoldDate") or ""
    return raw[:10] or None


def price_browse(row):
    # Pour une enchère, le prix qui compte est l'enchère en cours.
    money = row.get("currentBidPrice") or row.get("price") or {}
    return money.get("value"), money.get("currency")


def date_browse(row):
    raw = row.get("itemEndDate") or ""
    return raw[:10] or None


def match_ppt(rows, card):
    want_name = normalize(card.get("ppt_name") or "")
    want_num = str(card.get("ppt_number") or "").lstrip("0")
    want_set = normalize(card.get("ppt_set") or "")
    hits = []
    for row in rows:
        if want_name and want_name not in normalize(row.get("name") or ""):
            continue
        number = normalize(str(row.get("cardNumber") or ""))
        tokens = [t.lstrip("0") or "0" for t in re.split(r"\D+", number) if t]
        if want_num and want_num not in tokens:
            continue
        set_name = normalize(row.get("setName") or "")
        if want_set and want_set not in set_name:
            continue
        hits.append(row)
    if len(hits) == 1:
        return hits[0]
    return None


def ppt_quote(card, fx):
    key = os.environ.get("POKEMON_PRICE_TRACKER_API_KEY", "").strip()
    if not key:
        return [], "secret POKEMON_PRICE_TRACKER_API_KEY absent", False, None
    if not fx:
        return [], "taux USD/EUR indisponible, conversion refusée", False, None
    try:
        response = requests.get(
            "https://www.pokemonpricetracker.com/api/v2/cards",
            headers={"Authorization": f"Bearer {key}", "Accept": "application/json"},
            params={
                "language": "japanese",
                "search": card.get("ppt_search") or card.get("name"),
                "limit": "8",
                "includeEbay": "true",
            },
            timeout=30,
        )
    except requests.RequestException as exc:
        return [], f"PokemonPriceTracker {exc.__class__.__name__}", False, None
    if response.status_code != 200:
        return [], f"PokemonPriceTracker HTTP {response.status_code}", False, None
    try:
        payload = response.json()
    except ValueError:
        return [], "PokemonPriceTracker non JSON", False, None
    chosen = match_ppt(payload.get("data") or [], card)
    if not chosen:
        return [], "carte japonaise introuvable chez PokemonPriceTracker", False, None
    ebay = chosen.get("ebay") or {}
    listings = ebay.get("soldListings") or []
    sales = []
    for row in listings:
        company = str(row.get("gradingCompany") or row.get("grader") or "").upper()
        grade = str(row.get("grade") or "")
        if company and company != "PSA":
            continue
        if grade and grade not in ("10", "10.0"):
            continue
        amount = row.get("price")
        if amount is None:
            amount = row.get("soldPrice")
        euros = to_eur(amount, row.get("currency") or "USD", fx)
        if euros is None or not (card["price_min"] <= euros <= card["price_max"]):
            continue
        when = str(row.get("date") or row.get("soldDate") or "")[:10] or None
        sales.append({"price": round(euros, 2), "date": when, "title": (row.get("title") or "PSA 10")[:140]})
        if len(sales) >= MAX_VALID_RESULTS:
            break
    if sales:
        print(f"    {len(sales)} ventes PSA 10 (PokemonPriceTracker)")
        return sales, None, True, None
    grade = (ebay.get("salesByGrade") or {}).get("psa10") or {}
    usd, used = ppt_recent_price(grade)
    if usd is None:
        # medianPrice couvre toutes les ventes depuis toujours : trop ancien pour une cote.
        return [], "pas de cote PSA 10 récente", False, None
    euros = to_eur(usd, "USD", fx)
    if euros is None or not (card["price_min"] <= euros <= card["price_max"]):
        return [], f"cote PSA 10 hors fourchette ({usd} USD)", False, None
    print(f"    cote PSA 10 récente ({used}) {euros:.2f} €, sans lignes de ventes")
    return [], None, True, round(euros, 2)


def ppt_recent_price(grade):
    """smartMarketPrice (médiane qui privilégie les ventes récentes), sinon moyenne des 7 derniers jours."""
    for key in ("smartMarketPrice", "marketPrice7Day"):
        raw = grade.get(key)
        detail = ""
        if isinstance(raw, dict):
            detail = f", {raw.get('daysUsed')} j, confiance {raw.get('confidence')}"
            raw = raw.get("price", raw.get("value", raw.get("median")))
        elif key == "smartMarketPrice" and grade.get("daysUsed") is not None:
            detail = f", {grade.get('daysUsed')} j"
        try:
            value = float(raw)
        except (TypeError, ValueError):
            continue
        if value > 0:
            return value, key + detail
    return None, None


def frankfurter_usd_eur():
    try:
        response = requests.get(
            "https://api.frankfurter.app/latest",
            params={"from": "USD", "to": "EUR"},
            timeout=20,
        )
        if response.status_code != 200:
            return None
        return float(response.json()["rates"]["EUR"])
    except (requests.RequestException, ValueError, KeyError, TypeError):
        return None


def prepare_sources():
    client_id = os.environ.get("EBAY_CLIENT_ID", "").strip()
    secret = os.environ.get("EBAY_CLIENT_SECRET", "").strip()
    insights, insights_error = ebay_app_token(client_id, secret, INSIGHTS_SCOPE)
    browse, browse_error = ebay_app_token(client_id, secret, BROWSE_SCOPE)
    if browse is None and client_id and secret:
        browse, browse_error = ebay_app_token(client_id, secret, "https://api.ebay.com/oauth/api_scope")
    ppt = bool(os.environ.get("POKEMON_PRICE_TRACKER_API_KEY", "").strip())
    fx = frankfurter_usd_eur() if ppt else None
    print("=== Sources ===")
    print(f"  Marketplace Insights (ventes) : {'jeton ok' if insights else insights_error}")
    print(f"  Browse API (annonces actives) : {'jeton ok' if browse else browse_error}")
    print(f"  PokemonPriceTracker : {'clé présente' if ppt else 'secret POKEMON_PRICE_TRACKER_API_KEY absent'}")
    print(f"  Taux USD→EUR : {fx if fx else 'non chargé'}")
    print("  HTML eBay LH_Sold : non utilisé (page « Se connecter ou s'inscrire » depuis le 27 juil. 2026)")
    return {
        "insights": insights,
        "insights_error": insights_error,
        "browse": browse,
        "browse_error": browse_error,
        "fx": fx,
    }


PPT_RECENT_MARK = "cote PSA 10 récente"


def ppt_read_today(entry, now_iso):
    src = entry.get("source_ww") or {}
    return (
        bool(src.get("ok"))
        and src.get("basis") == "ventes-ppt"
        and str(src.get("detail") or "").startswith(PPT_RECENT_MARK)  # pas l'ancienne médiane « depuis toujours »
        and str(src.get("checked_at") or "")[:10] == now_iso[:10]
    )


def quote_market(card, market, sources):
    """Cote au plus près de la valeur réelle.

    1. ventes conclues (Marketplace Insights, puis PokemonPriceTracker pour le Monde) ;
    2. enchères qui finissent dans les 12 h avec au moins 5 enchères ;
    3. secours : quart le moins cher des achats immédiats.
    """
    errors = []
    fx = sources.get("fx")
    if sources.get("insights"):
        print("    Marketplace Insights")
        sales, err, measured = ebay_search(
            INSIGHTS_URL, sources["insights"], card, market, "itemSales", price_insights, date_insights, fx
        )
        if measured and sales:
            return sales, None, False, "ventes", None
        if not measured:
            errors.append(f"Marketplace Insights : {err}")
            print(f"    échec du relevé — Marketplace Insights : {err}")
    else:
        errors.append(f"Marketplace Insights : {sources.get('insights_error')}")

    if market == "ww" and card.get("ppt_search") and not sources.get("ppt_done_today"):
        print("    PokemonPriceTracker (ventes PSA 10, USD converti)")
        sales, err, measured, direct = ppt_quote(card, fx)
        if measured and sales:
            return sales, None, False, "ventes-ppt", None
        if measured and direct is not None:
            shown = []
            if sources.get("browse"):
                print("    Browse API : annonces en cours, pour le dos de la carte")
                shown, _, _ = ebay_search(
                    BROWSE_URL, sources["browse"], card, market, "itemSummaries", price_browse, date_browse, fx, mode="show"
                )
            return shown, None, False, "ventes-ppt", direct
        if err:
            errors.append(f"PokemonPriceTracker : {err}")
            print(f"    pas de vente PokemonPriceTracker — {err}")

    if not sources.get("browse"):
        errors.append(f"Browse API : {sources.get('browse_error')}")
        return [], "échec du relevé. " + " | ".join(errors), False, None, None

    print(f"    Browse API : enchères finissant sous {AUCTION_WINDOW_HOURS} h, {AUCTION_MIN_BIDS}+ enchères")
    sales, err, measured = ebay_search(
        BROWSE_URL, sources["browse"], card, market, "itemSummaries", price_browse, date_browse, fx, mode="auction"
    )
    if measured and sales:
        return sales, None, False, "encheres", None
    if not measured:
        errors.append(f"enchères : {err}")
        print(f"    échec du relevé — enchères : {err}")

    print("    Browse API : achats immédiats, quart le moins cher")
    sales, err, measured = ebay_search(
        BROWSE_URL, sources["browse"], card, market, "itemSummaries", price_browse, date_browse, fx, mode="fixed"
    )
    if measured:
        if sales:
            return sales, None, False, "annonces", floor_price(sales)
        return [], "ni vente, ni enchère disputée, ni annonce : dernier prix conservé", True, "annonces", None
    errors.append(f"achats immédiats : {err}")
    print(f"    échec du relevé — achats immédiats : {err}")
    return [], "échec du relevé. " + " | ".join(errors), False, None, None


def main():
    path = "prices.json"
    data = load_json(path, {"last_update": None, "cards": {}})
    vault = load_json("vault.json", {"cards": {}, "wishlist": []})
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    alert_log = data.setdefault("alert_log", {})
    alerts = []

    print(f"=== PAPOU VAULT update @ {now} ===")
    sources = prepare_sources()
    # PokemonPriceTracker : quota limité, une seule série d'appels par jour UTC.
    sources["ppt_done_today"] = data.get("ppt_day") == now[:10]
    print()

    ebay_ok = 0
    ebay_fail = 0
    quiet = 0
    for i, card in enumerate(CARDS, 1):
        cid = card["id"]
        print(f"\n[{cid}] ({i}/{len(CARDS)})")
        print(f"  Filtre: contient={card['must_contain']} | un_de={card['must_match_one']}")
        print(f"  Range prix: {card['price_min']}-{card['price_max']}€")
        entry = data["cards"].get(cid, {})
        drop_unmeasured_history(entry)
        vault_card = (vault.get("cards") or {}).get(cid, {})

        for market in ("eu", "ww"):
            label = "EU" if market == "eu" else "WW"
            print(f"  {'🇪🇺' if market == 'eu' else '🌎'} marché {label}")
            if market == "ww" and ppt_read_today(entry, now):
                # Une seule lecture PokemonPriceTracker par jour : elle est gardée jusqu'au lendemain.
                ebay_ok += 1
                quiet += 1
                print(f"    ○ cote ventes PokemonPriceTracker du jour conservée — {entry.get('price_ww')}€")
                continue
            try:
                sales, error, measured_empty, basis, direct = quote_market(card, market, sources)
                result = apply_market(
                    entry, market, sales, now, error,
                    measured_empty=measured_empty, basis=basis, direct_price=direct,
                )
            except Exception as exc:
                print(f"    ERREUR {label}: {exc}")
                result = apply_market(entry, market, [], now, f"échec du relevé ({exc.__class__.__name__})")
            if not result["ok"]:
                ebay_fail += 1
                print(f"    ✗ échec du relevé — {result['detail']}")
            elif result["kept"]:
                ebay_ok += 1
                quiet += 1
                print(f"    ○ pas de nouvelle vente — {result['new_price']}€ ({result.get('basis') or 'source'})")
            else:
                ebay_ok += 1
                print(f"    ✓ {result['detail']} → {result['new_price']}€ [{result.get('basis')}]")
            alerts.extend(threshold_alerts(
                card["name"], cid, market, result["old_price"], result["new_price"], vault_card, alert_log, now
            ))
            alerts.extend(sale_alerts(card["name"], cid, market, result["fresh"], alert_log, now))
            if market == "eu" and (sources.get("insights") or sources.get("browse")):
                time.sleep(1.2)

        try:
            fetched, pop_error = fetch_population(card["cert"])
        except Exception as exc:
            fetched, pop_error = None, f"PSA erreur ({exc.__class__.__name__}), saisie manuelle"
        apply_population(entry, fetched, pop_error, vault_card.get("population"))
        print(f"  population: {entry.get('population')} ({entry.get('population_source') or pop_error})")

        try:
            cm_price, cm_error = fetch_cardmarket(card.get("cardmarket_url"))
        except Exception as exc:
            cm_price, cm_error = None, f"Cardmarket erreur ({exc.__class__.__name__}), saisie manuelle"
        apply_cardmarket(entry, cm_price, cm_error, vault_card.get("price_cm"))
        print(f"  cardmarket: {entry.get('price_cm')} ({entry.get('price_cm_source') or cm_error})")

        entry["last_update"] = now
        data["cards"][cid] = entry

        if i < len(CARDS):
            delay = random.uniform(8, 14)
            print(f"  ... pause {delay:.1f}s avant carte suivante")
            time.sleep(delay)

    print("\n=== Liste de souhaits ===")
    wish_out = data.get("wishlist") if isinstance(data.get("wishlist"), dict) else {}
    for item in vault.get("wishlist") or []:
        if not isinstance(item, dict) or not item.get("id"):
            continue
        wid = item["id"]
        print(f"\n[souhait {wid}]")
        spec = wishlist_card(item)
        record = wish_out.get(wid, {})
        record["name"] = item.get("name") or wid
        record["target_price"] = positive_int(item.get("target_price"))
        if not item.get("must_contain"):
            spec["must_contain"] = ["psa", "10"] + [w for w in spec["name"].split() if len(w) > 2][:4]
        for market in ("eu", "ww"):
            try:
                sales, error, measured_empty, basis, direct = quote_market(spec, market, sources)
                result = apply_market(
                    record, market, sales, now, error,
                    measured_empty=measured_empty, basis=basis, direct_price=direct,
                )
            except Exception as exc:
                result = apply_market(record, market, [], now, f"échec du relevé ({exc.__class__.__name__})")
            kind = "lu" if result["ok"] else "échec du relevé"
            print(f"  {market}: {kind} — {result['detail']} → {result['new_price']}")
        prices = [
            record.get("price_eu") if isinstance(record.get("price_eu"), (int, float)) else None,
            record.get("price_ww") if isinstance(record.get("price_ww"), (int, float)) else None,
        ]
        known = [p for p in prices if p and p > 0]
        target = record.get("target_price")
        if target and known and min(known) <= target:
            key = f"wish:{wid}:under:{target}"
            if key not in alert_log:
                best = int(min(known))
                alerts.append({
                    "key": key,
                    "title": f"[Vault] Bonne affaire — {record['name']} à {best} €",
                    "body": (
                        f"**{record['name']}** est à {best} €, sous le plafond de {target} € "
                        f"défini dans `vault.json`.\n\n"
                        f"Collection : https://cgform-source.github.io/Poke/\n"
                    ),
                })
                alert_log[key] = best
        elif target and known and min(known) > target:
            alert_log.pop(f"wish:{wid}:under:{target}", None)
        wish_out[wid] = record
    data["wishlist"] = wish_out

    psa_ok = any(
        (data["cards"].get(c["id"]) or {}).get("population_source") == "psa" for c in CARDS
    )
    cm_ok = any(
        (data["cards"].get(c["id"]) or {}).get("price_cm_source") == "loose"
        and not (data["cards"].get(c["id"]) or {}).get("price_cm_error")
        for c in CARDS
    )
    data["sources"] = {
        "ebay": {
            "ok": ebay_fail == 0 and ebay_ok > 0,
            "checked_at": now,
            "failed_since": None if ebay_fail == 0 else LAST_REAL_READ,
            "detail": (
                f"{ebay_ok} marché(s) lu(s), dont {quiet} sans nouvelle vente."
                if ebay_fail == 0
                else (
                    f"échec du relevé sur {ebay_fail} marché(s), {ebay_ok} lu(s). "
                    f"Dernier relevé réel des ventes : {LAST_REAL_READ}. "
                    "Les prix encore affichés ne sont pas confirmés depuis."
                )
            ),
        },
        "cardmarket": {
            "ok": cm_ok,
            "checked_at": now,
            "detail": (
                "Prix loose le moins cher chez un vendeur européen."
                if cm_ok
                else "Cardmarket indisponible. Saisie manuelle du prix loose (carte non gradée, vendeur européen)."
            ),
        },
        "psa": {
            "ok": psa_ok,
            "checked_at": now,
            "detail": (
                "Population PSA 10 lue sur la fiche certificat."
                if psa_ok
                else "Population non lue. Saisie manuelle dans vault.json ou dans l'interface."
            ),
        },
    }
    if ebay_ok:
        data["last_success"] = now
    elif not data.get("last_success"):
        data["last_success"] = data.get("last_update")
    data["last_update"] = now
    if os.environ.get("POKEMON_PRICE_TRACKER_API_KEY", "").strip() and sources.get("fx"):
        data.pop("ppt_checked", None)
        data["ppt_day"] = now[:10]
    data["alert_log"] = alert_log

    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    print(f"\n✓ {path} écrit — eBay {ebay_ok}/{ebay_ok + ebay_fail} marchés")

    print("\n=== Photos (cache local, échec non bloquant) ===")
    cached = 0
    for card in CARDS:
        try:
            if cache_image(card):
                cached += 1
        except Exception as exc:
            print(f"  image {card['id']}: {exc}")
    print(f"images en cache: {cached}/{len(CARDS)} (sinon le site garde le hotlink PSA)")

    print(f"\n=== Alertes: {len(alerts)} ===")
    publish_alerts(alerts)


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        run_selftest()
    else:
        main()
