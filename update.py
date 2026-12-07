#!/usr/bin/env python3
"""
Collecte quotidienne des appels (concours, prix, expositions jurées) pour la
peinture et l'art textile. Lancé chaque jour par GitHub Actions.

Sources :
  - curated.json : liste de référence (grands prix, biennales, salons),
    vérifiée à la main ; le robot relit chaque jour leur page officielle
    et signale une date limite repérée ou une page modifiée.
  - European Textile Network, page "competitions" (veille textile)
  - On the Move (flux RSS), filtré sur peinture et textile

Sortie : data.json et data.js (lus par index.html).
Uniquement la bibliothèque standard Python.
"""

import hashlib
import html
import json
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DOCS = ROOT
CURATED = ROOT / "curated.json"
OUT_JSON = DOCS / "data.json"
OUT_JS = DOCS / "data.js"

TODAY = date.today()
NOW_ISO = datetime.now(timezone.utc).replace(microsecond=0).isoformat()

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36 artist-calls-bot")

# Changer ce numéro quand les règles de tri changent : les appels gardés des
# jours précédents sont alors oubliés et recalculés avec les nouvelles règles.
FILTER_VERSION = 4

# Appels sans date limite lisible : gardés au maximum ce nombre de jours
KEEP_UNDATED_DAYS = 60

# ---------------------------------------------------------------- utilitaires

def fetch(url, timeout=30):
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en,fr;q=0.8",
    })
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
        charset = r.headers.get_content_charset() or "utf-8"
    return raw.decode(charset, errors="replace")


def strip_tags(s):
    s = re.sub(r"(?is)<(script|style).*?</\1>", " ", s or "")
    s = re.sub(r"(?i)<br\s*/?>", "\n", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    s = re.sub(r"\n\s*", "\n", s)
    return s.strip()


def make_id(url):
    return hashlib.sha1(url.strip().lower().rstrip("/").encode()).hexdigest()[:12]


def short(text, n=320):
    text = re.sub(r"\s+", " ", text or "").strip()
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0] + "…"


MONTHS = {
    # anglais
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11,
    "december": 12, "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
    # français
    "janvier": 1, "février": 2, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5,
    "juin": 6, "juillet": 7, "août": 8, "aout": 8, "septembre": 9,
    "octobre": 10, "novembre": 11, "décembre": 12, "decembre": 12,
    # néerlandais
    "januari": 1, "februari": 2, "maart": 3, "mei": 5, "juni": 6, "juli": 7,
    "augustus": 8, "oktober": 10,
}
MONTH_RE = "|".join(sorted(MONTHS, key=len, reverse=True))

DATE_PATTERNS = [
    # 17 December 2026 / 17 décembre 2026 / 17th Dec 2026
    (re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th|er)?\s+({MONTH_RE})\.?,?\s+(20\d\d)\b", re.I),
     lambda m: (int(m[3]), MONTHS[m[2].lower()], int(m[1]))),
    # December 17, 2026 / Dec 17th 2026
    (re.compile(rf"\b({MONTH_RE})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(20\d\d)\b", re.I),
     lambda m: (int(m[3]), MONTHS[m[1].lower()], int(m[2]))),
    # 2026-12-17
    (re.compile(r"\b(20\d\d)-(\d{1,2})-(\d{1,2})\b"),
     lambda m: (int(m[1]), int(m[2]), int(m[3]))),
    # 17.12.2026 / 17/12/2026 (format européen)
    (re.compile(r"\b(\d{1,2})[./](\d{1,2})[./](20\d\d)\b"),
     lambda m: (int(m[3]), int(m[2]), int(m[1]))),
]

DEADLINE_WORDS = re.compile(
    r"deadline|date limite|closing date|closes|close submissions|submissions close|"
    r"entry deadline|apply by|submit by|due|until|jusqu'au|avant le|uiterlijk|"
    r"scadenza|einsendeschluss|fecha límite", re.I)


def parse_dates(text):
    found = []
    for rx, conv in DATE_PATTERNS:
        for m in rx.finditer(text):
            try:
                y, mo, d = conv(m)
                found.append((m.start(), date(y, mo, d)))
            except (ValueError, KeyError):
                pass
    found.sort()
    return found


def find_deadline(text):
    """Date la plus plausible : celle qui suit un mot de type 'deadline'."""
    if not text:
        return None
    for kw in DEADLINE_WORDS.finditer(text):
        window = text[kw.start(): kw.end() + 90]
        ds = parse_dates(window)
        if ds:
            return ds[0][1]
        # format "December 27, 2026: Close submissions" (date avant le mot)
        before = text[max(0, kw.start() - 40): kw.start()]
        ds = parse_dates(before)
        if ds:
            return ds[-1][1]
    return None


# ------------------------------------------------------------ classification

RX = lambda p: re.compile(p, re.I)

R_EXCLUDE = RX(r"\bjob\b|vacanc|position\b|\bmanager\b|coordinator|internship|"
               r"\bproducer\b|curatorial research|\bfellowship for curators\b|"
               r"performing arts|\bdance\b|choreograph|theatre|theater|\bmusic|"
               r"\bfilm\b|screenplay|poetry|\bwriting\b|writers?\b|literary|"
               r"photography competition|photo contest|architecture competition")
R_PAINT = RX(r"paint|peinture|peintre|schilder|pittur|malerei|\b2d\b|two-dimensional|"
             r"drawing|dessin|visual art|arts? visuels|arts plastiques|beeldende|"
             r"fine art|all media|any medi|all mediums|mixed media|abstract|abstrait")
R_TEXTILE = RX(r"textil|fiber|fibre|tapestr|tapisserie|weav|tissage|tissé|quilt|"
               r"embroider|broderie|thread|\byarn|\blinen\b|\blin\b|felt\b|stitch|"
               r"miniartextil|minitextile|mini textile")
R_RESIDENCY = RX(r"residen|résidence|residentie|artist[- ]in[- ]residence|\bair\b")
R_PRIZE = RX(r"prize|award|\bprix\b|premio|preis|prijs|competition|concours|contest|"
             r"wedstrijd|biennial|biennale|triennial|triennale|grand prix|laureat|lauréat")
R_EXHIB = RX(r"exhibition|exposition|open call|call for (artists|entries|submissions|participation)|"
             r"salon|juried|show\b|tentoonstelling")
R_AGE = RX(r"under\s*(\d\d)\b|aged?\s*(\d\d)\s*(or|and)\s*(under|younger)|"
           r"moins de\s*(\d\d)\s*ans|jusqu'à\s*(\d\d)\s*ans|max(imum)?\.?\s*(\d\d)\s*(years|ans)|"
           r"emerging artists? only|young artists?|jeunes? artistes?|students? only")
R_LOCAL_ONLY = RX(r"residents? of (the )?(us|usa|united states|california|texas|iowa|"
                  r"minnesota|ohio|canada|australia)\b|us-based|u\.s\.-based|"
                  r"only open to artists based in|bay area|"
                  r"living in (iowa|texas|california|minnesota)")
R_INTL = RX(r"international|worldwide|world-wide|all nationalities|toutes nationalités|"
            r"from around the world|any nationality|open to all|europe|belgi|brussels|"
            r"bruxelles|france|paris|provence")


def classify(title, text):
    blob = f"{title}\n{text}"
    if R_EXCLUDE.search(title) and not (R_PAINT.search(title) or R_TEXTILE.search(title)):
        return None
    disciplines = []
    if R_PAINT.search(blob):
        disciplines.append("painting")
    if R_TEXTILE.search(blob):
        disciplines.append("textile")
    if not disciplines:
        return None

    if R_PRIZE.search(title) or (R_PRIZE.search(blob) and not R_RESIDENCY.search(title)):
        kind = "prize"
    elif R_RESIDENCY.search(title) or (R_RESIDENCY.search(blob) and not R_EXHIB.search(blob)):
        kind = "residency"
    elif R_EXHIB.search(blob):
        kind = "exhibition"
    else:
        kind = "other"

    flags = []
    if R_AGE.search(blob):
        flags.append("age")
    if R_LOCAL_ONLY.search(blob):
        flags.append("local")

    score = {"prize": 6, "exhibition": 3, "other": 1, "residency": -2}[kind]
    score += 2 if "textile" in disciplines else 0
    score += 2 if "painting" in disciplines else 0
    score += 1 if R_INTL.search(blob) else 0
    score -= 3 if "age" in flags else 0
    score -= 4 if "local" in flags else 0
    return {"type": kind, "disciplines": disciplines, "flags": flags, "score": score}


# ------------------------------------------------ pays, âge, frais, catégorie

COUNTRY_NAMES = {
    "belgium": "BE", "belgique": "BE", "belgië": "BE", "france": "FR", "netherlands": "NL",
    "the netherlands": "NL", "pays-bas": "NL", "germany": "DE", "allemagne": "DE",
    "luxembourg": "LU", "switzerland": "CH", "suisse": "CH", "austria": "AT", "autriche": "AT",
    "italy": "IT", "italie": "IT", "spain": "ES", "espagne": "ES", "portugal": "PT",
    "united kingdom": "GB", "uk": "GB", "england": "GB", "scotland": "GB", "wales": "GB",
    "royaume-uni": "GB", "ireland": "IE", "irlande": "IE", "denmark": "DK", "sweden": "SE",
    "norway": "NO", "finland": "FI", "iceland": "IS", "poland": "PL", "pologne": "PL",
    "czech republic": "CZ", "czechia": "CZ", "slovakia": "SK", "hungary": "HU", "hongrie": "HU",
    "slovenia": "SI", "slovénie": "SI", "croatia": "HR", "romania": "RO", "bulgaria": "BG",
    "greece": "GR", "grèce": "GR", "cyprus": "CY", "malta": "MT", "estonia": "EE",
    "latvia": "LV", "lithuania": "LT", "ukraine": "UA", "serbia": "RS", "türkiye": "TR",
    "turkey": "TR", "united states": "US", "usa": "US", "u.s.": "US", "états-unis": "US",
    "canada": "CA", "mexico": "MX", "brazil": "BR", "argentina": "AR", "chile": "CL",
    "japan": "JP", "japon": "JP", "korea": "KR", "south korea": "KR", "china": "CN",
    "taiwan": "TW", "india": "IN", "australia": "AU", "new zealand": "NZ",
    "morocco": "MA", "maroc": "MA", "tunisia": "TN", "egypt": "EG", "south africa": "ZA",
    "israel": "IL", "united arab emirates": "AE", "singapore": "SG", "thailand": "TH",
    "online": "ONLINE", "en ligne": "ONLINE", "international": "INTL",
}
ISO2 = set(v for v in COUNTRY_NAMES.values() if len(v) == 2)
COUNTRY_RX = re.compile(r"\b(" + "|".join(sorted((re.escape(k) for k in COUNTRY_NAMES), key=len, reverse=True)) + r")\b", re.I)


def countries_from(*texts):
    """Pays repérés : code ISO en fin de lieu ("Trzic, SI"), nom entre
    parenthèses ("(Slovenia)") ou nom de pays dans le texte."""
    out = []
    for t in texts:
        if not t:
            continue
        for m in re.finditer(r",\s*([A-Z]{2})\b", t):
            c = "GB" if m[1] == "UK" else m[1]
            if c in ISO2 and c not in out:
                out.append(c)
        for m in re.finditer(r"\(([^()]{2,60})\)", t):
            for part in re.split(r",|/|&| and | et ", m[1]):
                c = COUNTRY_NAMES.get(part.strip().lower())
                if c and c not in out:
                    out.append(c)
        if out:
            return out
    for t in texts[:2]:   # lieu puis titre : un nom de pays écrit tel quel
        for m in COUNTRY_RX.finditer(t or ""):
            c = COUNTRY_NAMES[m[1].lower()]
            if c not in out and c not in ("ONLINE", "INTL"):
                out.append(c)
    return out


R_AGE_MAX = [
    re.compile(r"\b(?:under|younger than|below|up to(?: the age of)?|not older than|maximum age(?: of)?|max\.? age|aged? \d{2}\s*(?:-|–|to)\s*)\s*(\d{2})\b", re.I),
    re.compile(r"\b(\d{2})\s*(?:years? old )?(?:or|and) (?:under|younger)\b", re.I),
    re.compile(r"\b(?:moins de|jusqu'à|jusqu’à|au plus|âgés? de \d{2}\s*à)\s*(\d{2})\s*ans\b", re.I),
    re.compile(r"\bU(\d{2})\b"),
]
R_AGE_MIN = re.compile(r"\b(\d{2})\s*(?:years|ans)?\s*(?:\+|or older|and older|and over|or over|et plus)|\b(?:over|at least|minimum age(?: of)?|au moins)\s*(\d{2})\b", re.I)
R_BORN_AFTER = re.compile(r"\bborn (?:after|on or after|in or after)\s*(?:\d{1,2}\s+\w+\s+)?(19\d\d|20\d\d)|\bnés? (?:après|à partir de)\s*(?:le\s*)?(?:\d{1,2}\s+\w+\s+)?(19\d\d|20\d\d)", re.I)
R_NO_AGE = re.compile(r"no age (?:limit|restriction)|all ages|any age|sans (?:limite|condition) d'âge|sans limite d’âge|tous âges", re.I)

R_FEE_FREE = re.compile(r"no (?:application|entry|submission|participation) fee|free (?:of charge|to apply|to enter|entry|application)|"
                        r"application is free|entry is free|fee[- ]free|without (?:a )?fee|"
                        r"gratuit|sans frais|pas de frais|aucun frais", re.I)
CUR = r"(?:€|eur(?:os?)?|\$|usd|us\$|£|gbp|chf)"
R_FEE_AMT = re.compile(rf"(?:application|entry|submission|participation|registration|handling)\s+fees?\s*(?:is|of|:)?\s*(?:only\s*)?({CUR}\s?\d+(?:[.,]\d{{1,2}})?|\d+(?:[.,]\d{{1,2}})?\s?{CUR})|"
                       rf"frais (?:d'inscription|de dossier|de participation|d’inscription)\s*(?:de|:)?\s*(\d+(?:[.,]\d{{1,2}})?\s?{CUR}|{CUR}\s?\d+)", re.I)


def age_from(text):
    """(âge minimum, âge maximum, aucune limite annoncée)."""
    amax = None
    for rx in R_AGE_MAX:
        m = rx.search(text)
        if m:
            v = int(m[1])
            if 16 <= v <= 45:
                amax = v
                break
    if amax is None:
        m = R_BORN_AFTER.search(text)
        if m:
            amax = TODAY.year - int(m[1] or m[2])
    amin = None
    m = R_AGE_MIN.search(text)
    if m:
        v = int(m[1] or m[2])
        if 16 <= v <= 30:
            amin = v
    return amin, amax, bool(R_NO_AGE.search(text))


def fee_from(text):
    """(gratuit ? True/False/None, montant lu)."""
    m = R_FEE_AMT.search(text)
    if m:
        amt = re.sub(r"\s+", " ", (m[1] or m[2]).strip())
        if re.fullmatch(r"\D*0+(?:[.,]0+)?\D*", amt):
            return True, ""
        return False, amt
    if R_FEE_FREE.search(text):
        return True, ""
    return None, ""


CATS = [
    ("biennial", RX(r"biennial|biennale|biennal|triennial|triennale|quadriennal|quadrennial")),
    ("fair", RX(r"art fair|\bfair\b|foire|art market|salon\b|kunstbeurs|messe\b")),
    ("museum", RX(r"museum|musée|museo|curatorial open call|kunsthalle")),
    ("public", RX(r"public art|art public|commission|1 ?% artistique|percent for art|espace public|public space|mural")),
    ("festival", RX(r"festival")),
    ("gallery", RX(r"solo (?:show|exhibition)|group (?:show|exhibition)|exposition (?:personnelle|collective)|gallery|galerie|galleria")),
    ("competition", RX(r"prize|award|\bprix\b|premio|preis|prijs|competition|concours|contest|wedstrijd")),
    ("textile", RX(r"textil|fiber|fibre|tapestr|tapisserie|weav|tissage|quilt|embroider|broderie|minitextile|miniartextil")),
]


def categories_from(title, text, kind):
    blob = f"{title}\n{text}"
    cats = [c for c, rx in CATS if rx.search(title)]
    for c, rx in CATS:
        if c not in cats and c in ("textile", "competition") and rx.search(blob):
            cats.append(c)
    if kind == "residency":
        cats.append("residency")
    return cats or ["other"]


def meta(title, text, kind, where=""):
    amin, amax, noage = age_from(f"{title}\n{text}")
    free, fee = fee_from(text)
    out = {"countries": countries_from(where, title, text[:400]),
           "categories": categories_from(title, text, kind)}
    if amin:
        out["ageMin"] = amin
    if amax:
        out["ageMax"] = amax
    if noage and not amax:
        out["ageNone"] = True
    if free is not None:
        out["feeFree"] = free
    if fee:
        out["fee"] = fee
    return out


def build_item(source, title, url, text, deadline=None, where=""):
    title = re.sub(r"^\[(news|nieuws)\]\s*", "", strip_tags(title), flags=re.I).strip()
    text = strip_tags(text)
    cls = classify(title, text)
    if not cls:
        return None
    dl = deadline or find_deadline(text) or find_deadline(title)
    extra = meta(title, text, cls["type"], where)
    if extra.get("ageMax"):
        cls["flags"] = sorted(set(cls["flags"]) | {"age"})
    return {
        "id": make_id(url),
        "title": title,
        "url": url,
        "source": source,
        "deadline": dl.isoformat() if dl else None,
        "summary": short(text),
        "level": "auto",
        **cls,
        **extra,
    }


# ----------------------------------------------------------------- sources

def rss_items(xml_text):
    ns = {"content": "http://purl.org/rss/1.0/modules/content/"}
    root = ET.fromstring(xml_text.encode("utf-8", errors="replace"))
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        desc = it.findtext("description") or ""
        full = it.findtext("content:encoded", namespaces=ns) or ""
        yield title, link, f"{desc}\n{full}"


R_STRICT = RX(r"paint|peinture|schilder|pittur|textil|fiber|fibre|tapestr|tapisserie|"
              r"weav|tissage|quilt|embroider|broderie")


def title_from_url(url):
    slug = url.rstrip("/").rsplit("/", 1)[-1]
    return slug.replace("-", " ").strip().capitalize()


def src_on_the_move():
    """On the Move couvre toutes les disciplines : on ne garde que les concours
    et prix en arts visuels, ou les appels qui citent explicitement la
    peinture ou le textile."""
    out = []
    for title, link, body in rss_items(fetch("https://on-the-move.org/feed")):
        if not strip_tags(title).replace("[News]", "").strip():
            title = title_from_url(link)
        it = build_item("On the Move", title, link, body)
        if not it:
            continue
        explicit = R_STRICT.search(f"{it['title']} {strip_tags(body)}")
        if it["type"] == "residency":   # résidences : hors périmètre ici
            continue
        if it["type"] == "prize" or explicit:
            out.append(it)
    return out


def src_etn():
    page = fetch("https://etn-net.org/competitions.html")
    out, seen = [], set()
    for m in re.finditer(r'(?is)<a[^>]+href="([^"]*berichte/[^"]+\.html)"[^>]*>(.*?)</a>', page):
        href, inner = m.group(1), m.group(2)
        url = href if href.startswith("http") else "https://etn-net.org/" + href.lstrip("/")
        if url in seen:
            continue
        lines = [l.strip() for l in strip_tags(inner).split("\n") if l.strip()]
        if not lines:
            continue
        seen.add(url)
        title = lines[0]
        where = lines[1] if len(lines) > 1 and not lines[1].lower().startswith("deadline") else ""
        text = " · ".join(lines)
        dl = find_deadline(text)
        if not dl:  # la date figure aussi dans l'adresse : ...deadline-05-09-2026.html
            mm = re.search(r"deadline-(\d{2})-(\d{2})-(20\d\d)", url)
            if mm:
                try:
                    dl = date(int(mm[3]), int(mm[2]), int(mm[1]))
                except ValueError:
                    pass
        if not dl:  # sans date limite : compte rendu, pas un appel
            continue
        # Toute la page ETN concerne le textile, et c'est la rubrique "concours"
        it = build_item("European Textile Network", title,
                        url, f"{text} textile {where}", deadline=dl, where=where)
        if it:
            if it["type"] in ("exhibition", "other"):
                it["type"] = "prize"
                it["score"] += 3
            out.append(it)
    return out


SOURCES = [
    ("European Textile Network", "https://etn-net.org/competitions.html", src_etn),
    ("On the Move", "https://on-the-move.org/news", src_on_the_move),
]


# ------------------------------------------------------------------- fusion

def load_previous():
    if OUT_JSON.exists():
        try:
            prev = json.loads(OUT_JSON.read_text("utf-8"))
            items = {i["id"]: i for i in prev["items"]}
            if prev.get("filterVersion") != FILTER_VERSION:
                items = {k: v for k, v in items.items() if v.get("curated")}
            return items
        except Exception:
            pass
    return {}


def load_curated():
    if not CURATED.exists():
        return []
    items = json.loads(CURATED.read_text("utf-8"))
    for it in items:
        # url + titre : deux appels peuvent partager la même page (ex. Fiber Art Now)
        it.setdefault("id", make_id(it["url"] + "#" + it["title"]))
        it["curated"] = True
        it.setdefault("flags", [])
        it.setdefault("level", "solid")
        if not it.get("categories"):
            it["categories"] = categories_from(it["title"], it.get("note_en", ""), it.get("type", ""))
        it.setdefault("countries", [])
        it["score"] = {"reference": 30, "solid": 20, "visibility": 10}.get(it["level"], 15)
    return items


def all_future_deadlines(text):
    """Toutes les dates à venir qui suivent un mot de type 'deadline'."""
    out = []
    for kw in DEADLINE_WORDS.finditer(text):
        for _, d in parse_dates(text[kw.start(): kw.end() + 90]):
            if d >= TODAY:
                out.append(d)
    return sorted(set(out))


def watch(it, old):
    """Relit la page officielle d'un appel de référence."""
    it["pageHash"] = old.get("pageHash")
    it["pageChanged"] = old.get("pageChanged")
    it["autoDeadline"] = None
    try:
        text = strip_tags(fetch(it["url"]))
    except Exception as e:
        it["watchError"] = str(e)[:120]
        return False
    norm = re.sub(r"\s+", " ", text)
    h = hashlib.sha1(norm.encode()).hexdigest()
    if it["pageHash"] and h != it["pageHash"]:
        it["pageChanged"] = TODAY.isoformat()
    it["pageHash"] = h
    if not it.get("deadline"):
        ds = all_future_deadlines(norm)
        if ds:
            it["autoDeadline"] = ds[0].isoformat()
    return True


STOP = set("""open call calls for the and of to in a an artists artist 2025 2026 2027 2028
international new edition annual de la le les des du et pour appel candidatures news""".split())


def tokens(title):
    words = re.findall(r"[a-zà-ÿ0-9]{3,}", title.lower())
    return {w for w in words if w not in STOP}


def dedupe(items):
    """Un même appel relayé par plusieurs sources : on garde la version
    vérifiée à la main, sinon celle qui a le meilleur score."""
    rank = lambda i: (1 if i.get("curated") else 0, i.get("score", 0))
    kept = []
    for it in sorted(items, key=rank, reverse=True):
        tk = tokens(it["title"])
        dup = False
        for k in kept:
            ok = tokens(k["title"])
            if not tk or not ok:
                continue
            jac = len(tk & ok) / len(tk | ok)
            same_date = (it.get("deadline") == k.get("deadline")
                         or not it.get("deadline") or not k.get("deadline"))
            subset = (tk <= ok or ok <= tk) and it.get("deadline") \
                and it.get("deadline") == k.get("deadline")
            if subset or ((jac >= 0.6 or (jac >= 0.4 and it.get("deadline"))) and same_date):
                dup = True
                break
        if not dup:
            kept.append(it)
    return kept


def still_relevant(it):
    if it.get("curated") and it.get("watch") and it.get("deadline") \
            and date.fromisoformat(it["deadline"]) < TODAY:
        it["lastDeadline"] = it["deadline"]   # édition close : on garde l'appel à surveiller
        it["deadline"] = None
        it["opens"] = None
        it["closed"] = True
    if it.get("curated") and not it.get("deadline"):
        return True
    if it.get("deadline"):
        return date.fromisoformat(it["deadline"]) >= TODAY
    first = it.get("firstSeen") or TODAY.isoformat()
    return date.fromisoformat(first[:10]) >= TODAY - timedelta(days=KEEP_UNDATED_DAYS)


def main():
    previous = load_previous()
    merged, status = {}, []

    for name, home, fn in SOURCES:
        try:
            items = fn()
            status.append({"name": name, "url": home, "ok": True, "count": len(items)})
            print(f"{name}: {len(items)} appel(s) retenu(s)")
        except Exception as e:
            items = []
            status.append({"name": name, "url": home, "ok": False, "count": 0,
                           "error": str(e)[:200]})
            print(f"{name}: ERREUR {e}", file=sys.stderr)
        for it in items:
            merged[it["id"]] = it

    # On garde les appels vus les jours précédents (les flux ne montrent que
    # les dernières entrées), tant que leur date limite n'est pas passée.
    for pid, old in previous.items():
        if pid not in merged and not old.get("curated"):
            merged[pid] = old

    ok_w = n_w = 0
    for it in load_curated():
        if it.get("watch"):
            n_w += 1
            ok_w += watch(it, previous.get(it["id"], {}))
        merged[it["id"]] = it
    status.insert(0, {"name": f"Liste de référence : {ok_w}/{n_w} pages officielles relues",
                      "url": "", "ok": ok_w >= 0.8 * n_w, "count": n_w, "watched": ok_w})

    items = []
    for iid, it in merged.items():
        old = previous.get(iid, {})
        it["firstSeen"] = old.get("firstSeen") or it.get("firstSeen") or TODAY.isoformat()
        if still_relevant(it):
            items.append(it)

    items = dedupe(items)
    items.sort(key=lambda i: (i.get("deadline") or "9999", -i.get("score", 0)))

    payload = {"updated": NOW_ISO, "filterVersion": FILTER_VERSION,
               "sources": status, "items": items}
    DOCS.mkdir(exist_ok=True)
    OUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=1), "utf-8")
    OUT_JS.write_text("window.CALLS_DATA = " + json.dumps(payload, ensure_ascii=False) + ";\n", "utf-8")
    print(f"Total publié : {len(items)} appel(s)")


if __name__ == "__main__":
    main()
