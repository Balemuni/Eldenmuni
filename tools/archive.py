"""Read-only extractor for Elden Ring Data*.bhd/bdt archives (own game copy).

Never writes into the game folder. Keys come from eldenring.exe itself.
"""
import base64, ctypes, os, re, struct, sys
import gamepath

GAME = None  # set by gamepath.find() via set_game()
ARCHIVES = ["Data0", "Data1", "Data2", "Data3", r"sd\sd", r"sd\sd_dlc02"]
CACHE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cache")


def set_game(path):
    global GAME, _archives, _oodle
    GAME, _archives, _oodle = path, None, None


def game():
    if GAME is None:
        set_game(gamepath.find())
    if not GAME:
        raise FileNotFoundError("Elden Ring not found")
    return GAME


# ---- crypto: Windows CNG (bcrypt.dll), no third-party packages -------------
_bc = ctypes.WinDLL("bcrypt")
_vp, _ul = ctypes.c_void_p, ctypes.c_ulong
_bc.BCryptOpenAlgorithmProvider.argtypes = [ctypes.POINTER(_vp), ctypes.c_wchar_p, ctypes.c_wchar_p, _ul]
_bc.BCryptSetProperty.argtypes = [_vp, ctypes.c_wchar_p, ctypes.c_void_p, _ul, _ul]
_bc.BCryptGenerateSymmetricKey.argtypes = [_vp, ctypes.POINTER(_vp), _vp, _ul, ctypes.c_char_p, _ul, _ul]
_bc.BCryptDecrypt.argtypes = [_vp, ctypes.c_char_p, _ul, _vp, _vp, _ul, ctypes.c_void_p, _ul, ctypes.POINTER(_ul), _ul]
_bc.BCryptDestroyKey.argtypes = [_vp]
_bc.BCryptCloseAlgorithmProvider.argtypes = [_vp, _ul]


def aes_decrypt(key, data, iv=None):
    """AES-ECB (iv None) or AES-CBC, no padding; len(data) % 16 == 0."""
    alg, hk = _vp(), _vp()
    if _bc.BCryptOpenAlgorithmProvider(ctypes.byref(alg), "AES", None, 0):
        raise OSError("BCryptOpenAlgorithmProvider")
    try:
        mode = ctypes.create_unicode_buffer("ChainingModeECB" if iv is None else "ChainingModeCBC")
        _bc.BCryptSetProperty(alg, "ChainingMode", mode, ctypes.sizeof(mode), 0)
        if _bc.BCryptGenerateSymmetricKey(alg, ctypes.byref(hk), None, 0, key, len(key), 0):
            raise OSError("BCryptGenerateSymmetricKey")
        ivb = ctypes.create_string_buffer(iv, len(iv)) if iv else None
        out, n = ctypes.create_string_buffer(len(data)), _ul()
        st = _bc.BCryptDecrypt(hk, data, len(data), None, ivb, len(iv) if iv else 0, out, len(data), ctypes.byref(n), 0)
        if st:
            raise OSError("BCryptDecrypt 0x%x" % (st & 0xFFFFFFFF))
        return out.raw[:n.value]
    finally:
        if hk:
            _bc.BCryptDestroyKey(hk)
        _bc.BCryptCloseAlgorithmProvider(alg, 0)


def _der_ints(der):
    """INTEGERs of a PKCS#1 RSAPublicKey: SEQUENCE { n, e }."""
    def length(p):
        n = der[p]
        if n < 0x80:
            return n, p + 1
        k = n & 0x7F
        return int.from_bytes(der[p + 1:p + 1 + k], "big"), p + 1 + k
    assert der[0] == 0x30
    _, p = length(1)
    out = []
    while p < len(der) and der[p] == 0x02:
        n, p = length(p + 1)
        out.append(int.from_bytes(der[p:p + n], "big"))
        p += n
    return out


def exe_keys():
    blob = open(os.path.join(game(), "eldenring.exe"), "rb").read()
    pems = re.findall(rb"-----BEGIN RSA PUBLIC KEY-----(.+?)-----END RSA PUBLIC KEY-----", blob, re.S)
    keys = []
    for p in pems:
        n, e = _der_ints(base64.b64decode(b"".join(p.split())))[:2]
        keys.append((n, e))
    return keys


def rsa_decrypt(data, n, e):
    size = (n.bit_length() + 7) // 8
    out = bytearray()
    for i in range(0, len(data), size):
        c = int.from_bytes(data[i:i + size], "big")
        out += pow(c, e, n).to_bytes(size, "big")[1:]  # BouncyCastle raw RSA: 256 in, 255 out
    return bytes(out)


def path_hash(path):
    path = "/" + path.replace("\\", "/").lower().lstrip("/")
    h = 0
    for ch in path:
        h = (h * 0x85 + ord(ch)) & 0xFFFFFFFFFFFFFFFF
    return h


_oodle = None


def oodle():
    global _oodle
    if _oodle is None:
        _oodle = ctypes.WinDLL(os.path.join(game(), "oo2core_6_win64.dll"))
        f = _oodle.OodleLZ_Decompress
        f.restype = ctypes.c_int64
        f.argtypes = [ctypes.c_char_p, ctypes.c_int64, ctypes.c_char_p, ctypes.c_int64,
                      ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_int64,
                      ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int64, ctypes.c_int]
    return _oodle


def dcx(data):
    """Decompress a DCX container (KRAK/oodle, DFLT/zlib, ZSTD). Returns data unchanged if not DCX."""
    if data[:4] != b"DCX\0":
        return data
    usize, csize = struct.unpack(">II", data[0x1C:0x24])
    fmt = data[0x28:0x2C]
    comp = data[0x4C:0x4C + csize]
    if fmt == b"KRAK":
        buf = ctypes.create_string_buffer(usize + 256)
        n = oodle().OodleLZ_Decompress(comp, len(comp), buf, usize, 1, 0, 0, None, 0, None, None, None, 0, 3)
        if n != usize:
            raise ValueError("oodle failed %d/%d" % (n, usize))
        return buf.raw[:usize]
    if fmt == b"DFLT":
        import zlib
        return zlib.decompress(comp)
    if fmt == b"ZSTD":
        import zstandard  # only needed if a ZSTD file shows up
        return zstandard.ZstdDecompressor().decompress(comp, max_output_size=usize)
    raise ValueError("unknown DCX " + repr(fmt))


class Archive:
    def __init__(self, name, key):
        self.name = name
        cache = os.path.join(CACHE, name.replace("\\", "_") + ".bhd5")
        src = os.path.join(game(), name + ".bhd")
        if os.path.exists(cache) and os.path.getmtime(cache) > os.path.getmtime(src):
            bhd = open(cache, "rb").read()
        else:
            bhd = rsa_decrypt(open(src, "rb").read(), *key)
            os.makedirs(CACHE, exist_ok=True)
            open(cache, "wb").write(bhd)
        assert bhd[:4] == b"BHD5", name
        self.bdt = os.path.join(game(), name + ".bdt")
        self.files = {}
        bucket_count, buckets_off = struct.unpack_from("<ii", bhd, 0x10)
        for b in range(bucket_count):
            cnt, off = struct.unpack_from("<ii", bhd, buckets_off + b * 8)
            for i in range(cnt):
                h, psize, usize, foff, sha_off, aes_off = struct.unpack_from("<QiiqqQ", bhd, off + i * 0x28)
                aes = None
                if aes_off:
                    key16 = bhd[aes_off:aes_off + 16]
                    rc = struct.unpack_from("<i", bhd, aes_off + 16)[0]
                    ranges = [struct.unpack_from("<qq", bhd, aes_off + 20 + r * 16) for r in range(rc)]
                    aes = (key16, ranges)
                self.files[h] = (psize, usize, foff, aes)

    def locate(self, path):
        """(bdt file, offset, size) of an unencrypted entry, for reading parts in place."""
        e = self.files.get(path_hash(path))
        if e and not e[3]:
            return self.bdt, e[2], e[0]
        return None

    def read(self, path):
        e = self.files.get(path_hash(path))
        if not e:
            return None
        psize, usize, foff, aes = e
        with open(self.bdt, "rb") as f:
            f.seek(foff)
            data = bytearray(f.read(psize))
        if aes:
            key16, ranges = aes
            for s, t in ranges:
                if s == -1 or t == -1 or s == t:
                    continue
                data[s:t] = aes_decrypt(key16, bytes(data[s:t]))
        return bytes(data[:usize or psize])


_archives = None


def archives():
    global _archives
    if _archives is None:
        keys = exe_keys()
        _archives = []
        for name in ARCHIVES:
            if not os.path.exists(os.path.join(game(), name + ".bhd")):
                continue  # e.g. sd_dlc02 without the DLC
            raw = open(os.path.join(game(), name + ".bhd"), "rb").read(512)
            for k in keys:
                if rsa_decrypt(raw[:256], *k)[:4] == b"BHD5":
                    _archives.append(Archive(name, k))
                    break
            else:
                print("no key for", name, file=sys.stderr)
    return _archives


def locate(path):
    for a in archives():
        r = a.locate(path)
        if r:
            return r
    return None


def read(path):
    for a in archives():
        d = a.read(path)
        if d is not None:
            return d
    return None


# ---- binders -------------------------------------------------------------

def bnd4_entries(data, bdt=None):
    """Yield (name, bytes) for BND4 / BHF4 (+bdt bytes)."""
    magic = data[:4]
    assert magic in (b"BND4", b"BHF4"), magic
    count = struct.unpack_from("<i", data, 0x0C)[0]
    fh_size = struct.unpack_from("<q", data, 0x20)[0]
    unicode = data[0x30]
    fmt = data[0x31]
    # format bits are stored reversed unless BitBigEndian (= byte 0x0A == 0)
    if data[0x0A] != 0:
        fmt = int("{:08b}".format(fmt)[::-1], 2)
    long_off = bool(fmt & 0b00010000)
    has_ids = bool(fmt & 0b00000010)
    has_names = bool(fmt & 0b00001100)
    compressed = bool(fmt & 0b00100000)
    pos = 0x40
    for _ in range(count):
        p = pos + 8  # flags(1) + 3 zero + int -1
        csize = struct.unpack_from("<q", data, p)[0]; p += 8
        usize = None
        if compressed:
            usize = struct.unpack_from("<q", data, p)[0]; p += 8
        if long_off:
            doff = struct.unpack_from("<q", data, p)[0]; p += 8
        else:
            doff = struct.unpack_from("<I", data, p)[0]; p += 4
        if has_ids:
            p += 4
        name = None
        if has_names:
            noff = struct.unpack_from("<I", data, p)[0]; p += 4
            if unicode:
                end = noff
                while data[end:end + 2] != b"\0\0":
                    end += 2
                name = data[noff:end].decode("utf-16-le")
            else:
                name = data[noff:data.index(b"\0", noff)].decode("shift_jis")
        pos += fh_size
        src = bdt if bdt is not None else data
        blob = src[doff:doff + csize]
        yield name, dcx(blob)


def tpf_textures(data):
    data = dcx(data)
    assert data[:4] == b"TPF\0"
    count = struct.unpack_from("<i", data, 8)[0]
    enc = data[0x0E]
    pos = 0x10
    for _ in range(count):
        foff, fsize = struct.unpack_from("<Ii", data, pos)
        noff = struct.unpack_from("<I", data, pos + 12)[0]
        has_float = struct.unpack_from("<i", data, pos + 16)[0]
        pos += 20
        if has_float:
            ln = struct.unpack_from("<i", data, pos + 4)[0]
            pos += 8 + ln
        if enc == 1:
            end = noff
            while data[end:end + 2] != b"\0\0":
                end += 2
            name = data[noff:end].decode("utf-16-le")
        else:
            name = data[noff:data.index(b"\0", noff)].decode("shift_jis")
        yield name, data[foff:foff + fsize]


if __name__ == "__main__":
    for a in archives():
        print(a.name, len(a.files))
    for p in sys.argv[1:]:
        d = read(p)
        print(p, None if d is None else len(d))
