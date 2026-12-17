"""Phase 19 step 4: freely licensed pictures for players and grounds, plus ground
locations for maps -- from Wikidata + Wikimedia Commons, with attribution.

Players are joined by ID, never by name (CLAUDE.md rule 13): Cricsheet's register
(people.csv) gives each Cricsheet player id its ESPNcricinfo id; Wikidata records that
same ESPNcricinfo id (property P2697) on the player's item, with a Commons image (P18).

Grounds have no shared id, so a ground is accepted only when a Wikidata search result's
label or alias matches our venue name EXACTLY (case/punctuation-normalised), the item is
a sports venue with coordinates, and exactly one candidate passes -- otherwise the ground
simply gets no picture/map (never a guess).

Every image carries its Commons author and licence (extmetadata), shown wherever the
picture is shown. Images are hot-linked from upload.wikimedia.org (thumbnails), not
copied into the repository.

Writes frontend/public/media/players.json and frontend/public/media/venues.json.
Usage: python scripts/fetch_media.py [--people data/raw/people.csv]
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from ipl_intelligence.matchcentre.build import current_db  # noqa: E402

UA = {"User-Agent": "PitchPrompt/0.1 (local cricket analytics project; media attribution script)"}
OUT = ROOT / "frontend" / "public" / "media"
VENUE_CLASSES = {
    "Q483110",   # stadium
    "Q682943",   # cricket ground
    "Q1076486",  # sports venue
    "Q1154710",  # association football venue / multi-purpose stadium (often used for cricket grounds)
    "Q17350442", # venue
    "Q2775236",  # sports ground
}
"""A name match alone is unsafe (a station or suburb can share a ground's name), so the
item must also be an instance of one of these venue classes."""


CACHE_PATH = ROOT / "data" / "raw" / "media_cache.json"
_cache: dict = json.loads(CACHE_PATH.read_text(encoding="utf-8")) if CACHE_PATH.exists() else {}


def _save_cache() -> None:
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    CACHE_PATH.write_text(json.dumps(_cache), encoding="utf-8")


MAX_KM = 75.0
COORD_RE = r"-?\d+\.?\d*"
"""Two numbers out of a WKT "Point(lon lat)" literal."""


def _km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    from math import asin, cos, radians, sin, sqrt

    dlat, dlon = radians(lat2 - lat1), radians(lon2 - lon1)
    h = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2) ** 2
    return 2 * 6371.0 * asin(sqrt(h))


def get(url: str, params: dict | None = None, retries: int = 6, cache: bool = True) -> dict:
    """GET JSON politely: answers are cached (re-runs resume), and a 429 / 503 waits for
    the server's Retry-After (or a growing back-off) before retrying."""
    full = url + ("?" + urllib.parse.urlencode(params) if params else "")
    if cache and full in _cache:
        return _cache[full]
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(urllib.request.Request(full, headers=UA), timeout=120) as r:
                data = json.load(r)
            if cache:
                _cache[full] = data
                if len(_cache) % 25 == 0:
                    _save_cache()
            return data
        except urllib.error.HTTPError as exc:
            if exc.code not in (429, 503) or attempt == retries - 1:
                raise
            wait = int(exc.headers.get("Retry-After") or 0) or 10 * (attempt + 1)
            print(f"  rate-limited, waiting {wait}s", flush=True)
            time.sleep(wait)
        except OSError:
            if attempt == retries - 1:
                raise
            time.sleep(3 + 3 * attempt)
    return {}


def norm(s: str) -> str:
    s = s.lower().replace("&", " and ")
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"\b([a-z]) (?=[a-z]\b)", r"\1", s)  # spaced initials: "m a chidambaram" -> "ma chidambaram"
    return re.sub(r"^the ", "", s)


def strip_tags(s: str | None) -> str | None:
    if not s:
        return s
    return html.unescape(re.sub(r"<[^>]+>", "", s)).strip() or None


def commons_info(files: list[str], width: int) -> dict[str, dict]:
    """File name -> {url, page, author, license, license_url}, 50 files per request."""
    out: dict[str, dict] = {}
    for i in range(0, len(files), 50):
        batch = files[i:i + 50]
        data = get("https://commons.wikimedia.org/w/api.php", {
            "action": "query", "format": "json", "prop": "imageinfo", "iiprop": "url|extmetadata", "iiurlwidth": width,
            "titles": "|".join("File:" + f for f in batch),
        })
        for page in data.get("query", {}).get("pages", {}).values():
            info = (page.get("imageinfo") or [None])[0]
            if not info:
                continue
            meta = info.get("extmetadata", {})
            title = page["title"].removeprefix("File:")
            out[title] = {
                "url": info.get("thumburl") or info.get("url"),
                "page": info.get("descriptionurl"),
                "author": strip_tags(meta.get("Artist", {}).get("value")) or "Unknown author",
                "license": meta.get("LicenseShortName", {}).get("value") or "see file page",
                "license_url": meta.get("LicenseUrl", {}).get("value"),
            }
        time.sleep(0.5)
    return out


def file_name(commons_url: str) -> str:
    return urllib.parse.unquote(commons_url.rsplit("/", 1)[-1]).replace("_", " ")


# --------------------------------------------------------------------------- players

def players(people_csv: Path) -> dict:
    ids_in_data: set[str] = set()
    for db in (ROOT / "data/processed/ipl.duckdb", current_db()):
        con = duckdb.connect(str(db), read_only=True)
        ids_in_data |= {r[0] for r in con.execute("SELECT player_id FROM players").fetchall()}
        con.close()
    cricinfo_to_id: dict[str, str] = {}
    with people_csv.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["identifier"] in ids_in_data:
                for key in ("key_cricinfo", "key_cricinfo_2", "key_cricinfo_3"):
                    if row.get(key):
                        cricinfo_to_id[row[key].strip()] = row["identifier"]
    q = "SELECT ?p ?cricinfo ?img WHERE { ?p wdt:P2697 ?cricinfo ; wdt:P18 ?img . }"
    rows = get("https://query.wikidata.org/sparql", {"query": q, "format": "json"})["results"]["bindings"]
    chosen: dict[str, tuple[str, str]] = {}
    for b in rows:
        pid = cricinfo_to_id.get(b["cricinfo"]["value"])
        if pid and pid not in chosen:
            chosen[pid] = (b["p"]["value"].rsplit("/", 1)[-1], file_name(b["img"]["value"]))
    info = commons_info(sorted({f for _, f in chosen.values()}), width=320)
    out = {}
    for pid, (qid, f) in chosen.items():
        if f in info and info[f]["url"]:
            out[pid] = {"wikidata": qid, "file": f, **info[f]}
    print(f"players: {len(ids_in_data)} in data, {len(cricinfo_to_id)} with an ESPNcricinfo id, {len(out)} with a Commons photo")
    return out


# --------------------------------------------------------------------------- venues

def venues() -> dict:
    """Batched SPARQL: every one of our venue names is looked up as an exact Wikidata
    label or alias (English), keeping only items that are a sports venue (or a direct
    subclass of one) with coordinates; a venue with more than one surviving candidate is
    skipped as ambiguous."""
    ours: dict[str, dict] = {}
    for db in (ROOT / "data/processed/ipl.duckdb", current_db()):
        con = duckdb.connect(str(db), read_only=True)
        for vid, name, raws, city in con.execute("SELECT venue_id, display_name, raw_names, city FROM venues").fetchall():
            o = ours.setdefault(vid, {"name": name, "names": set(), "city": city})
            o["names"].add(name)
            o["names"].update(r.split(",")[0].strip() for r in raws)
            o["city"] = o.get("city") or city
        con.close()
    by_name: dict[str, set[str]] = {}
    for vid, o in ours.items():
        for n in o["names"]:
            by_name.setdefault(n, set()).add(vid)

    classes = " ".join(f"wd:{c}" for c in sorted(VENUE_CLASSES))
    names = sorted(by_name)
    hits: dict[str, dict[str, dict]] = {}  # venue_id -> qid -> item
    for i in range(0, len(names), 120):
        chunk = names[i:i + 120]
        values = " ".join(json.dumps(n) + "@en" for n in chunk)
        q = f"""SELECT ?name ?v ?vLabel ?coord ?img WHERE {{
          VALUES ?name {{ {values} }}
          {{ ?v rdfs:label ?name }} UNION {{ ?v skos:altLabel ?name }}
          ?v wdt:P625 ?coord .
          ?v wdt:P31/wdt:P279? ?cls . VALUES ?cls {{ {classes} }}
          OPTIONAL {{ ?v wdt:P18 ?img }}
          SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }}
        }}"""
        rows = get("https://query.wikidata.org/sparql", {"query": q, "format": "json"})["results"]["bindings"]
        for b in rows:
            name = b["name"]["value"]
            qid = b["v"]["value"].rsplit("/", 1)[-1]
            lon, lat = (float(x) for x in re.findall(r"-?\d+\.?\d*", b["coord"]["value"])[:2])
            for vid in by_name.get(name, ()):
                item = hits.setdefault(vid, {}).setdefault(qid, {"wikidata": qid, "label": b["vLabel"]["value"],
                                                                  "lat": round(lat, 6), "lon": round(lon, 6), "file": None})
                if "img" in b and not item["file"]:
                    item["file"] = file_name(b["img"]["value"])
        time.sleep(1.0)
        print(f"  looked up {min(i + 120, len(names))}/{len(names)} names", flush=True)

    # Fallback for names that differ only in punctuation ("M Chinnaswamy Stadium" vs
    # Wikidata's "M. Chinnaswamy Stadium"): Wikidata's cricket venues with their aliases,
    # compared after normalising case and punctuation only.
    q = """SELECT ?v ?vLabel ?alt ?coord ?img WHERE {
      { ?v wdt:P31/wdt:P279* wd:Q682943 } UNION { ?v wdt:P31/wdt:P279* wd:Q483110 ; wdt:P641 wd:Q5375 }
      ?v wdt:P625 ?coord .
      OPTIONAL { ?v wdt:P18 ?img }
      OPTIONAL { ?v skos:altLabel ?alt . FILTER(LANG(?alt) = "en") }
      SERVICE wikibase:label { bd:serviceParam wikibase:language "en". }
    }"""
    by_norm: dict[str, dict[str, dict]] = {}
    for b in get("https://query.wikidata.org/sparql", {"query": q, "format": "json"})["results"]["bindings"]:
        qid = b["v"]["value"].rsplit("/", 1)[-1]
        lon, lat = (float(x) for x in re.findall(r"-?\d+\.?\d*", b["coord"]["value"])[:2])
        item = {"wikidata": qid, "label": b["vLabel"]["value"], "lat": round(lat, 6), "lon": round(lon, 6),
                "file": file_name(b["img"]["value"]) if "img" in b else None}
        for label in (b["vLabel"]["value"], b.get("alt", {}).get("value")):
            if label:
                by_norm.setdefault(norm(label), {})[qid] = item
    for vid, o in ours.items():
        if vid in hits:
            continue
        found = {}
        for name in o["names"]:
            found.update(by_norm.get(norm(name), {}))
        if found:
            hits[vid] = found

    # Hand-checked overrides (data/external/venue_wikidata_overrides.csv) for grounds
    # whose Wikidata name differs from Cricsheet's (renamed / sponsor names). They still
    # go through the location check below.
    overrides = {}
    with (ROOT / "data/external/venue_wikidata_overrides.csv").open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            overrides[row["venue_id"]] = row["wikidata"]
    if overrides:
        values = " ".join(f"wd:{q}" for q in sorted(set(overrides.values())))
        q = f"""SELECT ?v ?vLabel ?coord ?img WHERE {{ VALUES ?v {{ {values} }} ?v wdt:P625 ?coord .
          OPTIONAL {{ ?v wdt:P18 ?img }} SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }} }}"""
        items = {}
        for b in get("https://query.wikidata.org/sparql", {"query": q, "format": "json"})["results"]["bindings"]:
            qid = b["v"]["value"].rsplit("/", 1)[-1]
            lon, lat = (float(x) for x in re.findall(COORD_RE, b["coord"]["value"])[:2])
            items.setdefault(qid, {"wikidata": qid, "label": b["vLabel"]["value"], "lat": round(lat, 6), "lon": round(lon, 6),
                                   "file": file_name(b["img"]["value"]) if "img" in b else None})
        for vid, qid in overrides.items():
            if vid in ours and qid in items:
                hits[vid] = {qid: items[qid]}

    # a copy per venue: two of our venue ids can be the same ground (a renamed stadium)
    accepted = {vid: dict(next(iter(c.values()))) for vid, c in hits.items() if len(c) == 1}
    ambiguous = sorted(vid for vid, c in hits.items() if len(c) > 1)

    # Location check: a name can belong to a different ground on another continent
    # (St George's Park, Port Elizabeth vs the FA's St George's Park in England). Keep
    # a match only if it lies within MAX_KM of some Wikidata place carrying the city
    # name our data records for that venue; venues with no recorded city are dropped.
    cities = {vid: o["city"] for vid, o in ours.items() if o.get("city")}
    city_names = sorted({cities[v] for v in accepted if v in cities})
    city_points: dict[str, list[tuple[float, float]]] = {}
    for i in range(0, len(city_names), 150):
        values = " ".join(json.dumps(n) + "@en" for n in city_names[i:i + 150])
        q = f"""SELECT ?name ?coord WHERE {{ VALUES ?name {{ {values} }}
          {{ ?c rdfs:label ?name }} UNION {{ ?c skos:altLabel ?name }} ?c wdt:P625 ?coord . }}"""
        for b in get("https://query.wikidata.org/sparql", {"query": q, "format": "json"})["results"]["bindings"]:
            lon, lat = (float(x) for x in re.findall(r"-?\d+\.?\d*", b["coord"]["value"])[:2])
            city_points.setdefault(b["name"]["value"], []).append((lat, lon))
        time.sleep(1.0)
    located, rejected_far = {}, []
    for vid, a in accepted.items():
        pts = city_points.get(cities.get(vid, ""), [])
        if pts and min(_km(a["lat"], a["lon"], la, lo) for la, lo in pts) <= MAX_KM:
            located[vid] = a
        else:
            rejected_far.append(vid)
    print(f"  location check: kept {len(located)}, rejected {len(rejected_far)}: {rejected_far[:15]}")
    accepted = located
    info = commons_info(sorted({a["file"] for a in accepted.values() if a["file"]}), width=1600)
    for a in accepted.values():
        f = a.pop("file")
        a["photo"] = info.get(f) if f else None
    print(f"venues: {len(ours)} in data, {len(accepted)} matched exactly ({sum(1 for a in accepted.values() if a['photo'])} with a photo), "
          f"{len(ambiguous)} skipped as ambiguous: {ambiguous[:12]}")
    return accepted


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--people", default=str(ROOT / "data/raw/people.csv"))
    ap.add_argument("--only", choices=["players", "venues"])
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    meta = {"source": "Wikidata + Wikimedia Commons", "generated": time.strftime("%Y-%m-%d")}
    if args.only in (None, "players"):
        (OUT / "players.json").write_text(json.dumps({"_meta": meta, **players(Path(args.people))}, ensure_ascii=False), encoding="utf-8")
    try:
        if args.only in (None, "venues"):
            (OUT / "venues.json").write_text(json.dumps({"_meta": meta, **venues()}, ensure_ascii=False), encoding="utf-8")
    finally:
        _save_cache()
    return 0


if __name__ == "__main__":
    sys.exit(main())
