"""Adjust the generated Qt bootstrap immediately before Gradle packages the app."""

from pathlib import Path
from xml.etree import ElementTree as ET


def before_apk_assemble(toolchain):
    src = Path("src/main")
    android = "http://schemas.android.com/apk/res/android"
    ET.register_namespace("android", android)
    manifest = ET.parse(src / "AndroidManifest.xml")
    manifest.find("application").set(f"{{{android}}}name", "org.constituent.mobile.ConstituentApplication")
    manifest.write(src / "AndroidManifest.xml", encoding="utf-8", xml_declaration=True)

    # The installer only extracts lib*.so into nativeLibraryDir. Python loads
    # its Qt*.abi3.so extensions from their normal location in libpybundle.
    path = src / "res/values/libs.xml"
    tree = ET.parse(path)
    preload = tree.find("*[@name='load_local_libs']")
    for item in list(preload):
        filename = item.text.split(";", 1)[-1]
        if filename.startswith("Qt") and filename.endswith(".abi3.so"):
            preload.remove(item)
    tree.write(path, encoding="utf-8", xml_declaration=True)
