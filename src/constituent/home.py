"""Resolve a user-requested address lookup and match public offices by jurisdiction."""

import csv
from datetime import date
from functools import lru_cache
import gzip
from importlib.resources import files
import io
import json
import re
from urllib.parse import urlencode

from .sources import fetch

CENSUS = "https://geocoding.geo.census.gov/geocoder/geographies/onelineaddress"
STATE_SOURCE = "https://open.pluralpolicy.com/data/legislator-csv/"
DIRECTORY = "https://www.usa.gov/local-governments"


@lru_cache(maxsize=1)
def local_directory():
    return json.loads(gzip.decompress(files("constituent").joinpath("local-offices.json.gz").read_bytes()))


@lru_cache(maxsize=1)
def council_maps():
    return json.loads(gzip.decompress(files("constituent").joinpath("council-maps.json.gz").read_bytes()))


def inside_ring(x, y, ring):
    # Ray crossing in WGS84. Holes are tested separately by the caller.
    inside = False
    last_x, last_y = ring[-1][:2]
    for point in ring:
        px, py = point[:2]
        if (py > y) != (last_y > y) and x < px + (last_x - px) * (y - py) / (last_y - py):
            inside = not inside
        last_x, last_y = px, py
    return inside


def local_district(gid, coordinates):
    layer = council_maps().get(gid)
    if not layer or not coordinates:
        return None
    x, y = coordinates["x"], coordinates["y"]
    hits = [d for d in layer["districts"] if any(
        inside_ring(x, y, rings[0]) and not any(inside_ring(x, y, hole) for hole in rings[1:])
        for rings in d["polys"])]
    return hits[0] if len(hits) == 1 else None


def district_key(value):
    return re.sub(r"\b0+(?=\d)", "", value.strip().casefold())


def lookup(profile):
    address = ", ".join(line.strip() for line in profile["address"].splitlines() if line.strip())
    params = urlencode({"address": address, "benchmark": 4, "vintage": 4, "format": "json"})
    try:
        raw, _ = fetch(CENSUS + "?" + params, timeout=25)
        matches = json.loads(raw)["result"]["addressMatches"]
    except (OSError, ValueError, KeyError):
        # A network exception can contain the URL, including the private address.
        raise ValueError("Census lookup is unavailable. Try again later.") from None
    if len(matches) != 1:
        raise ValueError("Census could not identify one address. Include the street, city, state and ZIP in My profile.")
    match = matches[0]
    state = match["addressComponents"]["state"].upper()
    if state != profile["state"]:
        raise ValueError("The matched state differs from My profile. Check the address and state.")
    sections = []
    geographies = match["geographies"]
    warning = ""
    try:
        raw, _ = fetch(f"https://data.openstates.org/people/current/{state.lower()}.csv", timeout=15)
        officials = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    except (OSError, ValueError):
        officials = []
        warning = "The state roster was unavailable. Try the lookup again to update it."
    for layer, districts in geographies.items():
        if "State Legislative District" not in layer:
            continue
        chamber = "lower" if "Lower" in layer else "upper"
        for dist in districts:
            names = {district_key(dist.get(k) or "") for k in ("BASENAME","NAME","SLDU","SLDL")}
            people = []
            for row in officials:
                roster_chamber = row["current_chamber"]
                district = district_key(row["current_district"])
                single_chamber = state in {"DC", "NE"} and roster_chamber == "legislature"
                citywide = state == "DC" and district in {"at-large", "chairman"}
                if (roster_chamber == chamber or single_chamber) and (district in names - {""} or citywide):
                    people.append({"name":row["name"], "role":f"{row['current_chamber'].title()} · {row['current_district']}", "district":False,
                        "contact": list(dict.fromkeys(v for k in ("district_voice","capitol_voice","email","district_address","capitol_address") if (v := row.get(k)))),
                        "url":(row.get("links") or "").split(";")[0]})
            sections.append({"title":dist["NAME"], "note": layer, "url":STATE_SOURCE, "people":people})
    directory = local_directory()
    places = geographies.get("Incorporated Places", [])
    areas = geographies.get("Counties", []) + places
    for sub in geographies.get("County Subdivisions", []):
        if sub.get("LSADC") in {"43", "44"} or sub.get("NAME","").endswith((" town"," township"," borough")):
            areas.append(sub)
    for geo in areas:
        gid = geo["GEOID"]
        area = directory["areas"].get(gid, {})
        url = area.get("url")
        if not url:
            typ = "County" if len(gid) == 5 else "City"
            base = geo.get("BASENAME", "")
            for org in [geo["NAME"], "County of "+base] if typ == "County" else [geo["NAME"], "City of "+base,"Town of "+base,"Village of "+base,"Borough of "+base]:
                domain = directory["domains"].get(typ,{}).get(state+"|"+org.casefold())
                if domain:
                    url = "https://" + domain
                    break
        today = date.today().isoformat()
        people = [p for p in area.get("people", []) if (not p["end"] or p["end"][:10] >= today[:len(p["end"][:10])])
                  and (not p["start"] or p["start"][:10] <= today)]
        note = "Local directory · " + directory["as_of"]
        council = local_district(gid, match.get("coordinates"))
        if council:
            number = council["number"]
            note += f" · Council district {number}"
            matched = [dict(p, district=False) for p in people
                       if p.get("division") == "council_district:" + number]
            if not matched and council.get("office"):
                matched.append(council["office"])
            people = [p for p in people if not p["district"]] + matched
        sections.append({"title":geo["NAME"], "note":note,
                         "url":url or DIRECTORY, "people":people})
    return {"matched": match["matchedAddress"], "date": date.today().isoformat(),
            "sections":sections, "warning":warning}
