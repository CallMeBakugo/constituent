"""Hold the desktop session secret in the kernel's process keyring until logout."""
import ctypes as c
from functools import lru_cache
import secrets

@lru_cache(maxsize=1)
def library():
    try:
        lib = c.CDLL("libkeyutils.so.1", use_errno=True)
    except OSError as exc:
        raise ValueError("The Linux process keyring is unavailable.") from exc
    lib.add_key.argtypes = [c.c_char_p,c.c_char_p,c.c_void_p,c.c_size_t,c.c_int32]
    lib.add_key.restype = c.c_int32
    lib.keyctl_setperm.argtypes = [c.c_int32,c.c_uint32]
    lib.keyctl_setperm.restype = c.c_long
    lib.keyctl_read.argtypes = [c.c_int32,c.c_void_p,c.c_size_t]
    lib.keyctl_read.restype = c.c_long
    lib.keyctl_revoke.argtypes = [c.c_int32]
    lib.keyctl_revoke.restype = c.c_long
    return lib


def stash(key):
    lib = library()
    name = ("constituent/" + secrets.token_hex(16)).encode()
    handle = lib.add_key(b"user", name, key, len(key), -2)  # KEY_SPEC_PROCESS_KEYRING
    if handle < 0:
        raise ValueError("Cannot create a process-scoped session key.")
    if lib.keyctl_setperm(handle, 0x3f000000) < 0:  # possessor only
        lib.keyctl_revoke(handle)
        raise ValueError("Cannot restrict the session key.")
    return handle


def recover(handle):
    buf = c.create_string_buffer(32)
    if library().keyctl_read(handle, buf, 32) != 32:
        raise ValueError("The desktop session ended.")
    return buf.raw


def discard(handle):
    library().keyctl_revoke(handle)
