"""Emit a CycloneDX inventory of the exact distributed files and Android native payload."""
import hashlib
import io
import json
from pathlib import Path
import sys
import tarfile
import zipfile

def digest(data):
    return [{"alg":"SHA-256","content":hashlib.sha256(data).hexdigest()}]

def inventory(assets):
    components=[]
    def component(name, kind, data=None, version=None):
        item={"type":kind,"name":name,"bom-ref":name}
        if data is not None: item["hashes"]=digest(data)
        if version: item["version"]=version
        components.append(item)
    for name, version in (("CPython","3.14.2"),("Qt","6.12.0"),("PySide6","6.12.0"),("Shiboken6","6.12.0"),
        ("OpenSSL","3.5.10"),("SQLCipher","4.21.0"),("SQLite core","3.54.1"),
        ("BoringSSL","28b35f3b3e55ea27a855a513bfe68bace2d56d66"),("python-for-android","58d21141f17c889bf8585f5665921d72028f8831"),("sqlcipher3 (Linux binding source)","0.6.5")):
        component(name,"library",version=version)
    for path in sorted(assets,key=lambda item:item.name):
        component(path.name,"file",path.read_bytes())
        if path.suffix != ".apk":continue
        with zipfile.ZipFile(path) as archive:
            for name in sorted(archive.namelist()):
                if not (name.startswith("lib/") or name in ("classes.dex","classes2.dex","assets/private.tar")):continue
                data=archive.read(name)
                component("apk/"+name,"file",data)
                if name.endswith("/libpybundle.so"):
                    with tarfile.open(fileobj=io.BytesIO(data)) as bundle:
                        for entry in bundle:
                            if entry.isfile() and (entry.name.endswith(".so") or entry.name.endswith("stdlib.zip")):
                                component("python/"+entry.name,"file",bundle.extractfile(entry).read())
    return {"bomFormat":"CycloneDX","specVersion":"1.6","version":1,"components":components}

if __name__=="__main__":
    print(json.dumps(inventory(list(map(Path,sys.argv[1:]))),indent=2))
