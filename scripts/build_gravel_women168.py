"""Build a gravel / endurance search profile for a woman ~168 cm.

Targets:
  - gravel OR endurance road (Domane, Endurace, Roubaix, Synapse, …)
  - frame size XS/S or ~47–53 cm
  - model year 2021+
  - budget €400–€1640 (≈ 10–40 tis. Kč, kurz 24,39)
  - prefer carbon frame and/or Shimano 105+/GRX / SRAM Rival+
  - exclude race-aero, MTB fully, e-bike, pure trekking city bikes

Output:
    data/deals/merged_deals_gravel168.json
    data/reports/report_gravel168.html
    data/reports/report_gravel168.txt

Run:
    python mtb/scripts/scrape_gravel.py
    python mtb/scripts/build_gravel_women168.py
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from analyze_trail import attr_map, full_text, listing_url
from analyze_trail import price_eur as wh_price_eur
from build_road_women168 import (
    condition_bonus,
    groupset_tier,
    has_carbon_frame,
    road_year,
)
from size_fit_168 import frame_fit_168
from export_report import export as export_report
from image_urls import willhaben_image
from paths import (
    DEALS,
    MERGED_GRAVEL168,
    REPORT_GRAVEL168_HTML,
    REPORT_GRAVEL168_TXT,
    SCRAPE_GRAVEL,
    ensure_layout,
)

SHOP_NEW_JSON = DEALS / "new_shop_gravel168.json"

OUT_JSON = MERGED_GRAVEL168
OUT_HTML = REPORT_GRAVEL168_HTML
OUT_TXT = REPORT_GRAVEL168_TXT
DATA = SCRAPE_GRAVEL

MIN_YEAR = 2019  # was 2021 — more stock; older still scored lower
# ČNB 7. 12. 2026: 1 EUR = 24,39 Kč. Strop ~40 000 Kč.
CZK_PER_EUR = 24.39
PRICE_EUR_MIN = 400
PRICE_EUR_MAX = 1640  # ≈ 40 000 Kč
PRICE_CZK_MAX = 40500
UNKNOWN_SCORE_MIN = 8  # was 10 — keep more size-unknown ads

AT_SOURCES = {"willhaben.at", "radbazar.at", "radlmarkt.at", "biklo.at", "bazos.at"}
CZ_SOURCES = {"bazos.cz", "sbazar.cz", "cyklobazar.cz", "biklo.cz"}
SK_SOURCES = {"bazos.sk", "mtbiker.sk", "biklo.sk"}
DE_SOURCES = {"biklo.de"}

GENERIC_SOURCES = {
    "bazos.cz": DATA / "bazos_listings.json",
    "sbazar.cz": DATA / "sbazar_listings.json",
    "cyklobazar.cz": DATA / "cyklobazar_listings.json",
    "radbazar.at": DATA / "radbazar_listings.json",
    "buycycle.com": DATA / "buycycle_listings.json",
    "bazos.sk": DATA / "bazos_sk_listings.json",
    "bazos.at": DATA / "bazos_at_listings.json",
    "mtbiker.sk": DATA / "mtbiker_listings.json",
    "biklo": DATA / "biklo_gravel_listings.json",
    "radlmarkt.at": DATA / "radlmarkt_listings.json",
}

# GRX is the gravel groupset equivalent of 105+
GROUP_GRAVEL_EXTRA = r"(?:\bgrx\b|shimano\s*grx|sram\s*apex\s*axs)"
GROUP_MID = r"(?:\btiagra\b|\bapex\b|\bsora\b|\bgrx\s*400\b|\bmicroshift\b)"


def carbon_ok(text: str) -> bool:
    """Carbon frame, or loose 'karbon/carbon' in ad (common on CZ bazars)."""
    t = text.lower().replace("karbón", "karbon")
    # Alu frame with a carbon fork (or Cube C:62 fork) is not a carbon frame.
    # has_carbon_frame() treats any "c:62" as carbon, including a fork.
    if re.search(
        r"hlin[ií]kov\w*\s*r[aá]m|aluminium\b|aluminum\b|"
        r"alu(?:minium)?\s*(?:rám|rahmen|frame)|rám\s*(?:je\s*)?(?:z\s*)?hlin",
        t,
    ) and not re.search(r"karbonov[ýy]\s*r[aá]m|carbon\s*frame|carbonrahmen", t):
        return False
    if has_carbon_frame(text):
        return True
    t = text.lower()
    if re.search(r"\b(?:alu(?:minium)?|hlin[ií]k|alloy)\b", t) and not re.search(
        r"\b(?:karbon(?:ov[ýy])?\s*r[aá]m|carbon\s*frame|carbonrahmen)\b", t
    ):
        return False
    if re.search(r"\b(?:karbon|carbon)\b", t):
        if re.search(r"(?:karbon|carbon)\s*(?:kola|zaplet|wheel|laufrad|gabel|vidlic|fork)", t):
            return False
        return True
    return False


def is_wrong_category(text: str) -> tuple[bool, str]:
    t = text.lower()
    bad = [
        "mountainbike", "mountain bike", " mtb ", "enduro", "trailbike",
        "celoodpruž", "celoodpruz", "fully", "full suspension", "hardtail",
        "e-bike", "e bike", "ebike", "pedelec", "bosch motor",
        "elektrokolo", "elektro kolo", "elektrofahrrad", "elektro bicykel",
        "fatbike", "bmx", "downhill", "freeride",
        "hardtail", "lefty", "29er",
        "kinder", "kinderrad", "dětsk", "detsk", "junior",
        "koloběž", "kolobez", "skládač", "skladacka", "folding",
        "citybike", "city bike", "městské", "mestské", "hollandrad", "cruiser",
        "triathlonrad", "triathlon bike", "zeitfahr", "tt bike", "time trial",
        "rahmen only", "jen rám", "nur rahmen", "frameset only", "frameset",
        "rámová sada", "ramova sada", "rámova sada", "rahmenset", "frame set",
        "laufradsatz", "wheelset",
        # fishing / non-bike noise from bazos
        "kaprář", "kaprař", "prut ", "pruty", "feeder", "rybář", "rybar",
        # aggressive race aero (not endurance)
        "aeroad", "madone", "propel", "systemsix", "supersix evo",
        "tarmac", "aethos", "emonda", "allez", "venge",
        "dogma", "ultimate cf", "canyon ultimate",
    ]
    # Race bikes that share a name with a gravel model.
    if re.search(r"\baddict\b", t) and "gravel" not in t:
        return True, "race addict"
    if re.search(r"\btcr\b", t) and "gravel" not in t:
        return True, "race tcr"
    if re.search(r"\bfoil\b", t):
        return True, "race foil"
    for kw in bad:
        if kw in t:
            return True, kw.strip()
    mtb_models = [
        "stumpjumper", "fuel ex", "spectral", "capra", "slash", "process 1",
        "stereo 1", "jeffsy", "sight", "nomad", "bronson",
    ]
    if any(m in t for m in mtb_models):
        return True, "mtb model"
    return False, ""


def is_gravel_or_endurance(text: str) -> bool:
    t = text.lower()
    signals = [
        "gravel", "gravelbike", "gravel bike", "allroad", "all-road", "all road",
        "endurance", "ausdauer", "gran fondo", "sportive",
        "cyclocross", "cyclo-cross", "crossbike", "cx bike",
    ]
    models = [
        "diverge", "crux", "checkpoint", "domane", "Boone", "boone",
        "roubaix", "sequoia", "synapse", "topstone", "superx",
        "endurace", "grizl", "grial", "grail", "inflite", "allroad",
        "contend", "defy", "revolt", "devote",  # devote = Liv gravel
        "nuroad", "attain", "silex", "gestalt", "aspero", "áspero",
        "scultura endur", "reacto endur", "fairfax", "larkspur",
        "addict gravel", "speedster gravel", "crater lake",
        "mallet", "midnight", "surplus", "straggler", "cross check",
        "open up", "open u.p", "santa cruz stigmata", "ritchey outback",
        "canyon grail", "canyon grizl", "specialized diverge",
        "trek checkpoint", "trek domane", "cannondale topstone",
        "giant revolt", "liv devote", "cube nuroad", "focus atlas",
        "orbea terra", "bianchi infinito", "bianchi Impulso", "impulso",
        "felt breed", "ridley kanzo", "kanzo", "whyte tourus", "tourus",
        "triban", "rc 520", "gravel 2", "grinder",
    ]
    if any(s in t for s in signals):
        return True
    if any(m.lower() in t for m in models):
        return True
    if re.search(GROUP_GRAVEL_EXTRA, t):
        return True
    return False


def groupset_tier_gravel(text: str) -> str:
    t = text.lower()
    # GRX 400 is 10-speed (Tiagra level). Don't let the bare "grx" rule promote it.
    if re.search(r"grx[\w\s]{0,10}400\b", t) and not re.search(
        r"grx[\w\s]{0,10}(?:6|8)00\b", t
    ):
        return "mid"
    if re.search(GROUP_GRAVEL_EXTRA, t):
        return "105+"
    # Bare "105" is common in CZ/AT ads. "brzdy 105" is not the groupset.
    t_group = re.sub(
        r"(?:brzd\w*|brakes?|kotou[cč]\w*|rotor\w*)\s*(?:shimano\s*)?105\b",
        " ",
        t,
    )
    t_group = re.sub(r"\b105\s*(?:brzd\w*|brakes?)\b", " ", t_group)
    if re.search(r"\b105\b|\bultegra\b|\bdura[\s\-]?ace\b|\brival\b|\bforce\b", t_group):
        return "105+"
    base = groupset_tier(text)
    if base == "105+":
        return "105+"
    if re.search(GROUP_MID, t):
        return "mid"
    return base


def score_gravel(
    text: str,
    price_eur: float | None,
    year: int | None,
    fit_class: str,
    carbon: bool,
    group: str,
) -> tuple[int, list[str]]:
    t = text.lower()
    score = 0
    notes: list[str] = []

    if year:
        if year >= 2024:
            score += 5
            notes.append(f"MY{year}")
        elif year >= 2022:
            score += 4
            notes.append(f"MY{year}")
        elif year >= MIN_YEAR:
            score += 2
            notes.append(f"MY{year}")
    else:
        score -= 1
        notes.append("year?")

    if carbon:
        score += 4
        notes.append("carbon frame")
    if group == "105+":
        score += 4
        notes.append("105+/GRX")
    elif group == "mid":
        score += 1
        notes.append("mid group")
    elif group == "entry":
        score -= 2
        notes.append("entry group")

    if carbon or group == "105+":
        score += 2
        notes.append("ideal spec")
    elif group == "mid":
        notes.append("ok spec")
    else:
        score -= 2
        notes.append("spec?")

    if "gravel" in t or "grx" in t:
        score += 2
        notes.append("gravel")
    elif "endurance" in t or any(
        m in t for m in ("domane", "endurace", "roubaix", "synapse", "defy", "contend")
    ):
        score += 2
        notes.append("endurance")

    for kw in ("damen", "frauen", "women", "wsd", "ladies", "dámské", "damske"):
        if kw in t:
            score += 2
            notes.append("women")
            break

    if "vb" in t or "dohodou" in t or "smlouvou" in t or "verhandlungsbasis" in t:
        score += 1
        notes.append("VB")

    if price_eur and price_eur <= 1200:
        score += 2
        notes.append("good price")
    if price_eur and price_eur <= 900:
        score += 2
        notes.append("steal?")
    # A 38–40k bike on Tiagra/Apex without carbon is a weak deal.
    if price_eur and price_eur >= 1400 and group != "105+" and not carbon:
        score -= 4
        notes.append("drahé na výbavu")

    c_score, c_notes = condition_bonus(text)
    score += c_score
    notes.extend(c_notes[:4])

    if fit_class == "likely_fit":
        score += 3
    elif fit_class == "unlikely":
        score -= 10

    return score, notes


def evaluate(text: str, price_eur: float | None, title: str = "") -> dict | None:
    bad, _ = is_wrong_category(text)
    if bad:
        return None

    if not is_gravel_or_endurance(text):
        return None

    # Pure trekking without gravel/endurance signal already fails above;
    # also drop obvious touring bags-only city trekking
    t = text.lower()
    if "trekking" in t and "gravel" not in t and "endurance" not in t and "grx" not in t:
        if not any(m in t for m in ("domane", "endurace", "roubaix", "synapse", "checkpoint", "diverge")):
            return None

    if price_eur is not None and (price_eur < PRICE_EUR_MIN or price_eur > PRICE_EUR_MAX):
        return None

    year = road_year(text)
    # Soft year: keep ads without year (common on CZ bazars); reject only clearly old.
    if year is not None and year < MIN_YEAR:
        return None

    carbon = carbon_ok(text)
    group = groupset_tier_gravel(text)

    if group == "entry" and not carbon:
        return None
    # Accept: carbon, 105+/GRX, or mid (Tiagra/Apex/Sora) — not bare unknown alu.
    if not (carbon or group in ("105+", "mid")):
        return None

    fit_class, fit_label = frame_fit_168(text, title)
    if fit_class == "unlikely":
        return None

    score, notes = score_gravel(text, price_eur, year, fit_class, carbon, group)
    spec = "carbon" if carbon else ""
    if group == "105+":
        spec = f"{spec}+105+".strip("+") if spec else "105+"
    elif group == "mid":
        spec = f"{spec}+mid".strip("+") if spec else "mid"
    elif group == "entry":
        spec = f"{spec}+entry".strip("+") if spec else "entry"
    if not spec:
        spec = "spec?"

    kind = "gravel" if ("gravel" in t or "grx" in t) else "endurance"

    return {
        "year": year,
        "travel": f"{kind}|{spec}",
        "fit": fit_label,
        "fit_class": fit_class,
        "score": score,
        "notes": notes,
        "carbon": carbon,
        "groupset": group,
    }


def _normalize_money(item: dict) -> float | None:
    """Prefer the currency the ad was listed in, then convert at the ČNB rate."""
    czk = item.get("price_czk")
    eur = item.get("price_eur")
    src = (item.get("source") or "").lower()
    listed_czk = czk is not None and any(
        h in src for h in ("bazos.cz", "sbazar", "cyklobazar", "biklo.cz")
    )
    if listed_czk:
        price_eur = round(float(czk) / CZK_PER_EUR)
        item["price_czk"] = float(czk)
        item["price_eur"] = price_eur
        return float(price_eur)
    if eur is not None:
        item["price_eur"] = float(eur)
        item["price_czk"] = round(float(eur) * CZK_PER_EUR)
        return float(eur)
    if czk is not None:
        price_eur = round(float(czk) / CZK_PER_EUR)
        item["price_czk"] = float(czk)
        item["price_eur"] = price_eur
        return float(price_eur)
    return None


def _freshness(posted: str | None) -> tuple[int, list[str]]:
    if not posted:
        return 0, []
    from datetime import date

    try:
        y, m, d = (int(x) for x in posted[:10].split("-"))
        age = (date.today() - date(y, m, d)).days
    except ValueError:
        return 0, []
    if age < 0 or age > 800:
        return 0, []
    if age <= 14:
        return 3, [f"čerstvé ({age} dní)"]
    if age <= 45:
        return 2, [f"nedávné ({age} dní)"]
    if age <= 90:
        return 1, [f"{age} dní"]
    if age > 200:
        return -1, [f"starší ({age} dní)"]
    return 0, []


def from_generic(source: str, path: Path) -> list[dict]:
    if not path.exists():
        return []
    out: list[dict] = []
    for item in json.load(open(path, encoding="utf-8")):
        text = " ".join([
            item.get("title", ""),
            item.get("description", ""),
            item.get("body", ""),
        ])
        if item.get("year"):
            text += f" model {item['year']}"
        draft = {
            "source": item.get("source", source),
            "price_eur": item.get("price_eur"),
            "price_czk": item.get("price_czk"),
        }
        price = _normalize_money(draft)
        meta = evaluate(text, price, item.get("title", ""))
        if not meta:
            continue
        fresh, fresh_notes = _freshness(item.get("posted"))
        meta["score"] = meta.get("score", 0) + fresh
        meta["notes"] = list(meta.get("notes") or []) + fresh_notes
        out.append({
            "source": item.get("source", source),
            "id": item.get("id"),
            "title": (item.get("title", "") or "")[:120],
            "price_eur": draft.get("price_eur"),
            "price_czk": draft.get("price_czk"),
            "location": item.get("location", ""),
            "url": item.get("url", ""),
            "image_url": item.get("image_url"),
            "posted": item.get("posted"),
            "description": (item.get("description") or "")[:2500],
            **meta,
        })
    return out


def from_willhaben() -> list[dict]:
    p = DATA / "at_listings.json"
    if not p.exists():
        return []
    out: list[dict] = []
    for item in json.load(open(p, encoding="utf-8")):
        text = full_text(item)
        price = wh_price_eur(item)
        a = attr_map(item.get("attributes", {}))
        title = a.get("HEADING", item.get("description", ""))
        draft = {"source": "willhaben.at", "price_eur": price, "price_czk": None}
        price = _normalize_money(draft)
        meta = evaluate(text, price, title)
        if not meta:
            continue
        out.append({
            "source": "willhaben.at",
            "id": item.get("id"),
            "title": (title or "")[:120],
            "price_eur": draft.get("price_eur"),
            "price_czk": draft.get("price_czk"),
            "location": f"{a.get('POSTCODE', '')} {a.get('LOCATION', '')}, {a.get('STATE', '')}".strip(", "),
            "url": listing_url(item),
            "image_url": willhaben_image(item.get("attributes", {})),
            "description": (item.get("description") or "")[:2500],
            **meta,
        })
    return out


def source_key(name: str) -> str:
    return (name or "").split(" (")[0]


def _reject_after_check(entry: dict) -> str:
    """Drop ads the live text shows are the wrong size, beat up, or too basic."""
    text = " ".join([
        entry.get("title") or "",
        entry.get("blurb") or "",
        entry.get("description") or "",
    ]).lower()
    if entry.get("fit_class") != "likely_fit":
        return "velikost z popisu nejde"
    fit = str(entry.get("fit") or "")
    if re.fullmatch(r"4[4-8]", fit):
        return "rám pod 49 cm je na 168 cm krátký"
    for m in re.finditer(r"(\d{3})\s*[–\-]\s*(\d{3})\s*cm", text):
        lo, hi = int(m.group(1)), int(m.group(2))
        if not (140 <= lo <= hi <= 210):
            continue
        if hi <= 165:
            return f"v inzerátu výška jen do {hi} cm"
        if lo >= 170:
            return f"v inzerátu až od {lo} cm"
    if re.search(r"do\s*16[0-5]\s*cm", text):
        return "sedí spíš do 165 cm"
    if "různých velikost" in text or ("veľkostiach" in text and "máme" in text):
        return "obchod má víc velikostí, není to jedno kolo"
    if re.search(r"velikost\s*5[0-2]\s*,\s*5[4-6]\s*,\s*5[68]", text):
        return "katalog více velikostí, není to jedno kolo"
    title = (entry.get("title") or "").lower()
    if re.search(r"silničn|silnicn", title) and not re.search(
        r"gravel|endurance|endurace|domane|defy|roubaix|axial|attain|diverge|silex",
        title,
    ):
        return "obecná silnička bez gravel modelu"
    if re.search(r"1[67]0\s*[-–]\s*1[89]0", text):
        return "prodávající píše 170–180 cm"
    if re.search(r"od\s*168\s*cm\s*do\s*1[78]0", text):
        return "M, až od 168 cm"
    if re.search(r"(?:velikost|veľkosť|velkost|vel\.)\s*m\b", text) and not re.search(
        r"(?:velikost|veľkosť|velkost|vel\.)\s*s\b", text
    ):
        return "prodávající píše velikost M"
    if re.search(r"\b(?:sora|claris)\b", text) and not re.search(r"\b(?:grx|105|ultegra|rival)\b", text):
        return "sora/claris"
    if re.search(r"\b(?:dítě|dite)\b", text) or "jezdilo dít" in text:
        return "dětské / odřené"
    if "vycentrovat" in text or "vycentrovat" in text:
        return "kolo potřebuje centrovat"
    if "trek" in text and re.search(r"(?:vel|rám|rahmen|size).{0,16}\b54\b", text):
        return "Trek 54 je na 168 cm velké"
    years = [int(y) for y in re.findall(r"\b(20[0-2]\d)\b", text) if int(y) <= 2026]
    if years and max(years) < MIN_YEAR:
        return f"ročník {max(years)} je starší než {MIN_YEAR}"
    posted = str(entry.get("posted") or "")
    if posted and posted < "2026-06-01":
        return "inzerát visí déle než půl roku"
    return ""


def _dedupe_same_bike(entries: list[dict]) -> list[dict]:
    """Same bike posted twice (Topstone on bazos and cyklobazar, Bulls 52 twice)."""

    def sig(e: dict) -> tuple | None:
        blob = f"{e.get('title') or ''} {e.get('blurb') or ''}".lower()
        price = int(e.get("price_czk") or 0)
        fit = str(e.get("fit") or "")
        if "topstone" in blob and price == 30000:
            return ("topstone", 30000)
        if "bulls" in blob and price == 22000 and "52" in fit:
            return ("bulls", 22000, "52")
        return None

    best: dict[tuple, dict] = {}
    order: list[tuple] = []
    passthrough: list[dict] = []
    for e in entries:
        key = sig(e)
        if key is None:
            passthrough.append(e)
            continue
        prev = best.get(key)
        if prev is None:
            best[key] = e
            order.append(key)
            continue
        if len(e.get("blurb") or "") > len(prev.get("blurb") or ""):
            best[key] = e
    return passthrough + [best[k] for k in order]


def main() -> None:
    merged: list[dict] = []
    merged.extend(from_willhaben())
    for src, path in GENERIC_SOURCES.items():
        merged.extend(from_generic(src, path))

    kept: list[dict] = []
    seen: set[str] = set()
    for m in merged:
        url = m.get("url") or ""
        if url and url in seen:
            continue
        fit_ok = m.get("fit_class") == "likely_fit"
        year = m.get("year")
        # Unknown size only if clear women's / small-rider signal — most "unknown"
        # ads are actually M/L frames without a size in the title.
        notes_l = " ".join(m.get("notes") or []).lower()
        title_l = (m.get("title") or "").lower()
        women_signal = (
            "women" in notes_l
            or any(
                k in title_l
                for k in (
                    "damen", "frauen", "women", "wsd", "ladies", "dámsk", "damsk",
                    "liv ", "devote", "aura", "avail",
                )
            )
        )
        unknown_ok = (
            m.get("fit_class") == "unknown"
            and women_signal
            and (year is None or year >= MIN_YEAR)
            and m.get("score", 0) >= UNKNOWN_SCORE_MIN
            and (m.get("carbon") or m.get("groupset") in ("105+", "mid"))
        )
        if fit_ok or unknown_ok:
            if url:
                seen.add(url)
            kept.append(m)

    if "--no-verify" not in sys.argv:
        from gravel_verify import confirm_listings

        print(f"Opening {len(kept)} ads and checking the live description...")
        kept, dropped = confirm_listings(kept, evaluate)
        print(f"  dropped {dropped} (sold, wrong bike, bad size/price), {len(kept)} confirmed")
        for m in kept:
            fresh, fresh_notes = _freshness(m.get("posted"))
            if fresh or fresh_notes:
                m["score"] = m.get("score", 0) + fresh
                m["notes"] = list(m.get("notes") or []) + fresh_notes
        reasons: dict[str, int] = {}
        filtered: list[dict] = []
        for m in kept:
            why = _reject_after_check(m)
            if why:
                reasons[why] = reasons.get(why, 0) + 1
                continue
            filtered.append(m)
        print(f"  dropped {len(kept) - len(filtered)} after reading descriptions: {reasons}")
        kept = _dedupe_same_bike(filtered)

    kept.sort(key=lambda x: (-x.get("score", 0), x.get("price_eur") or 9999))

    by_src: dict[str, int] = {}
    for m in kept:
        sk = source_key(m.get("source", "?"))
        by_src[sk] = by_src.get(sk, 0) + 1

    at_deals = [m for m in kept if source_key(m.get("source", "")) in AT_SOURCES]
    cz_deals = [m for m in kept if source_key(m.get("source", "")) in CZ_SOURCES]

    shop_new: list[dict] = []
    if SHOP_NEW_JSON.exists():
        raw = json.load(open(SHOP_NEW_JSON, encoding="utf-8"))
        shop_new = list(raw.get("items") or [])
        shop_new.sort(key=lambda x: (bool(x.get("over_budget")), x.get("price_czk") or 999999))

    report = {
        "page_title": "Gravel / Endurance — žena ~168 cm — report",
        "heading": "Gravel / Endurance — žena ~168 cm (XS/S, ≈47–53 cm)",
        "subtitle": (
            f"bazar do ~40 tis. Kč (€{PRICE_EUR_MIN:.0f}–€{PRICE_EUR_MAX:.0f}, kurz 24,39) · "
            f"XS/S pro ~168 cm · každý odkaz otevřený, cena a popis sedí · "
            f"Česko, Slovensko, Rakousko, Německo"
        ),
        "fit_label": "XS/S (≈47–53 cm)",
        "price_min_eur": PRICE_EUR_MIN,
        "price_max_eur": PRICE_EUR_MAX,
        "by_source": by_src,
        "pinned": [],
        "top_at": at_deals[:30],
        "top_cz": cz_deals[:20],
        "top_market": [],
        "top": kept[:50],
        "all": kept,
        "shop_new": shop_new,
    }
    ensure_layout()
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    html_path, txt_path = export_report(report, html_out=OUT_HTML, txt_out=OUT_TXT)

    print(
        f"Gravel/endurance ~168 cm (XS/S), €{PRICE_EUR_MIN:.0f}-{PRICE_EUR_MAX:.0f}, "
        f"MY{MIN_YEAR}+ or year?, carbon|105+/GRX|mid"
    )
    print("Counts by source:", by_src)
    print(f"Total kept: {len(kept)}  (AT {len(at_deals)} | CZ {len(cz_deals)})")
    print(f"Saved {OUT_JSON}")
    print(f"Report HTML: {html_path}")
    print(f"Report text: {txt_path}")


if __name__ == "__main__":
    main()
