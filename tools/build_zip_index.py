"""Build the bundled state/ZIP candidate index from the Census 119th CD file."""
import csv
import gzip
import hashlib
import json
from pathlib import Path
import sys

SOURCE = "https://www2.census.gov/geo/docs/maps-data/data/rel2020/cd-sld/tab20_cd11920_zcta520_natl.txt"
DIGEST = "57fad59f65af5179ddd18dcfb8f72482dc0cf04fe26e2b9b2b34c51c04405f77"
FIPS = dict(pair.split(":") for pair in """
01:AL 02:AK 04:AZ 05:AR 06:CA 08:CO 09:CT 10:DE 11:DC 12:FL 13:GA 15:HI 16:ID 17:IL
18:IN 19:IA 20:KS 21:KY 22:LA 23:ME 24:MD 25:MA 26:MI 27:MN 28:MS 29:MO 30:MT 31:NE
32:NV 33:NH 34:NJ 35:NM 36:NY 37:NC 38:ND 39:OH 40:OK 41:OR 42:PA 44:RI 45:SC 46:SD
47:TN 48:TX 49:UT 50:VT 51:VA 53:WA 54:WV 55:WI 56:WY 60:AS 66:GU 69:MP 72:PR 78:VI
""".split())


def build(source, target):
    if hashlib.sha256(source.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("Census source changed. Review the new vintage before rebuilding.")
    mapping = {}
    with source.open(encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle, delimiter="|"):
            district, zipcode = row["GEOID_CD119_20"], row["GEOID_ZCTA5_20"]
            if district and zipcode and int(row["AREALAND_PART"]) and district[2:] != "ZZ":
                number = district[2:]
                if number == "98":  # Delegate or resident commissioner
                    number = "00"
                mapping.setdefault(FIPS[district[:2]] + zipcode, set()).add(number)
    data = {k: sorted(v) for k, v in sorted(mapping.items())}
    target.write_bytes(gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0))


if __name__ == "__main__":
    build(*map(Path, sys.argv[1:]))
