"""Minimal Havok 2018 tagfile (TAG0) reader: just enough to pull hkaiNavMesh faces out of the game's navmeshes."""
import struct


def _varint(b, p):
    c = b[p]
    if c < 0x80:
        return c, p + 1
    if c < 0xC0:
        return ((c & 0x3F) << 8) | b[p + 1], p + 2
    if c < 0xE0:
        return ((c & 0x1F) << 16) | (b[p + 1] << 8) | b[p + 2], p + 3
    if c < 0xE8:
        return ((c & 7) << 24) | (b[p + 1] << 16) | (b[p + 2] << 8) | b[p + 3], p + 4
    return int.from_bytes(b[p + 1:p + 5], "big"), p + 5  # shortcut: 5-byte form guessed, never seen in navmeshes


def _sections(b, p, end, out):
    while p < end:
        size = struct.unpack_from(">I", b, p)[0] & 0x3FFFFFFF
        tag = b[p + 4:p + 8].decode("ascii", "replace")
        if tag in ("TAG0", "TYPE", "INDX"):
            _sections(b, p + 8, p + size, out)
        else:
            out[tag] = (p + 8, p + size)
        p += max(size, 8)
    return out


def items(b):
    """[(type name, absolute data offset, count)] of every item in the tagfile."""
    s = _sections(b, 0, len(b), {})
    names_raw = b[s["TSTR"][0]:s["TSTR"][1]].split(b"\0")
    p = s["TNA1"][0]
    n, p = _varint(b, p)
    names = [None]
    for _ in range(1, n):
        ni, p = _varint(b, p)
        tc, p = _varint(b, p)
        for _ in range(tc):
            _, p = _varint(b, p)
            _, p = _varint(b, p)
        names.append(names_raw[ni].decode("ascii", "replace"))
    data = s["DATA"][0]
    out = []
    p, end = s["ITEM"]
    while p + 12 <= end:
        ft, off, cnt = struct.unpack_from("<III", b, p)
        p += 12
        t = ft & 0xFFFFFF
        out.append((names[t] if t < len(names) else None, data + off, cnt))
    return out


def navmesh(b):
    """(vertices [(x, y, z)], faces [[vertex index, ...]]) or None. Face 16 B, Edge 20 B (vertex a first)."""
    it = {}
    for t, off, cnt in items(b):
        if t in ("hkaiNavMesh::Face", "hkaiNavMesh::Edge", "hkVector4") and t not in it:
            it[t] = (off, cnt)
    if len(it) < 3:
        return None
    vo, vc = it["hkVector4"]
    eo, ec = it["hkaiNavMesh::Edge"]
    fo, fc = it["hkaiNavMesh::Face"]
    verts = [struct.unpack_from("<3f", b, vo + 16 * i) for i in range(vc)]
    edge_a = [struct.unpack_from("<i", b, eo + 20 * i)[0] for i in range(ec)]
    faces = []
    for i in range(fc):
        start, _, num = struct.unpack_from("<iih", b, fo + 16 * i)
        f = [edge_a[start + k] for k in range(num) if 0 <= start + k < ec]
        if len(f) >= 3 and all(0 <= v < vc for v in f):
            faces.append(f)
    return verts, faces
