#!/usr/bin/env bash
set -euo pipefail
# Source and CMake build directories are explicit so the same wrapper can be linked for each ABI.
src=${1:?BoringSSL source}
build=${2:?BoringSSL build}
output=${3:?Shared library output}
"${CXX:-c++}" -O2 -fPIC -shared -fvisibility=hidden -Wl,--exclude-libs,ALL,-Bsymbolic,-z,max-page-size=16384 \
  -I"$src/include" "$(dirname "$0")/security.cc" "$build/libcrypto.a" -o "$output"
