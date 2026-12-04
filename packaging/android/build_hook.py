"""Adjust the generated Qt bootstrap immediately before Gradle packages the app."""

from pathlib import Path
from shutil import copytree
from subprocess import run
from xml.etree import ElementTree as ET


def before_apk_assemble(toolchain):
    src = Path("src/main")
    # Let Qt receive the first Android Back press. The pinned bootstrap
    # otherwise consumes it before the active drawer or detail page can react.
    activity = src / "java/org/kivy/android/PythonActivity.java"
    if "long lastBackClick" in activity.read_text():
        run(["patch", "--batch", "--forward", "-p0", "-i",
             str(Path(__file__).with_name("qt-back.patch"))], check=True)
    android = "http://schemas.android.com/apk/res/android"
    ET.register_namespace("android", android)
    manifest = ET.parse(src / "AndroidManifest.xml")
    copytree(Path(__file__).with_name("res"), src / "res", dirs_exist_ok=True)
    app = manifest.find("application")
    app.set(f"{{{android}}}icon", "@mipmap/ic_launcher")
    app.set(f"{{{android}}}roundIcon", "@mipmap/ic_launcher")
    app.set(f"{{{android}}}name", "org.constituent.mobile.ConstituentApplication")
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
