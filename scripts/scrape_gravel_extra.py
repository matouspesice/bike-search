"""Extra gravel marketplaces: bazos.sk, mtbiker.sk, biklo, radlmarkt.at, bazos.at.

Writes JSON next to the other gravel scrapes. Price band is about
8 500–40 000 Kč (ČNB euro rate, December 2026: 24.39 Kč).

Run:
    python scripts/scrape_gravel_extra.py
    python scripts/scrape_gravel_extra.py mtbiker biklo
"""
from __future__ import annotations

import json
import re
import time
import urllib.parse
import urllib.request
from html import unescape

from paths import SCRAPE_GRAVEL, ensure_layout

DATA = SCRAPE_GRAVEL
CZK_PER_EUR = 24.39
PRICE_EUR_MIN = 400
PRICE_EUR_MAX = 1640
CENA_OD = int(PRICE_EUR_MIN * CZK_PER_EUR)
CENA_DO = int(PRICE_EUR_MAX * CZK_PER_EUR)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "cs,sk;q=0.9,de-AT;q=0.8,en;q=0.6",
}


def fetch(url: str) -> str:
    last: Exception | None = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=45) as r:
                return r.read().decode("utf-8", errors="replace")
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(0.8 * (attempt + 1))
    raise last or RuntimeError(url)


def save(name: str, items: list[dict]) -> None:
    ensure_layout()
    path = DATA / name
    with open(path, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)
    print(f"  Saved {len(items)} -> {path}")


def parse_eur(raw: str) -> float | None:
    raw = unescape(raw).replace("\xa0", " ").replace("&nbsp;", " ")
    raw = raw.replace("€", "").replace("Kč", "").replace("Kc", "").strip()
    raw = re.sub(r"[^\d.,]", "", raw)
    if not raw:
        return None
    if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d{1,2})?", raw):
        raw = raw.replace(".", "").replace(",", ".")
    elif "," in raw and "." in raw:
        raw = raw.replace(".", "").replace(",", ".")
    elif "," in raw:
        raw = raw.replace(",", ".")
    elif re.fullmatch(r"\d+\.\d{3}", raw):
        raw = raw.replace(".", "")
    raw = raw.replace(" ", "")
    try:
        return float(raw)
    except ValueError:
        return None


def in_budget_eur(price: float | None) -> bool:
    return price is not None and PRICE_EUR_MIN <= price <= PRICE_EUR_MAX


# ── bazos.sk / bazos.at ─────────────────────────────────────────────────────

def _bazos_date(block: str) -> str | None:
    m = re.search(r"\[(\d{1,2})\.(\d{1,2})\.\s*(20\d{2})\]", block)
    if not m:
        return None
    d, mo, y = (int(x) for x in m.groups())
    return f"{y:04d}-{mo:02d}-{d:02d}"


def parse_bazos_list(html: str, base: str, source: str) -> list[dict]:
    items: list[dict] = []
    for block in re.split(r'<div class="inzeraty inzeratyflex">', html)[1:]:
        m_url = re.search(r'<h2 class=nadpis><a href="([^"]+)">([^<]+)</a>', block)
        if not m_url:
            continue
        path, title = m_url.groups()
        price_m = re.search(
            r'inzeratycena.*?(?:<b>)?\s*(?:<span[^>]*>)?\s*([\d\s\xa0]+)\s*(€|Kč|EUR)',
            block,
            re.DOTALL | re.I,
        )
        if not price_m:
            continue
        amount = parse_eur(price_m.group(1))
        unit = price_m.group(2).lower()
        if amount is None:
            continue
        if "kč" in unit or unit == "kc":
            price_czk = amount
            price_eur = round(amount / CZK_PER_EUR)
        else:
            price_eur = amount
            price_czk = round(amount * CZK_PER_EUR)
        if not in_budget_eur(float(price_eur)):
            continue
        loc_m = re.search(r'inzeratylok">([^<]+)<br>([^<]*)<', block)
        popis_m = re.search(r"<div class=popis>(.*?)</div>", block, re.DOTALL)
        popis = re.sub(r"<[^>]+>", " ", popis_m.group(1)) if popis_m else ""
        popis = re.sub(r"\s+", " ", unescape(popis)).strip()
        full_url = path if path.startswith("http") else base + path
        ad_id = re.search(r"/inzerat/(\d+)/", path) or re.search(r"/anzeige/(\d+)/", path)
        aid = ad_id.group(1) if ad_id else path
        img_m = re.search(r'<img[^>]+src="([^"]+)"[^>]*class="obrazek"', block)
        items.append({
            "id": aid,
            "source": source,
            "title": unescape(title).strip(),
            "description": popis,
            "price_eur": float(price_eur),
            "price_czk": float(price_czk),
            "location": (
                f"{loc_m.group(1).strip()} {loc_m.group(2).strip()}".strip()
                if loc_m
                else ""
            ),
            "url": full_url,
            "image_url": img_m.group(1) if img_m else None,
            "posted": _bazos_date(block),
        })
    return items


def _bazos_detail(item: dict) -> None:
    try:
        html = fetch(item["url"])
    except Exception as e:  # noqa: BLE001
        print(f"    detail fail {item['id']}: {e}")
        return
    m = re.search(r'<div class=["\']popisdetail["\']>(.*?)</div>', html, re.DOTALL)
    if m:
        text = re.sub(r"<[^>]+>", " ", m.group(1))
        text = re.sub(r"\s+", " ", unescape(text)).strip()
        if text:
            item["description"] = f"{item.get('description', '')} {text}".strip()[:2500]


def _wants_bazos_detail(it: dict) -> bool:
    t = f"{it['title']} {it['description']}".lower()
    if any(x in t for x in ("elektro", "e-bike", "detsk", "dětsk", "kolobež", "korčul")):
        return False
    # Skip obvious parts. A whole bike almost always says kolo/bicykel/bike/rad.
    bike = any(x in t for x in ("kolo", "bicykel", "bicykl", "bike", "fahrrad", "rad "))
    part = any(
        x in t
        for x in (
            "sada ", "kazeta", "pedál", "pedal", "plášť", "plast ", "galusk",
            "duša", "duse", "blatník", "košík", "trenaž", "kickr", "prehadzovač",
            "přehazovač", "přehazovačka",
        )
    )
    if part and not bike:
        return False
    return True


def scrape_bazos_sk() -> None:
    print("\n=== bazos.sk gravel ===")
    base = "https://sport.bazos.sk"
    # Category listing (416 ads) plus a few endurance model searches.
    seeds = [
        f"{base}/inzeraty/gravel/",
        f"{base}/?hledat=domane",
        f"{base}/?hledat=endurace",
        f"{base}/?hledat=roubaix",
        f"{base}/?hledat=checkpoint",
        f"{base}/?hledat=grizl",
    ]
    all_items: dict[str, dict] = {}
    for seed in seeds:
        print(f"  {seed}")
        empty = 0
        for page in range(12):
            crp = page * 40
            url = seed + (("&" if "?" in seed else "?") + f"crp={crp}" if crp else "")
            try:
                batch = parse_bazos_list(fetch(url), base, "bazos.sk")
            except Exception as e:  # noqa: BLE001
                print(f"    page {page+1} error: {e}")
                break
            new = 0
            for it in batch:
                if it["id"] not in all_items:
                    all_items[it["id"]] = it
                    new += 1
            print(f"    page {page+1}: {len(batch)} in budget, +{new}")
            if new == 0:
                empty += 1
                if empty >= 1:
                    break
            time.sleep(0.25)
    targets = [it for it in all_items.values() if _wants_bazos_detail(it)]
    print(f"  details {len(targets)}/{len(all_items)}")
    for i, it in enumerate(targets, 1):
        _bazos_detail(it)
        if i % 30 == 0:
            print(f"    {i}/{len(targets)}")
        time.sleep(0.15)
    save("bazos_sk_listings.json", list(all_items.values()))


def scrape_bazos_at() -> None:
    print("\n=== bazos.at gravel ===")
    base = "https://sport.bazos.at"
    all_items: dict[str, dict] = {}
    for q in ("gravel", "gravelbike", "grizl", "domane", "checkpoint", "endurace"):
        seed = f"{base}/?hledat={urllib.parse.quote(q)}"
        print(f"  {q}")
        for page in range(6):
            crp = page * 40
            url = seed + (f"&crp={crp}" if crp else "")
            try:
                html = fetch(url)
            except Exception as e:  # noqa: BLE001
                print(f"    fail: {e}")
                break
            if "vyhovuj" in html.lower() and "<h2 class=nadpis><a" not in html:
                break
            batch = parse_bazos_list(html, base, "bazos.at")
            if not batch:
                break
            new = 0
            for it in batch:
                if it["id"] not in all_items:
                    all_items[it["id"]] = it
                    new += 1
            print(f"    page {page+1}: +{new}")
            if new == 0:
                break
            time.sleep(0.25)
    for it in all_items.values():
        if _wants_bazos_detail(it):
            _bazos_detail(it)
            time.sleep(0.15)
    save("bazos_at_listings.json", list(all_items.values()))


# ── mtbiker.sk ──────────────────────────────────────────────────────────────

def _mtbiker_price(block: str) -> float | None:
    plain = unescape(block)
    m = re.search(
        r"badge-dark[^>]*>\s*<strong>\s*([\d\s\xa0.]+)",
        plain,
        re.I,
    )
    if not m:
        return None
    return parse_eur(m.group(1))


def _mtbiker_posted(block: str) -> str | None:
    m = re.search(r'class="metadata-date"[^>]*>\s*<span>([^<]+)</span>', block)
    if not m:
        return None
    label = unescape(m.group(1)).strip().lower()
    from datetime import date, timedelta

    today = date.today()
    if label in ("dnes", "heute", "today"):
        return today.isoformat()
    if label in ("včera", "vcera", "včera", "gestern"):
        return (today - timedelta(days=1)).isoformat()
    m2 = re.search(r"pred\s+(\d+)\s+d[nň]", label)
    if m2:
        return (today - timedelta(days=int(m2.group(1)))).isoformat()
    m2 = re.search(r"pred\s+(\d+)\s+t[yý]žd", label)
    if m2:
        return (today - timedelta(days=7 * int(m2.group(1)))).isoformat()
    m2 = re.search(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", label)
    if m2:
        d, mo, y = (int(x) for x in m2.groups())
        return f"{y:04d}-{mo:02d}-{d:02d}"
    return None


def parse_mtbiker(html: str) -> list[dict]:
    items: list[dict] = []
    blocks = re.split(r'<div class="bazaar-item ', html)[1:]
    for block in blocks:
        if block.startswith("bazaar-item-ad") or "bazaar-item-ad" in block[:40]:
            continue
        url_m = re.search(
            r'href="(https://www\.mtbiker\.sk/bazar/cyklistika/bicykle/[^"]+)"',
            block,
        )
        title_m = re.search(
            r'bazaar-item-title[^"]*"[^>]*>\s*<a[^>]*>\s*([^<]+?)\s*</a>',
            block,
        )
        if not (url_m and title_m):
            continue
        url = url_m.group(1)
        if not re.search(r"/\d{5,}/", url):
            continue
        price = _mtbiker_price(block)
        if not in_budget_eur(price):
            continue
        perex_m = re.search(
            r'bazaar-item-perex">\s*(.*?)\s*</div>',
            block,
            re.DOTALL,
        )
        perex = re.sub(r"<[^>]+>", " ", perex_m.group(1)) if perex_m else ""
        perex = re.sub(r"\s+", " ", unescape(perex)).strip()
        loc_m = re.search(r'class="metadata-location"[^>]*>(.*?)</span>', block, re.DOTALL)
        loc = re.sub(r"<[^>]+>", " ", loc_m.group(1)) if loc_m else ""
        loc = re.sub(r"\s+", " ", unescape(loc)).strip()
        img_m = re.search(r'<img[^>]+src="(https://[^"]+)"', block)
        aid_m = re.search(r"/(\d{5,})/", url)
        items.append({
            "id": aid_m.group(1) if aid_m else url,
            "source": "mtbiker.sk",
            "title": unescape(title_m.group(1)).strip(),
            "description": perex[:2000],
            "price_eur": float(price),
            "price_czk": round(float(price) * CZK_PER_EUR),
            "location": loc,
            "url": url.split("?")[0],
            "image_url": img_m.group(1) if img_m else None,
            "posted": _mtbiker_posted(block),
        })
    return items


def _mtbiker_detail(item: dict) -> None:
    try:
        html = fetch(item["url"])
    except Exception as e:  # noqa: BLE001
        print(f"    detail fail {item['id']}: {e}")
        return
    bits: list[str] = []
    for pat in (
        r'<meta property="og:description" content="([^"]*)"',
        r'<meta name="description" content="([^"]*)"',
    ):
        m = re.search(pat, html)
        if m:
            bits.append(unescape(m.group(1)))
    # Specification rows often carry size / year / groupset.
    for m in re.finditer(
        r'class="[^"]*(?:param|attribute|spec)[^"]*"[^>]*>(.*?)</(?:div|li|tr)>',
        html,
        re.I | re.DOTALL,
    ):
        bits.append(re.sub(r"<[^>]+>", " ", m.group(1)))
        if len(bits) > 12:
            break
    extra = re.sub(r"\s+", " ", unescape(" ".join(bits))).strip()
    if extra:
        item["description"] = f"{item.get('description', '')} {extra}".strip()[:3000]
    og = re.search(r'<meta property="og:image" content="([^"]+)"', html)
    if og and not item.get("image_url"):
        item["image_url"] = og.group(1)


def scrape_mtbiker() -> None:
    print("\n=== mtbiker.sk gravel + cestné ===")
    categories = [
        ("gravel", "https://www.mtbiker.sk/bazar/cyklistika/bicykle/gravel-a-cyklokros", 16),
        ("cestne", "https://www.mtbiker.sk/bazar/cyklistika/bicykle/cestne", 10),
    ]
    all_items: dict[str, dict] = {}
    for name, base, pages in categories:
        print(f"  {name}")
        for page in range(1, pages + 1):
            url = base if page == 1 else f"{base}/page-{page}/"
            try:
                html = fetch(url)
                batch = parse_mtbiker(html)
            except Exception as e:  # noqa: BLE001
                print(f"    page {page} error: {e}", flush=True)
                break
            new = 0
            for it in batch:
                if it["id"] not in all_items:
                    all_items[it["id"]] = it
                    new += 1
            print(f"    page {page}: {len(batch)} in budget, +{new}", flush=True)
            # A page with no bazaar cards is the end. Over-budget pages are not.
            if "bazaar-item " not in html:
                break
            time.sleep(0.3)
    print(f"  details {len(all_items)}")
    for i, it in enumerate(all_items.values(), 1):
        _mtbiker_detail(it)
        if i % 20 == 0:
            print(f"    {i}/{len(all_items)}")
        time.sleep(0.2)
    save("mtbiker_listings.json", list(all_items.values()))


# ── biklo.cz / .sk / .at ────────────────────────────────────────────────────

BIKLO_PAGES = [
    ("biklo.cz", "https://www.biklo.cz/trh/koks/sterkove-cyklokrosove-zavody-1/czech-republic-country-filter", "https://www.biklo.cz/trh/nabidka/{slug}", "CZ"),
    ("biklo.cz", "https://www.biklo.cz/trh/koks/silnicni-bajci/czech-republic-country-filter", "https://www.biklo.cz/trh/nabidka/{slug}", "CZ"),
    ("biklo.sk", "https://www.biklo.sk/trh/bicykle-1/strkove-cyklokrosove-preteky/slovakia-country-filter", "https://www.biklo.sk/trh/ponuka/{slug}", "SK"),
    ("biklo.sk", "https://www.biklo.sk/trh/bicykle-1/cestni-becci/slovakia-country-filter", "https://www.biklo.sk/trh/ponuka/{slug}", "SK"),
    ("biklo.at", "https://www.biklo.at/markt/fahrrader-1/schotter-cyclocross-rennen-1/austria-country-filter", "https://www.biklo.at/markt/angebot/{slug}", "AT"),
    ("biklo.de", "https://www.biklo.at/markt/fahrrader-1/schotter-cyclocross-rennen-1/germany-country-filter", "https://www.biklo.at/markt/angebot/{slug}", "DE"),
]


def _biklo_posts(html: str) -> tuple[list[dict], int]:
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.DOTALL)
    if not m:
        return [], 1
    nd = json.loads(m.group(1))
    posts = (
        nd.get("props", {})
        .get("pageProps", {})
        .get("initialState", {})
        .get("PageStore", {})
        .get("page_wrapper", {})
        .get("posts", {})
    )
    return list(posts.get("data") or []), int(posts.get("last_page") or 1)


def _biklo_image(pictures: list | None) -> str | None:
    if not pictures or not isinstance(pictures[0], dict):
        return None
    fn = pictures[0].get("filename") or pictures[0].get("url")
    if not fn:
        return None
    if str(fn).startswith("http"):
        return str(fn)
    return "https://admin.dirtbike.ro/storage/" + str(fn).lstrip("/")


def scrape_biklo() -> None:
    print("\n=== biklo cz/sk/at/de gravel ===")
    all_items: dict[str, dict] = {}
    for source, url, url_tpl, expect_cc in BIKLO_PAGES:
        print(f"  {source} {url}")
        try:
            first = fetch(url)
        except Exception as e:  # noqa: BLE001
            print(f"    fail: {e}")
            continue
        posts, last = _biklo_posts(first)
        pages = [posts]
        last = min(last, 8)
        for page in range(2, last + 1):
            sep = "&" if "?" in url else "?"
            try:
                more, _ = _biklo_posts(fetch(f"{url}{sep}page={page}"))
            except Exception as e:  # noqa: BLE001
                print(f"    page {page} fail: {e}")
                break
            if not more:
                break
            pages.append(more)
            time.sleep(0.35)
        kept = 0
        for post in (p for batch in pages for p in batch):
            cc = (post.get("country_code") or "").upper()
            if expect_cc and cc and cc != expect_cc:
                continue
            try:
                raw = float(post.get("price"))
            except (TypeError, ValueError):
                continue
            if cc == "CZ":
                price_czk = raw
                price_eur = round(raw / CZK_PER_EUR)
            else:
                price_eur = raw
                price_czk = round(raw * CZK_PER_EUR)
            if not in_budget_eur(float(price_eur)):
                continue
            slug = post.get("slug") or str(post.get("id"))
            city = ""
            city_obj = post.get("city")
            if isinstance(city_obj, dict):
                city = city_obj.get("name") or ""
            elif isinstance(city_obj, str):
                city = city_obj
            created = (post.get("created_at") or "")[:10] or None
            item = {
                "id": str(post.get("id") or slug),
                "source": source,
                "title": (post.get("title") or "").strip(),
                "description": (post.get("description") or "").strip()[:2500],
                "price_eur": float(price_eur),
                "price_czk": float(price_czk),
                "location": ", ".join(x for x in (city, cc or expect_cc) if x),
                "url": url_tpl.format(slug=slug),
                "image_url": _biklo_image(post.get("pictures")),
                "posted": created,
                "year": None,
            }
            cond = (post.get("product_condition") or "").strip()
            if cond:
                item["description"] = f"{item['description']} stav: {cond}".strip()
            all_items[item["url"]] = item
            kept += 1
        print(f"    kept {kept} (pages {len(pages)}/{last})")
        time.sleep(0.3)
    save("biklo_gravel_listings.json", list(all_items.values()))


# ── radlmarkt.at ────────────────────────────────────────────────────────────

_GRAVEL_HINT = re.compile(
    r"gravel|endurance|allroad|all-road|cyclocross|cyclo-cross|"
    r"grx|diverge|checkpoint|grizl|grail|nuroad|topstone|domane|"
    r"roubaix|synapse|revolt|silex|kanzo|endurace|aspero|terra",
    re.I,
)


def parse_radlmarkt(html: str) -> list[dict]:
    html = unescape(html)
    items: list[dict] = []
    seen: set[str] = set()
    for m in re.finditer(
        r'<a\s[^>]*class="listivo-listing-card-row-v2"[^>]*href="(https://www\.radlmarkt\.at/anzeige/([^"]+))"',
        html,
        re.I | re.DOTALL,
    ):
        url, slug = m.groups()
        if slug in seen:
            continue
        end = html.find("</a>", m.end())
        block = html[m.start() : end + 4] if end > 0 else html[m.start() : m.start() + 12000]
        title_m = re.search(
            r"listivo-listing-card-name-selector[^>]*>\s*([^<]+?)\s*</h3>",
            block,
            re.I,
        )
        price_m = re.search(
            r"listivo-listing-card-value-selector[^>]*>\s*([^<]+?)\s*</div>",
            block,
            re.I,
        )
        loc_m = re.search(
            r"listivo-listing-card-location-selector[^>]*>\s*([^<]+?)\s*</div>",
            block,
            re.I,
        )
        img_m = re.search(r'<img[^>]+src="(https://[^"]+)"', block)
        desc_m = re.search(
            r"listivo-listing-card-description-selector[^>]*>\s*(.*?)\s*</div>",
            block,
            re.DOTALL | re.I,
        )
        title = re.sub(r"\s+", " ", title_m.group(1)).strip() if title_m else slug
        desc = re.sub(r"<[^>]+>", " ", desc_m.group(1)) if desc_m else ""
        desc = re.sub(r"\s+", " ", desc).strip()
        if not _GRAVEL_HINT.search(f"{title} {desc}"):
            continue
        price = parse_eur(price_m.group(1)) if price_m else None
        if not in_budget_eur(price):
            continue
        seen.add(slug)
        items.append({
            "id": slug.rstrip("/"),
            "source": "radlmarkt.at",
            "title": title,
            "description": desc[:2000],
            "price_eur": float(price),
            "price_czk": round(float(price) * CZK_PER_EUR),
            "location": loc_m.group(1).strip() if loc_m else "Österreich",
            "url": url,
            "image_url": img_m.group(1) if img_m else None,
        })
    return items


def scrape_radlmarkt() -> None:
    print("\n=== radlmarkt.at gravel/endurance ===")
    base = "https://www.radlmarkt.at/anzeigen/fahrraeder/"
    all_items: dict[str, dict] = {}
    for page in range(1, 18):
        url = base if page == 1 else f"{base}page/{page}/"
        try:
            html = fetch(url)
        except Exception as e:  # noqa: BLE001
            print(f"  page {page} fail: {e}")
            break
        batch = parse_radlmarkt(html)
        print(f"  page {page}: {len(batch)} gravel-ish in budget")
        if "listivo-listing-card-row-v2" not in html:
            break
        new = 0
        for it in batch:
            if it["id"] not in all_items:
                all_items[it["id"]] = it
                new += 1
        if page > 1 and "page/" not in html and page > 3:
            break
        time.sleep(0.35)
    save("radlmarkt_listings.json", list(all_items.values()))


def main() -> None:
    import sys

    steps = {
        "bazos-sk": scrape_bazos_sk,
        "bazos-at": scrape_bazos_at,
        "mtbiker": scrape_mtbiker,
        "biklo": scrape_biklo,
        "radlmarkt": scrape_radlmarkt,
    }
    only = [a for a in sys.argv[1:] if not a.startswith("-")]
    if only:
        for name in only:
            if name not in steps:
                print(f"Unknown {name!r}; choose from {list(steps)}")
                raise SystemExit(2)
            steps[name]()
    else:
        for fn in steps.values():
            fn()
    print("\nDone extra sources.")


if __name__ == "__main__":
    main()
