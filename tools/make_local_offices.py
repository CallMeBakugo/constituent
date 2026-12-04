"""Build the Home directory from a CivicPatch checkout, CISA CSV and UT CTAS CSV."""

import csv
import gzip
import json
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

import yaml  # Maintainer build dependency only.


def read_yaml(path):
    with path.open() as stream:
        return yaml.load(stream, Loader=yaml.CSafeLoader) or []


def make(civic, domains_csv, mayors_csv):
    areas, ids = {}, {}
    for path in sorted(civic.glob("data_source/*/*/jurisdictions.yml")):
        doc = read_yaml(path)
        for area in doc.get("jurisdictions", []) if isinstance(doc, dict) else []:
            if not area.get("geoid") or area.get("status") == "inactive":
                continue
            gid = str(area["geoid"])
            ids[area["id"]] = gid
            areas[gid] = {"name": area["name"], "url": area.get("url"), "people": []}
    for path in sorted(civic.glob("data/*/local/*.yml")):
        for person in read_yaml(path):
            for role in person.get("roles") or [person.get("office") or {}]:
                jur = role.get("jurisdiction_ocdid") or person.get("jurisdiction_ocdid")
                if not jur or jur not in ids:
                    continue
                divisions = (role.get("division_ocdid") or "").split("/")[1:]
                wide = divisions == jur.split("/")[1:-1]
                areas[ids[jur]]["people"].append({
                    "name": person["name"], "role": role.get("name") or "Office",
                    "division": divisions[-1] if divisions else "", "district": not wide, "start": str(role.get("start_date") or ""),
                    "end": str(role.get("end_date") or ""),
                    "contact": list(filter(None, (person.get("phones") or []) + (person.get("emails") or []))),
                    "url": next(iter(person.get("urls") or person.get("source_urls") or []), ""),
                    "as_of": str(person.get("updated_at") or "")[:10],
                })
    # Prefer the state's maintained county executive directory where available.
    tn = {a["name"]: a for gid,a in areas.items() if len(gid) == 5 and gid.startswith("47")}
    with mayors_csv.open() as stream:
        for row in csv.DictReader(stream):
            area = tn.get(row["County"] + " County")
            if not area or not row["Name"]:
                continue
            area["people"] = [p for p in area["people"] if p["role"].lower() not in ("mayor","county mayor","county executive")]
            area["people"].append({"name": row["Name"], "role": row["Title"], "district": False,
                "start": "", "end": "", "as_of": date.today().isoformat(),
                "contact": [s for s in (row["Main Phone"],row["Email Address"],row["Address"],row["City"]+" "+row["Zip Code"]) if s],
                "url": "https://www.ctas.tennessee.edu/county-executives-and-mayors"})
    domains = defaultdict(dict)
    with domains_csv.open() as stream:
        for r in csv.DictReader(stream):
            if r["Domain type"] not in ("City","County") or r["Suborganization name"].strip():
                continue
            # Require the organization name to match the government, not just its mailing city.
            key = r["State"] + "|" + r["Organization name"].strip().casefold()
            domains[r["Domain type"]].setdefault(key, r["Domain name"])
    return {"as_of": date.today().isoformat(), "areas": areas, "domains": domains}


if __name__ == "__main__":
    data = make(*(Path(arg) for arg in sys.argv[1:4]))
    print(len(data["areas"]), "jurisdictions,", sum(len(a["people"]) for a in data["areas"].values()), "office records")
    target = Path(__file__).resolve().parents[1] / "src/constituent/local-offices.json.gz"
    target.write_bytes(gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0))
