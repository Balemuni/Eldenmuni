"""In-game map tiles (menu/71_maptile) with the game's own fragment-variant logic.

Coordinates: "map pixels" = level-0 pixels, origin top-left, y down; map size 10496.
Level L has scale SCALES[L]; its tile row y counts from the bottom.
"""
import io, json, os, struct, threading
import archive as A
import gamedata as G

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
CACHE = os.path.join(ROOT, "cache")
MAP_PX = 10496
SCALES = {0: 1.0, 1: 0.75, 2: 0.25, 3: 0.125, 4: 0.0625}
# map id -> (first WorldMapPieceParam row id = bit 0)
PIECE_BASE = {"M00": 0, "M01": 100, "M10": 1000, "M11": None}


def _binder():
    """(header bytes, data file, offset): the 1.2 GB tile data is read in place from the game's Data0.bdt."""
    bdt = A.locate("/menu/71_maptile.tpfbdt")
    if not bdt:
        raise FileNotFoundError("71_maptile.tpfbdt")
    return A.read("/menu/71_maptile.tpfbhd"), bdt[0], bdt[1]


def build_index():
    """{"M00_L0": {"x_y": {mask_hex: [offset, size]}}} saved as json."""
    out_p = os.path.join(CACHE, "tile_index.json")
    if os.path.exists(out_p):
        return json.load(open(out_p))
    bhd = _binder()[0]
    idx = {}

    class Span(bytes):
        pass

    class Recorder:  # captures (offset,size) instead of reading bytes
        def __getitem__(self, s):
            return (s.start, s.stop - s.start)

    orig = A.dcx
    A.dcx = lambda b: b
    try:
        for name, span in A.bnd4_entries(bhd, Recorder()):
            p = os.path.basename(name.replace("\\", "/")).replace(".tpf.dcx", "").split("_")
            key = p[2] + "_" + p[3]
            idx.setdefault(key, {}).setdefault("%d_%d" % (int(p[4]), int(p[5])), {})[p[6]] = list(span)
    finally:
        A.dcx = orig
    json.dump(idx, open(out_p, "w"))
    return idx


def piece_rects():
    """{map: {bit: (flag, minx, maxx, miny, maxy)}}"""
    res = {}
    for rid, b in G.param_rows("WorldMapPieceParam"):
        flag = struct.unpack_from("<I", b, 4)[0]
        r = struct.unpack_from("<4f", b, 8)
        for m, base in PIECE_BASE.items():
            if base is not None and base <= rid < base + 64:
                res.setdefault(m, {})[rid - base] = (flag,) + r
    return res


def load_masks():
    """{master: {lod*10000 + col*100 + row: mask}} from menu/71_maptile.mtmskbnd.dcx (XML entries)."""
    import re
    import xml.etree.ElementTree as ET
    out = {}
    for name, data in A.bnd4_entries(A.dcx(A.read("/menu/71_maptile.mtmskbnd.dcx"))):
        m = re.search(r"MENU_MapTile_(M\d{2})\.mtmsk", name)
        if not m:
            continue
        root = ET.fromstring(data.decode("utf-8", "replace"))
        out[m.group(1)] = {int(c.get("id")): int(c.get("mask")) for c in root
                           if c.get("exists") == "1" and c.get("id") and c.get("mask")}
    return out


class TileSource:
    def __init__(self):
        self.idx = build_index()
        self.rects = piece_rects()
        _, path, self.base = _binder()
        self.bdt = open(path, "rb")  # read-only, shared with the running game
        self.lock = threading.Lock()
        self.pyr_lock = threading.Lock()
        self.tile_locks = {}
        self.mem = {}
        # the game's own per-cell mask table: which world-state bits a cell reacts to
        self.relevant = {}
        masks = load_masks()
        for key, cells in self.idx.items():
            m, lv = key.split("_")
            table = masks.get(m, {})
            for c in cells:
                x, y = map(int, c.split("_"))
                self.relevant[(key, c)] = table.get(int(lv[1:]) * 10000 + x * 100 + y)

    def info(self):
        out = {}
        for key, cells in self.idx.items():
            m, lv = key.split("_")
            out.setdefault(m, {})[lv] = {
                "n": max(int(c.split("_")[0]) for c in cells) + 1,
                "rows": max(int(c.split("_")[1]) for c in cells) + 1,
                "scale": SCALES[int(lv[1:])],
            }
        return out

    def flags_needed(self):
        return {m: {str(bit): v[0] for bit, v in r.items()} for m, r in self.rects.items()}

    def pick(self, key, cell, owned):
        variants = self.idx[key].get(cell)
        if not variants:
            return None
        mask = self.relevant.get((key, cell))
        if mask is None:  # cell without table row: plain art
            return "00000000" if "00000000" in variants else min(variants)
        want = owned & mask
        if "%08x" % want in variants:
            return "%08x" % want
        # combination not shipped: largest shipped subset of what is owned
        best, best_n = "00000000", -1
        for mh in variants:
            m = int(mh, 16)
            if m & ~want:
                continue
            n = bin(m).count("1")
            if n > best_n:
                best, best_n = mh, n
        return best

    def png(self, key, cell, owned):
        mh = self.pick(key, cell, owned)
        if mh is None:
            return None
        ck = (key, cell, mh)
        if ck in self.mem:
            return self.mem[ck]
        disk = os.path.join(CACHE, "tiles", key, "%s_%s.webp" % (cell, mh))
        if os.path.exists(disk):
            data = open(disk, "rb").read()
        else:
            off, size = self.idx[key][cell][mh]
            with self.lock:
                self.bdt.seek(self.base + off)
                raw = self.bdt.read(size)
            from PIL import Image
            dds = next(A.tpf_textures(A.dcx(raw)))[1]
            im = Image.open(io.BytesIO(dds))
            buf = io.BytesIO()
            im.save(buf, "WEBP", quality=88, method=4)
            data = buf.getvalue()
            os.makedirs(os.path.dirname(disk), exist_ok=True)
            tmp = "%s.%d.tmp" % (disk, threading.get_ident())
            open(tmp, "wb").write(data)
            try:
                os.replace(tmp, disk)
            except OSError:  # another thread wrote the same tile
                os.remove(tmp)
        if len(self.mem) > 4000:
            self.mem.clear()
        self.mem[ck] = data
        return data

    # ---- own pyramid built from level 0 (the game's coarse levels have no mask table) ----
    MAXZ = 6  # 256 * 2^6 = 16384 >= 10496

    def pyr(self, master, z, tx, ty, owned):
        """Map-pixel aligned tile: covers [tx, ty] * 256 * 2^z, origin top-left, 256 px webp."""
        n = MAP_PX // 256  # 41 L0 cells
        span = 1 << z
        if tx < 0 or ty < 0 or tx * span >= n or ty * span >= n:
            return None
        if z == 0:
            return self.png(master + "_L0", "%d_%d" % (tx, n - 1 - ty), owned)
        disk = os.path.join(CACHE, "pyr", master, "%08x" % owned, str(z), "%d_%d.webp" % (tx, ty))
        if os.path.exists(disk):
            return open(disk, "rb").read()
        with self.pyr_lock:
            lk = self.tile_locks.setdefault(disk, threading.Lock())
        with lk:  # one builder per tile; different tiles build in parallel
            if os.path.exists(disk):
                return open(disk, "rb").read()
            return self._build(master, z, tx, ty, owned, disk)

    def _build(self, master, z, tx, ty, owned, disk):
        from PIL import Image
        canvas = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
        for i in (0, 1):
            for j in (0, 1):
                d = self.pyr(master, z - 1, tx * 2 + i, ty * 2 + j, owned)
                if d:
                    canvas.paste(Image.open(io.BytesIO(d)).convert("RGBA"), (256 * i, 256 * j))
        buf = io.BytesIO()
        canvas.resize((256, 256), Image.LANCZOS).save(buf, "WEBP", quality=86, method=4)
        data = buf.getvalue()
        os.makedirs(os.path.dirname(disk), exist_ok=True)
        tmp = disk + ".tmp"
        open(tmp, "wb").write(data)
        os.replace(tmp, disk)
        return data

    def warm(self, master, owned):
        """Pre-build the overview levels so zooming out is instant; drop pyramids of older fragment states."""
        import shutil
        base = os.path.join(CACHE, "pyr", master)
        if os.path.isdir(base):
            for d in os.listdir(base):
                if d != "%08x" % owned:
                    shutil.rmtree(os.path.join(base, d), ignore_errors=True)
        n = MAP_PX // 256
        for z in range(self.MAXZ, 1, -1):
            k = (n + (1 << z) - 1) >> z
            for tx in range(k):
                for ty in range(k):
                    self.pyr(master, z, tx, ty, owned)


if __name__ == "__main__":
    import sys
    from PIL import Image
    ts = TileSource()
    key = sys.argv[1]
    owned = int(sys.argv[2], 16)
    inf = ts.info()[key[:3]][key[4:]]
    n, rows = inf["n"], inf["rows"]
    W = Image.new("RGBA", (n * 256, rows * 256))
    for c in ts.idx[key]:
        x, y = map(int, c.split("_"))
        W.paste(Image.open(io.BytesIO(ts.png(key, c, owned))), (x * 256, (rows - 1 - y) * 256))
    W.convert("RGB").resize((1024, 1024 * rows // n)).save(sys.argv[3])
