"""Normalize host build roots in the pinned bootstrap without changing ELF or pyc offsets."""
import gzip
import io
from pathlib import Path
import re
import tarfile
import zipfile

ROOT = re.compile(rb"/home/[a-zA-Z0-9._-]+/(?:Documents/Codex/[0-9-]+/[a-zA-Z0-9._-]+/work/)?")

def normalize(data):
    def replacement(match):
        # A fixed-width path preserves ELF string offsets and Python marshal lengths.
        return b"/" + b"_" * (len(match[0])-2) + b"/"
    return ROOT.sub(replacement,data)


def normalize_zip(data):
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as old, zipfile.ZipFile(buf,"w") as out:
        for info in old.infolist():
            out.writestr(info,normalize(old.read(info)))
    return buf.getvalue()


def normalize_runtime(directory):
    for path in directory.glob("*.so"):
        if path.name != "libpybundle.so":
            data = path.read_bytes()
            normalized = normalize(data)
            if normalized != data:
                path.write_bytes(normalized)
            continue
        old_data = path.read_bytes()
        with tarfile.open(fileobj=io.BytesIO(old_data)) as old, path.open("wb") as raw, gzip.GzipFile(fileobj=raw,mode="wb",mtime=0,filename="") as gz, tarfile.open(fileobj=gz,mode="w") as out:
            for item in old:
                if not item.isfile():
                    out.addfile(item)
                    continue
                data = old.extractfile(item).read()
                data = normalize_zip(data) if item.name.endswith(".zip") else normalize(data)
                item.size = len(data)
                out.addfile(item,io.BytesIO(data))
