#!/usr/bin/env python3
"""Assemble the ARM64 release from the pinned Qt bootstrap and rebuilt native code."""
import argparse
import gzip
import hashlib
import io
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tomllib
import xml.etree.ElementTree as ET
import zipfile
from normalize_paths import normalize_runtime

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
BASE = "138d1bc3ed5eb3f9a7da1f19ecb621cf526bdd27eb33946207d3170c274aad26"


def assemble(a):
    def run(args):
        subprocess.run(args,check=True)
    stage = a.stage.resolve()
    stage.mkdir(parents=True,exist_ok=True)
    decoded = stage/"decoded"
    with a.base.open("rb") as handle:
        if hashlib.file_digest(handle,"sha256").hexdigest() != BASE:
            raise ValueError("Use the official signed v2.2.0 ARM64 base.")
    run(["java","-jar",a.apktool,"d","-s","-f","-p",stage/"framework","-o",decoded,a.base])
    assets = decoded/"assets/private.tar"
    with zipfile.ZipFile(a.base) as z, tarfile.open(fileobj=io.BytesIO(z.read("assets/private.tar"))) as old, assets.open("wb") as raw, gzip.GzipFile(fileobj=raw,mode="wb",mtime=0,filename="") as gz, tarfile.open(fileobj=gz,mode="w",format=tarfile.USTAR_FORMAT) as out:
        for entry in old:
            if entry.isfile() and (entry.name.startswith("constituent/") or entry.name in ("main.py","Android-runtime-notice.txt")):
                continue
            out.addfile(entry,old.extractfile(entry) if entry.isfile() else None)
        app_files = [(p,"constituent/"+p.name) for p in sorted((ROOT/"src/constituent").iterdir()) if p.suffix in (".py",".gz") and p.name!="__main__.py"]
        app_files += [(HERE/"main.py","main.py"),(HERE/"README.md","Android-runtime-notice.txt")]
        app_files += [(p,"licenses/"+p.name) for p in sorted((HERE.parent/"security").glob("*LICENSE*"))]
        for source, name in app_files:
            entry=tarfile.TarInfo(name)
            entry.size=source.stat().st_size
            entry.mode=0o644
            with source.open("rb") as handle:
                out.addfile(entry,handle)
    strings=decoded/"res/values/strings.xml"
    strings.write_text(re.sub(r'(name="private_version">)[0-9a-f]+',lambda m:m[1]+hashlib.sha1(assets.read_bytes()).hexdigest(),strings.read_text()))
    version = tomllib.loads((ROOT/"pyproject.toml").read_text())["project"]["version"]
    maj,minor,patch = map(int,version.split("."))
    meta=decoded/"apktool.yml"
    meta.write_text(re.sub(r"versionName: [^\n]+","versionName: "+version,re.sub(r"versionCode: \d+","versionCode: "+str(maj*10000+minor*100+patch),meta.read_text())))
    manifest=decoded/"AndroidManifest.xml"
    android="http://schemas.android.com/apk/res/android"
    ET.register_namespace("android",android)
    tree=ET.parse(manifest)
    app=tree.find("application")
    app.set("{"+android+"}usesCleartextTraffic","false")
    app.set("{"+android+"}fullBackupContent","false")
    app.set("{"+android+"}dataExtractionRules","@xml/constituent_backup_rules")
    xml = decoded/"res/xml"
    xml.mkdir(exist_ok=True)
    shutil.copyfile(HERE/"res/xml/constituent_backup_rules.xml", xml/"constituent_backup_rules.xml")
    ET.SubElement(app,"activity",{"{"+android+"}name":"org.constituent.mobile.CredentialActivity","{"+android+"}exported":"false","{"+android+"}excludeFromRecents":"true"})
    tree.write(manifest,encoding="utf-8",xml_declaration=True)
    libs=decoded/"lib/arm64-v8a"
    for name in ("libssl","libcrypto","libsqlite3","libconstituentsecurity","libconstituentbridge"):
        shutil.copyfile(a.native/(name+".so"),libs/(name+".so"))
    normalize_runtime(libs)
    classes=stage/"java"
    classes.mkdir(exist_ok=True)
    stub=stage/"QtApplication.java"
    stub.write_text("package org.qtproject.qt.android.bindings; public class QtApplication extends android.app.Application {}")
    run(["javac","--release","8","-classpath",a.android_jar,"-d",classes,stub,*sorted((HERE/"java").rglob("*.java"))])
    dex=stage/"dex"
    dex.mkdir(exist_ok=True)
    run([a.build_tools/"d8","--min-api","28","--lib",a.android_jar,"--output",dex,*sorted((classes/"org/constituent").rglob("*.class"))])
    shutil.copyfile(dex/"classes.dex",decoded/"classes2.dex")
    run(["java","-jar",a.apktool,"b","-p",stage/"framework","-o",stage/"unsigned.apk",decoded])
    run([a.build_tools/"zipalign","-f","-P","16","4",stage/"unsigned.apk",a.output])


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for field in ("base","native","apktool","android-jar","build-tools","stage","output"):
        p.add_argument("--"+field,type=Path,required=True)
    assemble(p.parse_args())
