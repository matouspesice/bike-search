"""Open each shortlisted gravel ad and keep it only when the live page
is still that bike: not sold, price still in budget, description still
matches gravel/endurance in XS/S for ~168 cm.
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from html import unescape
from urllib.request import Request, urlopen

from linkcheck import (
    CATEGORY_TITLES,
    WH_SOLD_MARKERS,
    extract_page_price_eur,
)

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
READ_BYTES = 450_000

DEAD_MARKERS = (
    "nicht mehr verf",
    "wurde nicht gefunden",
    "objekt wurde nicht",
    "anzeige wurde deaktiviert",
    "anzeige nicht mehr",
    "existiert nicht",
    "wurde beendet",
    "inzerát nebyl nalezen",
    "inzerat nebyl nalezen",
    "nabídka byla smazána",
    "nabidka byla smazana",
    "inzerát byl smazán",
    "inzerat bol zmazan",
    "inzerát bol vymazan",
    "tento inzerát už není",
    "tento inzerat uz neni",
    "stránka nenalezena",
    "stranka nenalezena",
    "prodáno",
    "prodano",
    "rezervováno",
    "rezervovano",
    "rezervované",
    "predané",
    "predane",
)

# Structural damage / parts bike — not a bike to buy for the rider.
DAMAGE = (
    "prasklý rám",
    "praskly ram",
    "prasknutý rám",
    "prasknuty ram",
    "rám praskl",
    "ram praskl",
    "rahmenbruch",
    "riss im rahmen",
    "rahmen gerissen",
    "po havárii",
    "po havarii",
    "po nehodě",
    "po nehode",
    "nach unfall",
    "na díly",
    "na dily",
    "na diely",
    "na náhradné diely",
    "na nahradne diely",
    "jen na díly",
    "defekter rahmen",
)

PART_TITLE = re.compile(
    r"\b(sada|kazeta|pedál\w*|pedal\w*|plášť|plast|galusk\w*|duše|duse|"
    r"blatník|blatnik|košík|kosik|trenaž\w*|trenazer|kickr|přehazovač\w*|"
    r"prehadzovač\w*|sedlovka|řidítka|riadenie|kormidlo|pláště|galusky)\b",
    re.I,
)
BIKE_TITLE = re.compile(
    r"\b(kolo|bicykel|bicykl|bike|fahrrad|rad\b|gravelbike|rám|ram\b|rahmen)\b",
    re.I,
)


def _fetch(url: str) -> tuple[int, str, str]:
    req = Request(url, headers={"User-Agent": UA, "Accept": "text/html", "Accept-Language": "cs,sk,de;q=0.8"})
    try:
        with urlopen(req, timeout=20) as r:
            body = r.read(READ_BYTES).decode("utf-8", "ignore")
            return r.status, r.geturl(), body
    except Exception as e:  # noqa: BLE001
        return int(getattr(e, "code", 0) or -1), url, ""


def _title(body: str) -> str:
    m = re.search(r"<title[^>]*>(.*?)</title>", body, re.S | re.I)
    return unescape(m.group(1)).strip().lower() if m else ""


def _is_dead(url: str, code: int, final: str, body: str) -> bool:
    if code in (404, 410, 403) or code < 0:
        return True
    low = body.lower()
    title = _title(body)
    if "willhaben.at" in url:
        if any(k in title for k in CATEGORY_TITLES):
            return True
        if any(s in low for s in WH_SOLD_MARKERS):
            return True
        m = re.search(r"-(\d{6,})/?$", url) or re.search(r"/(\d{6,})/?$", url)
        ad_id = m.group(1) if m else None
        if ad_id and ad_id not in final:
            return True
        return False
    if any(k in title for k in DEAD_MARKERS):
        return True
    if any(k in low[:8000] for k in ("inzerát nebyl nalezen", "inzerat bol zmazan", "anzeige nicht mehr")):
        return True
    return False


_BOILERPLATE = (
    "gratis inserieren",
    "angebote. günstig",
    "größte marktplatz",
    "největší cyklobazar",
)


def _meta_desc(body: str) -> str:
    bits: list[str] = []
    for pat in (
        r'<meta property="og:description" content="([^"]*)"',
        r'<meta name="description" content="([^"]*)"',
    ):
        m = re.search(pat, body, re.I)
        if m:
            bit = unescape(m.group(1))
            low = bit.lower()
            if any(b in low for b in _BOILERPLATE):
                continue
            if "angebote" in low and "willhaben" in low:
                continue
            bits.append(bit)
    for pat in (
        r'<div class=["\']popisdetail["\']>(.*?)</div>',
        r'bazaar-item-perex">\s*(.*?)\s*</div>',
    ):
        m = re.search(pat, body, re.I | re.S)
        if m:
            chunk = re.sub(r"<[^>]+>", " ", m.group(1))
            bits.append(unescape(chunk)[:1800])
    m = re.search(
        r'data-testid="ad-description-Beschreibung"(.*?)</section>',
        body,
        re.I | re.S,
    )
    if not m:
        m = re.search(
            r'data-testid="ad-description-Beschreibung"(.*?)</div>\s*</div>',
            body,
            re.I | re.S,
        )
    if m:
        chunk = re.sub(r"<[^>]+>", " ", m.group(1))
        chunk = re.sub(r"^[^>]*>", "", chunk)
        bits.append(unescape(chunk)[:1800])
    text = unescape(" ".join(bits))
    text = re.sub(r"\s+", " ", text).strip()
    return text[:2500]


def _page_price_czk_or_eur(url: str, body: str) -> tuple[float | None, float | None]:
    """Return (price_eur, price_czk) when the page states one of them."""
    low = body.lower()
    if any(h in url for h in ("bazos.cz", "sbazar.cz", "cyklobazar.cz", "biklo.cz")):
        m = re.search(r"([\d\s\xa0]{3,})\s*(?:&nbsp;)?\s*K[cč]", body, re.I)
        if m:
            digits = re.sub(r"[^\d]", "", m.group(1))
            if digits and len(digits) >= 4:
                return None, float(digits)
    if "bazos.sk" in url or "bazos.at" in url or "mtbiker.sk" in url:
        m = re.search(
            r'(?:inzeratycena|badge-dark)[\s\S]{0,180}?([\d][\d\s\xa0.]{1,12})\s*(?:&nbsp;)?\s*(?:€|EUR)',
            body,
            re.I,
        )
        if m:
            raw = re.sub(r"[^\d]", "", m.group(1))
            if raw:
                return float(raw), None
    eur = extract_page_price_eur(url, low if "willhaben" in url or "radbazar" in url else body)
    return eur, None


def _is_parts(title: str, text: str) -> bool:
    if not PART_TITLE.search(title):
        return False
    return BIKE_TITLE.search(title) is None and BIKE_TITLE.search(text[:400]) is None


def _is_damaged(text: str) -> bool:
    t = text.lower()
    return any(k in t for k in DAMAGE)


def _blurb(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"(?i)^inzerát č\.\s*\d+:.*?\bpopis:\s*", "", text)
    text = re.sub(r"(?i)inzerát č\.\s*\d+:.*$", "", text).strip()
    # Drop boilerplate tails common on bazars.
    text = re.sub(r"(?i)(bazos|bazoš|mtbiker bazár|biklo).*$", "", text).strip()
    if len(text) > 240:
        text = text[:237].rsplit(" ", 1)[0] + "…"
    return text


def _check_one(entry: dict, evaluate) -> dict | None:
    url = entry.get("url") or ""
    if not url:
        return None
    code, final, body = _fetch(url)
    if _is_dead(url, code, final, body):
        return None
    live = _meta_desc(body)
    title = entry.get("title") or ""
    # Prefer the live description. Keep the scraped one when the page
    # only exposes a short social snippet.
    scraped = entry.get("description") or ""
    text = live if len(live) >= 80 else f"{live} {scraped}".strip()
    if _is_damaged(f"{title} {text}"):
        return None
    if _is_parts(title, text):
        return None
    price_eur, price_czk = _page_price_czk_or_eur(url, body)
    listed = entry.get("price_eur")
    live_eur = None
    if price_czk and price_czk >= 1000:
        live_eur = price_czk / 24.39
    elif price_eur and price_eur >= 50:
        live_eur = price_eur
    # Ignore a parse that is nowhere near the scraped price (related-product JSON).
    if live_eur and listed and abs(live_eur - float(listed)) / float(listed) <= 0.35:
        entry["price_eur"] = round(live_eur)
        entry["price_czk"] = round(live_eur * 24.39)
    elif live_eur and not listed:
        entry["price_eur"] = round(live_eur)
        entry["price_czk"] = round(live_eur * 24.39)
    meta = evaluate(f"{title} {text}", entry.get("price_eur"), title)
    if not meta:
        return None
    # Live page disagreed with the list snippet (wrong size, wrong bike).
    entry.update(meta)
    entry["blurb"] = _blurb(text or scraped)
    entry["checked"] = True
    entry["url"] = url
    return entry


def confirm_listings(entries: list[dict], evaluate, workers: int = 12) -> tuple[list[dict], int]:
    with ThreadPoolExecutor(max_workers=workers) as ex:
        checked = list(ex.map(lambda e: _check_one(e, evaluate), entries))
    live = [e for e in checked if e]
    return live, len(entries) - len(live)
