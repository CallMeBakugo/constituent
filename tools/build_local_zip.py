"""Build offline ZIP geography and office snapshots from public Census/Open States inputs."""
import csv
import gzip
import hashlib
import json
from pathlib import Path
import sys
from build_zip_index import FIPS

AREAS = {
    "county": ("COUNTY_20", "3ed41278d637dc249e0323306f68be8a6c234e3090f4de88ef328dee71aeaaaf"),
    "place": ("PLACE_20", "698a5dad71ed419411677d0ffd8ecd9331067f59c472cdd239b92c12f698285d"),
    "sldl": ("SLDL2022_20", "9a06b6c707f3a23241a343579b887c14b762bffa0be533dbfa1c8294b06d4f41"),
    "sldu": ("SLDU2022_20", "feeb862e0092da5eff50de7746b85ae65c64739eb0cc9b441f1096e455ccdb5f"),
}
FIELDS = ("name","current_district","current_chamber","capitol_voice","district_voice","email","district_address","capitol_address","links")

def build(source, output):
    names, lookup, rosters, inputs = {}, {}, {}, {}
    for kind, (suffix, digest) in AREAS.items():
        path = source / f"zcta-{kind}.txt"
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Unexpected Census data: {path.name}")
        with path.open(encoding="utf-8-sig") as stream:
            for row in csv.DictReader(stream, delimiter="|"):
                gid, zipcode = row["GEOID_"+suffix], row["GEOID_ZCTA5_20"]
                if not gid or not zipcode or not int(row["AREALAND_PART"]) or gid.endswith("ZZZ"):
                    continue
                key = kind + "/" + gid
                names[key] = row["NAMELSAD_"+suffix]
                lookup.setdefault(FIPS[gid[:2]]+zipcode, set()).add(key)
    for path in sorted((source/"state-rosters").glob("*.csv")):
        inputs[path.stem] = hashlib.sha256(path.read_bytes()).hexdigest()
        with path.open(encoding="utf-8-sig") as stream:
            rosters[path.stem.upper()] = [{f:r[f] for f in FIELDS} for r in csv.DictReader(stream)]
    if len(rosters) != 52:
        raise ValueError("Expected the 50 states, DC and Puerto Rico.")
    data = {"areas":names,"zip":{k:sorted(v) for k,v in lookup.items()},"rosters":rosters,"source_hashes":inputs}
    output.write_bytes(gzip.compress(json.dumps(data,sort_keys=True,separators=(",",":")).encode(),mtime=0))

if __name__ == "__main__":
    build(*map(Path,sys.argv[1:]))
