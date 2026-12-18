"""Read-only access to the running eldenring.exe (ReadProcessMemory only, never writes)."""
import ctypes, ctypes.wintypes as W, re, struct

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
psapi = ctypes.WinDLL("psapi", use_last_error=True)
PROCESS_VM_READ = 0x10
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

k32.OpenProcess.restype = W.HANDLE
k32.OpenProcess.argtypes = [W.DWORD, W.BOOL, W.DWORD]
k32.ReadProcessMemory.argtypes = [W.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                                  ctypes.POINTER(ctypes.c_size_t)]
k32.CloseHandle.argtypes = [W.HANDLE]
psapi.EnumProcessModulesEx.argtypes = [W.HANDLE, ctypes.POINTER(W.HMODULE), W.DWORD, ctypes.POINTER(W.DWORD), W.DWORD]
psapi.GetModuleBaseNameW.argtypes = [W.HANDLE, W.HMODULE, W.LPWSTR, W.DWORD]

class MODULEINFO(ctypes.Structure):
    _fields_ = [("base", ctypes.c_void_p), ("size", W.DWORD), ("entry", ctypes.c_void_p)]

psapi.GetModuleInformation.argtypes = [W.HANDLE, W.HMODULE, ctypes.POINTER(MODULEINFO), W.DWORD]


def _procs():
    """yield (pid, full exe path) for every process we may query."""
    arr = (W.DWORD * 4096)()
    needed = W.DWORD()
    psapi.EnumProcesses(arr, ctypes.sizeof(arr), ctypes.byref(needed))
    for pid in arr[:needed.value // 4]:
        h = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not h:
            continue
        buf = ctypes.create_unicode_buffer(520)
        size = W.DWORD(520)
        ok = k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size))
        k32.CloseHandle(h)
        if ok:
            yield pid, buf.value


def find_pid(name="eldenring.exe"):
    for pid, path in _procs():
        if path.lower().endswith("\\" + name):
            return pid
    return None


def process_dir(name):
    import os
    for pid, path in _procs():
        if path.lower().endswith("\\" + name):
            return os.path.dirname(path)
    return None


class Proc:
    def __init__(self, pid):
        self.pid = pid
        self.h = k32.OpenProcess(PROCESS_VM_READ | PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not self.h:
            raise OSError("OpenProcess failed %d" % ctypes.get_last_error())
        mods = (W.HMODULE * 1024)()
        needed = W.DWORD()
        psapi.EnumProcessModulesEx(self.h, mods, ctypes.sizeof(mods), ctypes.byref(needed), 0x03)
        mi = MODULEINFO()
        psapi.GetModuleInformation(self.h, mods[0], ctypes.byref(mi), ctypes.sizeof(mi))
        self.base, self.size = mi.base, mi.size

    def close(self):
        k32.CloseHandle(self.h)

    def alive(self):
        code = W.DWORD()
        k32.GetExitCodeProcess(self.h, ctypes.byref(code))
        return code.value == 259  # STILL_ACTIVE

    def read(self, addr, n):
        if not addr or addr < 0x10000 or addr > 0x7FFFFFFFFFFF:
            return None
        buf = ctypes.create_string_buffer(n)
        got = ctypes.c_size_t()
        if not k32.ReadProcessMemory(self.h, ctypes.c_void_p(addr), buf, n, ctypes.byref(got)) or got.value != n:
            return None
        return buf.raw

    def u8(self, a):
        b = self.read(a, 1); return b[0] if b else None

    def i32(self, a):
        b = self.read(a, 4); return struct.unpack("<i", b)[0] if b else None

    def u32(self, a):
        b = self.read(a, 4); return struct.unpack("<I", b)[0] if b else None

    def f32(self, a):
        b = self.read(a, 4); return struct.unpack("<f", b)[0] if b else None

    def ptr(self, a):
        b = self.read(a, 8); return struct.unpack("<Q", b)[0] if b else None

    def chain(self, addr, *offs):
        """deref addr, then for each offset but the last: add+deref; last is added."""
        p = self.ptr(addr)
        for o in offs[:-1]:
            if not p:
                return None
            p = self.ptr(p + o)
        return p + offs[-1] if (p and offs) else p

    def wstr(self, a, n):
        b = self.read(a, n * 2)
        return b.decode("utf-16-le", "ignore").split("\0")[0] if b else None

    def image(self):
        """Whole main module image, read page-wise (unreadable pages zeroed)."""
        out = bytearray(self.size)
        step = 0x10000
        for off in range(0, self.size, step):
            b = self.read(self.base + off, min(step, self.size - off))
            if b:
                out[off:off + len(b)] = b
        return bytes(out)


def aob(img, pattern):
    """pattern like '48 8B 05 ?? ?? ?? ??' -> list of offsets."""
    rx = b"".join(b"." if t == "??" else re.escape(bytes([int(t, 16)])) for t in pattern.split())
    return [m.start() for m in re.finditer(rx, img, re.S)]


def rip_target(img, base, off, disp_at=3, insn_len=7):
    disp = struct.unpack_from("<i", img, off + disp_at)[0]
    return base + off + insn_len + disp
