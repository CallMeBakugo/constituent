"""Download the selected local governments' council district layers in WGS84."""

import gzip
import json
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

LAYERS = {
    "53033": ("https://gismaps.kingcounty.gov/imagery/rest/services/Districts/KingCo_Electoral_Districts/MapServer/1", "kccdst"),
    "5363000": ("https://services.arcgis.com/ZOyb2t4B0UYuYNYH/arcgis/rest/services/Seattle_City_Council_Districts/FeatureServer/0", "C_DISTRICT"),
    "47037": ("https://maps.nashville.gov/arcgis/rest/services/HUB/HUB_Internal/MapServer/6", "DISTRICT"),
}


def main():
    maps = {}
    for gid, (url, field) in LAYERS.items():
        fields = field + (",FirstName,LastName,Email,BusinessPhone,Website" if gid == "47037" else "")
        query = urlencode(dict(where="1=1", outFields=fields, returnGeometry="true",
                               outSR=4326, geometryPrecision=6, f="geojson"))
        with urlopen(url + "/query?" + query, timeout=60) as response:
            features = json.load(response)["features"]
        districts = []
        for feature in features:
            props = {key.casefold(): value for key, value in feature["properties"].items()}
            geometry = feature["geometry"]
            polys = geometry["coordinates"] if geometry["type"] == "MultiPolygon" else [geometry["coordinates"]]
            record = {"number": str(props[field.casefold()]), "polys": polys}
            if props.get("firstname") and props.get("lastname"):
                record["office"] = {"name": props["firstname"]+" "+props["lastname"],
                    "role": "Metro Council · District "+record["number"], "district":False,
                    "contact": [p for p in (props.get("businessphone"),props.get("email")) if p],
                    "url":props.get("website") or url}
            districts.append(record)
        if not districts:
            raise ValueError(f"No districts for {gid}")
        maps[gid] = {"source": url, "districts": districts}
    out = Path(__file__).resolve().parents[1] / "src/constituent/council-maps.json.gz"
    out.write_bytes(gzip.compress(json.dumps(maps, separators=(",", ":")).encode(), mtime=0))


if __name__ == "__main__":
    main()
