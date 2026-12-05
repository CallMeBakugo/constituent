#!/usr/bin/env python3
"""Build pinned native components. Outputs stay in the supplied build directory."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
from urllib.request import urlopen

BORING = "28b35f3b3e55ea27a855a513bfe68bace2d56d66"
SOURCES = {
    "sqlcipher3-0.6.5.tar.gz": ("https://files.pythonhosted.org/packages/8b/89/6f67a4ea4e837f32b837808665c03b9caca82b3df699c870676b362d6df5/sqlcipher3-0.6.5.tar.gz", "368a77f1bc8f6a5b88a7b0774bcf681dc8127511948727a359223629efd9d634"),
    "boringssl.tar.gz": (f"https://codeload.github.com/google/boringssl/tar.gz/{BORING}", "de7ee70acb96e5fb2c6beacdfcf94ad0ee285614f6a3e1b03084c598216a56a8"),
    "openssl-3.5.10.tar.gz": ("https://github.com/openssl/openssl/releases/download/openssl-3.5.10/openssl-3.5.10.tar.gz", "809c73022dfbda5dc7c6c6908cb838d59cbbace61c02f4e6b5cbf0b3c456ca03"),
    "sqlcipher-v4.21.0.tar.gz": ("https://codeload.github.com/sqlcipher/sqlcipher/tar.gz/refs/tags/v4.21.0", "d5dbdde14020dcfaf30467b76481d3ea69abfd587197ada3faa56da85749895e"),
}
HERE = Path(__file__).resolve().parent


def source(root, filename, dirname):
    archive = root / filename
    url, digest = SOURCES[filename]
    if not archive.exists():
        with urlopen(url) as response, archive.with_suffix(".part").open("wb") as out:
            shutil.copyfileobj(response, out)
        archive.with_suffix(".part").replace(archive)
    with archive.open("rb") as handle:
        if hashlib.file_digest(handle, "sha256").hexdigest() != digest:
            raise ValueError(f"Digest mismatch: {filename}")
    if not (root / dirname).exists():
        with tarfile.open(archive) as tgz:
            tgz.extractall(root, filter="data")
    return root / dirname


def build(root, ndk=None):
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    bssl = source(root, "boringssl.tar.gz", "boringssl-" + BORING)
    target = "android" if ndk else "linux"
    directory = root / ("pake-" + target)
    out = root / ("native-" + target)
    out.mkdir(exist_ok=True)
    flags = f"-ffile-prefix-map={root}=. -ffile-prefix-map={Path.home()}=/build"
    args = ["cmake","-S",bssl,"-B",directory,"-GNinja","-DBUILD_TESTING=OFF","-DCMAKE_BUILD_TYPE=Release","-DCMAKE_POSITION_INDEPENDENT_CODE=ON",f"-DCMAKE_C_FLAGS={flags}",f"-DCMAKE_CXX_FLAGS={flags}"]
    env = os.environ.copy()
    env["SOURCE_DATE_EPOCH"] = "1796428800"
    jobs = str(min(10, os.cpu_count() or 1))
    if ndk:
        ndk = ndk.resolve()
        toolbin = ndk / "toolchains/llvm/prebuilt/linux-x86_64/bin"
        args += [f"-DCMAKE_TOOLCHAIN_FILE={ndk}/build/cmake/android.toolchain.cmake","-DANDROID_ABI=arm64-v8a","-DANDROID_PLATFORM=android-28"]
        env.update(ANDROID_NDK_ROOT=str(ndk), PATH=f"{toolbin}:{env['PATH']}", CXX=str(toolbin/"aarch64-linux-android28-clang++"))
    def run(args, **kwargs):
        subprocess.run(args, env=env, check=True, **kwargs)
    run(args)
    run(["cmake","--build",directory,"--target","crypto","-j",jobs])
    wrapper = out / ("libconstituentsecurity.so" if ndk else "_security.abi3.so")
    run([HERE/"build-pairing.sh",bssl,directory,wrapper])
    if not ndk:
        run(["strip","--strip-unneeded",wrapper])
        return wrapper
    openssl = source(root,"openssl-3.5.10.tar.gz","openssl-3.5.10")
    run(["./Configure","android-arm64","-D__ANDROID_API__=28","shared","no-tests","no-module","no-legacy","-Wl,-z,max-page-size=16384","--prefix=/nonexistent/constituent"],cwd=openssl)
    run(["make","-j"+jobs,"SHLIB_VERSION=","all"],cwd=openssl)
    for lib in ("libcrypto.so","libssl.so"):
        shutil.copyfile(openssl/lib,out/lib)
    sql = source(root,"sqlcipher-v4.21.0.tar.gz","sqlcipher-4.21.0")
    run(["./configure","--with-tempstore=yes","--disable-tcl"],cwd=sql)
    run(["make","sqlite3.c"],cwd=sql)
    cc = toolbin / "aarch64-linux-android28-clang"
    opts = ["-O2","-fPIC","-shared","-Wl,-z,max-page-size=16384",f"-ffile-prefix-map={root}=."]
    run([cc,*opts,"-Wl,-soname,libsqlite3.so","-DSQLITE_HAS_CODEC","-DSQLITE_TEMP_STORE=3","-DSQLITE_ENABLE_FTS5","-DSQLITE_ENABLE_COLUMN_METADATA","-DSQLITE_EXTRA_INIT=sqlcipher_extra_init","-DSQLITE_EXTRA_SHUTDOWN=sqlcipher_extra_shutdown","-DSQLITE_THREADSAFE=1","-I"+str(openssl/"include"),sql/"sqlite3.c","-L"+str(openssl),"-lcrypto","-lm","-ldl","-o",out/"libsqlite3.so"])
    run([cc,*opts,HERE.parent/"android/privacy-bridge.c","-o",out/"libconstituentbridge.so"])
    for lib in out.glob("*.so"):
        run([toolbin/"llvm-strip","--strip-unneeded",lib])


def desktop_database(root):
    """Build a private DB-API extension with the pinned SQLCipher and OpenSSL."""
    import sysconfig
    root = root.resolve()
    root.mkdir(exist_ok=True, parents=True)
    work = root/"desktop-db"
    work.mkdir(exist_ok=True)
    for name in ("openssl-3.5.10.tar.gz","sqlcipher-v4.21.0.tar.gz","sqlcipher3-0.6.5.tar.gz"):
        if (root/name).exists() and not (work/name).exists():
            os.link(root/name,work/name)
    ssl = source(work,"openssl-3.5.10.tar.gz","openssl-3.5.10")
    sql = source(work,"sqlcipher-v4.21.0.tar.gz","sqlcipher-4.21.0")
    binding = source(work,"sqlcipher3-0.6.5.tar.gz","sqlcipher3-0.6.5")
    jobs = str(min(10,os.cpu_count() or 1))
    def run(args, **kwargs):
        subprocess.run(args,check=True,**kwargs)
    marker = ssl/".constituent-static-build-v1"
    if not marker.is_file():
        run(["./Configure","no-shared","no-tests","no-module","no-legacy","-fPIC",
             "--prefix=/nonexistent/constituent"],cwd=ssl)
        run(["make","-j"+jobs,"build_libs"],cwd=ssl)
        marker.touch()
    if not (sql/"sqlite3.c").is_file():
        run(["./configure","--with-tempstore=yes","--disable-tcl"],cwd=sql)
        run(["make","sqlite3.c"],cwd=sql)
    cc = os.environ.get("CC","cc")
    flags = ["-O2","-fPIC","-fvisibility=hidden",f"-ffile-prefix-map={root}=.",f"-ffile-prefix-map={Path.home()}=/build"]
    obj = work/"sqlcipher.o"
    if not obj.is_file():
        run([cc,*flags,"-DSQLITE_HAS_CODEC","-DSQLITE_TEMP_STORE=3","-DSQLITE_ENABLE_FTS5",
             "-DSQLITE_ENABLE_COLUMN_METADATA","-DSQLITE_EXTRA_INIT=sqlcipher_extra_init",
             "-DSQLITE_EXTRA_SHUTDOWN=sqlcipher_extra_shutdown","-DSQLITE_THREADSAFE=1",
             "-I"+str(ssl/"include"),"-c",sql/"sqlite3.c","-o",obj])
    # The unmodified upstream binding uses a relative include for its vendor header.
    shutil.copyfile(sql/"sqlite3.h",binding/"vendor/sqlite3.h")
    output = work/("_sqlite3"+sysconfig.get_config_var("EXT_SUFFIX"))
    run([cc,*flags,"-shared","-Wl,-Bsymbolic,--exclude-libs,ALL","-DSQLITE_HAS_CODEC",
         '-DMODULE_NAME="constituent._sqlite3"',"-I"+sysconfig.get_path("include"),
         *sorted((binding/"src").glob("*.c")),obj,ssl/"libcrypto.a","-pthread","-ldl","-lm","-o",output])
    run(["strip","--strip-unneeded",output])
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build_dir",type=Path)
    parser.add_argument("--ndk",type=Path)
    args = parser.parse_args()
    build(args.build_dir,args.ndk)
