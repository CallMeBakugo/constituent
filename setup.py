from pathlib import Path
import os
import runpy
import shutil
from setuptools import Extension, setup
from setuptools.command.build_ext import build_ext


class SecurityExtension(build_ext):
    def build_extension(self, ext):
        native = runpy.run_path("packaging/security/build-native.py")
        build = native["desktop_database" if ext.name.endswith("._sqlite3") else "build"]
        cache = Path(os.environ.get("CONSTITUENT_BUILD_CACHE", self.build_temp))
        built = build(cache)
        output = Path(self.get_ext_fullpath(ext.name))
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(built, output)


setup(ext_modules=[Extension("constituent._security", sources=[], py_limited_api=True),
                   Extension("constituent._sqlite3", sources=[])],
      cmdclass={"build_ext": SecurityExtension})
