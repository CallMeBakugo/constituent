import ctypes as c
from functools import lru_cache

Callback = c.CFUNCTYPE(None)

@lru_cache(maxsize=1)
def bridge():
    lib = c.CDLL("libconstituentbridge.so")
    lib.app_request.argtypes = [c.c_char_p, c.c_void_p, c.c_int, c.c_void_p, c.c_int]
    lib.lock_callback.argtypes = [Callback]
    lib.lock_epoch.restype = c.c_uint
    return lib


def request(op, data=b""):
    out = c.create_string_buffer(512)
    size = bridge().app_request(op.encode(), data, len(data), out, len(out))
    if size < 0:
        raise ValueError("Android could not authorize this operation. Check the device screen lock and try again.")
    return out.raw[:size]


def protect(data, mode, *, seal):
    return request(("seal/" if seal else "open/") + mode, data)
