"""Params (regulation.bin) and texts (msgbnd) from the own game copy."""
import os, struct, functools
import archive as A

ER_REG_KEY = bytes.fromhex("99BFFC366A6BC8C6F5827D093602D676C42892A01C207FB024D3AF4E493FEF99")


@functools.lru_cache(None)
def regulation():
    raw = open(os.path.join(A.game(), "regulation.bin"), "rb").read()
    body = raw[16:len(raw) - (len(raw) - 16) % 16]
    data = A.dcx(A.aes_decrypt(ER_REG_KEY, body, raw[:16]))
    return {os.path.basename(n).replace(".param", ""): b for n, b in A.bnd4_entries(data)}


def param_rows(name):
    """Return list of (id, bytes) rows of a param."""
    p = regulation()[name]
    count = struct.unpack_from("<H", p, 0x0A)[0]
    flags1 = p[0x2D]
    assert flags1 & 0x04, "expected LongDataOffset"
    offs = [struct.unpack_from("<iiqq", p, 0x40 + i * 24) for i in range(count)]
    data_end = len(p)
    starts = sorted(set(o[2] for o in offs))
    size = (starts[1] - starts[0]) if len(starts) > 1 else None
    rows = []
    for rid, _, doff, _ in offs:
        rows.append((rid, p[doff:doff + size] if size else p[doff:data_end]))
    return rows


@functools.lru_cache(None)
def fmg_texts(lang="engus"):
    """Merge all FMG files of item/menu msgbnds into {fmgname: {id: text}}."""
    out = {}
    for bnd in ("item", "menu"):
        for suffix in ("", "_dlc01", "_dlc02"):
            data = A.read("/msg/%s/%s%s.msgbnd.dcx" % (lang, bnd, suffix))
            if data is None:
                continue
            for name, f in A.bnd4_entries(A.dcx(data)):
                key = os.path.basename(name).replace(".fmg", "")
                key = key.replace("_dlc01", "").replace("_dlc02", "")
                out.setdefault(key, {}).update(parse_fmg(f))
    return out


def parse_fmg(d):
    groups = struct.unpack_from("<i", d, 0x0C)[0]
    soff = struct.unpack_from("<q", d, 0x18)[0]
    res = {}
    for g in range(groups):
        idx, first, last, _ = struct.unpack_from("<iiii", d, 0x28 + g * 16)
        for j in range(last - first + 1):
            o = struct.unpack_from("<q", d, soff + (idx + j) * 8)[0]
            if o:
                e = o
                while d[e:e + 2] != b"\0\0":
                    e += 2
                t = d[o:e].decode("utf-16-le")
                if t and t != "[ERROR]":
                    res[first + j] = t
    return res


if __name__ == "__main__":
    reg = regulation()
    print(len(reg), sorted(k for k in reg if "Map" in k or "Bonfire" in k))
    t = fmg_texts()
    print({k: len(v) for k, v in t.items()})
