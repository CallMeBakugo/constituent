"""Verify a downloaded 3.x release against this checkout without launching the app."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import tarfile
import tomllib
import zipfile

from release_inventory import inventory

ROOT = Path(__file__).resolve().parent.parent
SIGNER = "8d32d8e2a2f9d8d0b4c2b9a63eaf0d3e93de3ef4aa92317f60167b2b1e46fd08"


def verify(directory, apksigner):
    version = tomllib.loads((ROOT/"pyproject.toml").read_text())["project"]["version"]
    files = []
    for line in (directory/"SHA256SUMS").read_text().splitlines():
        digest, name = line.split("  ",1)
        if not re.fullmatch("[a-zA-Z0-9._-]+",name) or not re.fullmatch("[a-f0-9]{64}",digest):
            raise ValueError("Invalid checksum manifest")
        path = directory/name
        with path.open("rb") as handle:
            if hashlib.file_digest(handle,"sha256").hexdigest()!=digest:
                raise ValueError(f"Digest mismatch for {name}")
        files.append(path)
    components = [p for p in files if p.suffix in (".apk",".gz",".whl")]
    bom = next(p for p in files if p.name.endswith(".cdx.json"))
    if json.loads(bom.read_text()) != inventory(components):
        raise ValueError("Component inventory differs from the downloaded artifacts")
    apk = directory/f"constituent-{version}-arm64-v8a.apk"
    result = subprocess.run([apksigner,"verify","--print-certs",apk],capture_output=True,text=True,check=True)
    if re.findall(r"^Signer #\d+ certificate SHA-256 digest: (\w+)$",result.stdout,re.M)!=[SIGNER]:
        raise ValueError("Unexpected APK signer")
    target = ROOT/"src/constituent"
    expected = {f"constituent/{p.name}":p.read_bytes() for p in target.iterdir()
                if p.suffix in (".py",".gz") and p.name!="__main__.py"}
    expected["main.py"] = (ROOT/"packaging/android/main.py").read_bytes()
    with zipfile.ZipFile(apk) as archive, tarfile.open(fileobj=io.BytesIO(archive.read("assets/private.tar"))) as bundle:
        actual = {entry.name:bundle.extractfile(entry).read() for entry in bundle if entry.isfile()
                  and (entry.name.startswith("constituent/") or entry.name=="main.py")}
        if expected != actual:
            raise ValueError("APK application payload differs from checkout")
    print("Release hashes, native inventory, APK signer and application source verified.")


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory",type=Path)
    parser.add_argument("--apksigner",default="apksigner")
    args=parser.parse_args()
    verify(args.directory,args.apksigner)
