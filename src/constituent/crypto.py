"""Bindings for the packaged SPAKE2 and AES-GCM implementations."""
import ctypes as c
from functools import lru_cache
import importlib.resources
import os
from contextlib import contextmanager

@lru_cache(maxsize=1)
def native():
    name = ("libconstituentsecurity.so" if "ANDROID_PRIVATE" in os.environ else
            str(importlib.resources.files("constituent") / "_security.abi3.so"))
    lib = c.CDLL(name)
    ptr = c.c_void_p
    lib.pair_begin.argtypes = [c.c_int, ptr, ptr]
    lib.pair_begin.restype = ptr
    lib.pair_finish.argtypes = [ptr, ptr, ptr]
    lib.pair_free.argtypes = [ptr]
    lib.pair_free.restype = None
    lib.cipher_record.argtypes = [c.c_int, ptr, ptr, ptr, c.c_size_t, ptr, c.c_size_t, ptr, c.c_size_t]
    return lib


@contextmanager
def pairing(host, code):
    msg = c.create_string_buffer(32)
    lib = native()
    ctx = lib.pair_begin(host, code.encode("ascii"), msg)
    if not ctx:
        raise ValueError("Could not start pairing.")
    def finish(other):
        out = c.create_string_buffer(64)
        if len(other) != 32 or not lib.pair_finish(ctx, other, out):
            raise ValueError("Invalid pairing message.")
        return out.raw
    try:
        yield msg.raw, finish
    finally:
        lib.pair_free(ctx)


def record(key, nonce, label, data, *, seal):
    size = len(data) + (16 if seal else -16)
    if len(key) != 32 or len(nonce) != 12 or size < 0:
        raise ValueError("Invalid encrypted record.")
    out = c.create_string_buffer(size)
    if not native().cipher_record(seal, key, nonce, label, len(label), data, len(data), out, size):
        raise ValueError("Could not authenticate the encrypted record.")
    return out.raw
