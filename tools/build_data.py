"""Build web/data/markers.json from the own game install (read-only).

Markers: graces, map points, place names, item pickups (MSB treasures), bosses.
Coordinates are master-map pixels (10496 x 10496, north up), master M00/M01/M10/M11.
"""
import json, os, struct, sys
import archive as A
import gamedata as G

OFFSET_X, OFFSET_Y = -7168, 16640


# ---- coordinates -----------------------------------------------------------

INV = {}


def legacy_conv():
    rows = {}
    for rid, b in G.param_rows("WorldMapLegacyConvParam"):
        sa, sx, sz = b[4], b[5], b[6]
        src = struct.unpack_from("<3f", b, 8)
        da, dx, dz = b[0x14], b[0x15], b[0x16]
        dst = struct.unpack_from("<3f", b, 0x18)
        base = b[0x24] & 1
        rows.setdefault((sa, sx, sz), []).append((da, dx, dz, src, dst, base))
        # inverse direction for maps that only appear as a target (m10_01, m12_08/09, m19 ...)
        INV.setdefault((da, dx, dz), []).append((sa, sx, sz, dst, src, base))
    for k, v in rows.items():
        v.sort(key=lambda r: (r[0] not in (60, 61), not r[5], r[3] == (0, 0, 0), r[4] == (0, 0, 0)))
    return rows


CONV = None


def place(aa, bb, cc, x, y, z, tier=0, depth=0):
    """-> (master, px, py, height) or None"""
    global CONV
    if CONV is None:
        CONV = legacy_conv()
    if aa in (60, 61):
        size = 256 * 2 ** tier
        px = bb * size + size / 2 + x + OFFSET_X
        py = OFFSET_Y - (cc * size + size / 2 + z)
        return ("M00" if aa == 60 else "M10", round(px, 1), round(py, 1), round(y, 1))
    if depth > 4:
        return None
    rows = CONV.get((aa, bb, cc)) or CONV.get((aa, bb, 0)) or INV.get((aa, bb, cc)) or INV.get((aa, bb, 0))
    if not rows:
        return None
    r = None
    for da, dx, dz, src, dst, _ in rows:
        r = place(da, dx, dz, x - src[0] + dst[0], y - src[1] + dst[1], z - src[2] + dst[2], 0, depth + 1)
        if r:
            break
    if r and depth == 0 and aa == 12:  # every m12 map (Siofra, Ainsel, Deeproot, Mohgwyn ...) is the underground map
        r = ("M01",) + r[1:]
    return r


# caves, catacombs, tunnels, hero's graves, divine towers, sewers (+ DLC 40-43): own floor-plan map instead of the
# world map (the game has no map for them and their contents would sit on the surface above)
DUNGEON_AA = {30, 31, 32, 34, 35, 39, 40, 41, 42, 43}


def where(aa, bb, cc, x, y, z, tier=0):
    """{m, x, y, h}: dungeons in their own frame (map id key, 1 px = 1 m, north up), the rest on the master maps."""
    if aa in DUNGEON_AA:
        return {"m": "m%02d_%02d_%02d" % (aa, bb, cc), "x": round(x, 1), "y": round(-z, 1), "h": round(y, 1)}
    pos = place(aa, bb, cc, x, y, z, tier)
    return pos and {"m": pos[0], "x": pos[1], "y": pos[2], "h": pos[3]}


def parse_mapid(s):
    p = s[1:].split("_")
    return [int(v) for v in p]


# ---- texts ------------------------------------------------------------------

T = None


def text(fmg, i):
    return T.get(fmg, {}).get(i)


CATS = {1: "GoodsName", 2: "WeaponName", 3: "ProtectorName", 4: "AccessoryName", 5: "GemName"}


ICON_OFF = {"EquipParamWeapon": 0xBE, "EquipParamProtector": 0xA6, "EquipParamAccessory": 0x26,
            "EquipParamGoods": 0x30}
CAT_PARAM = {1: "EquipParamGoods", 2: "EquipParamWeapon", 3: "EquipParamProtector", 4: "EquipParamAccessory"}
ICONS = {}


def icon_table(param):
    if param not in ICONS:
        off = ICON_OFF[param]
        ICONS[param] = {rid: struct.unpack_from("<H", b, off)[0] for rid, b in G.param_rows(param)}
    return ICONS[param]


def item_icon(cat, iid):
    pn = CAT_PARAM.get(cat)
    if not pn:
        return None
    t = icon_table(pn)
    return t.get(iid) or (t.get(iid - iid % 100) if cat == 2 else None)


def item_name(cat, iid):
    fmg = CATS.get(cat)
    if not fmg:
        return None
    n = text(fmg, iid)
    if n is None and cat == 2:
        n = text(fmg, iid - iid % 100)
    return n


# ---- markers ----------------------------------------------------------------

def graces():
    out = []
    # region heading of the in-game grace list ("Stormhill", "Liurnia of the Lakes" ...): sub category @0x14
    sub = {rid: text("GR_MenuText", struct.unpack_from("<i", b, 4)[0]) for rid, b in G.param_rows("BonfireWarpSubCategoryParam")}
    for rid, b in G.param_rows("BonfireWarpParam"):
        flag = struct.unpack_from("<I", b, 4)[0]
        if rid <= 0 or not flag:
            continue
        aa, bb, cc = b[0x20], b[0x21], b[0x22]
        x, y, z = struct.unpack_from("<3f", b, 0x24)
        pos = where(aa, bb, cc, x, y, z)
        if not pos:
            continue
        tid = struct.unpack_from("<i", b, 0x30)[0]
        out.append({"t": "grace", "id": rid, "flag": flag, "name": text("PlaceName", tid) or "Site of Grace", **pos,
                    "entity": struct.unpack_from("<I", b, 8)[0], "region": sub.get(struct.unpack_from("<i", b, 0x14)[0])})
    return out


def map_points():
    out = []
    for rid, b in G.param_rows("WorldMapPointParam"):
        flag = struct.unpack_from("<I", b, 4)[0]
        icon = struct.unpack_from("<H", b, 0x0C)[0]
        area_icon = b[0x10] & 1
        aa, bb, cc = b[0x20], b[0x21], b[0x22]
        x, y, z = struct.unpack_from("<3f", b, 0x24)
        pos = where(aa, bb, cc, x, y, z)
        if not pos:
            continue
        name = None
        for k in range(8):
            tid = struct.unpack_from("<i", b, 0x30 + 12 * k)[0]
            if tid > 0:
                name = text("PlaceName", tid)
                if name:
                    break
        out.append({"t": "region" if area_icon else "poi", "id": rid, "flag": flag, "icon": icon,
                    "name": name, **pos})
    return out


def place_names():
    out = []
    for rid, b in G.param_rows("WorldMapPlaceNameParam"):
        tid = struct.unpack_from("<i", b, 8)[0]
        aa, bb, cc = b[0x10], b[0x11], b[0x12]
        x, y, z = struct.unpack_from("<3f", b, 0x14)
        pos = where(aa, bb, cc, x, y, z)
        name = text("PlaceName", tid)
        if pos and name:
            out.append({"t": "label", "id": rid, "piece": struct.unpack_from("<i", b, 4)[0], "name": name, **pos})
    return out


def map_list():
    """Every /map/mapstudio/*.msb.dcx that exists, found by name hash."""
    known = set()
    for a in A.archives():
        known.update(a.files)
    found = []
    for aa in list(range(10, 60)) + [60, 61]:
        tiers = (0, 1, 2) if aa in (60, 61) else (0,)
        for bb in range(100):
            for cc in range(100):
                for dd in tiers:
                    name = "m%02d_%02d_%02d_%02d" % (aa, bb, cc, dd)
                    if A.path_hash("/map/mapstudio/%s.msb.dcx" % name) in known:
                        found.append(name)
    return found


def msb_lists(d):
    assert d[:4] == b"MSB ", d[:4]
    p = struct.unpack_from("<i", d, 8)[0]
    lists = {}
    while p:
        cnt = struct.unpack_from("<i", d, p + 4)[0]
        noff = struct.unpack_from("<q", d, p + 8)[0]
        e = noff
        while d[e:e + 2] != b"\0\0":
            e += 2
        name = d[noff:e].decode("utf-16-le")
        offs = list(struct.unpack_from("<%dq" % (cnt - 1), d, p + 0x10))
        nxt = struct.unpack_from("<q", d, p + 0x10 + 8 * (cnt - 1))[0]
        lists[name] = offs
        p = nxt
    return lists


ENEMY = {}  # entity id -> NpcParam id, from every MSB enemy part (filled by items())
NPC_NAME = 0x0C  # NpcParam.nameId (0x08 is something else: never a name). 0 for bosses: their name comes via EMEVD
NPCS = []  # named characters placed in the maps (merchants, quest NPCs, services ...), filled by items()


NPC_ROWS = {}


def items(maps):
    NPC_ROWS.update(G.param_rows("NpcParam"))
    lots = {rid: b for rid, b in G.param_rows("ItemLotParam_map")}
    best = {}
    for mp in maps:
        aa, bb, cc, dd = parse_mapid(mp)
        raw = A.read("/map/mapstudio/%s.msb.dcx" % mp)
        if raw is None:
            continue
        d = A.dcx(raw)
        try:
            L = msb_lists(d)
        except Exception as e:
            print("msb fail", mp, e, file=sys.stderr)
            continue
        parts = L.get("PARTS_PARAM_ST", [])
        for po in parts:
            if struct.unpack_from("<i", d, po + 0x0C)[0] == 2:  # Enemy part: entity id @0x260, NpcParam id @0x2AC
                eid = struct.unpack_from("<I", d, po + 0x260)[0]
                nid = struct.unpack_from("<i", d, po + 0x2AC)[0]
                if eid:
                    ENEMY.setdefault(eid, nid)
                r = NPC_ROWS.get(nid)
                tid = struct.unpack_from("<i", r, NPC_NAME)[0] if r else 0
                if 100000 <= tid < 200000 and text("NpcName", tid):  # 1xxxxx = named characters, 18xxxx merchants
                    x, y, z = struct.unpack_from("<3f", d, po + 0x20)
                    pos = where(aa, bb, cc, x, y, z, dd if aa in (60, 61) else 0)
                    if pos:
                        NPCS.append({"t": "npc", "name": text("NpcName", tid), "nameId": tid, "entity": eid, "npc": nid,
                                     "role": "merchant" if tid // 10000 == 18 else "service" if tid // 10000 == 16 else "npc",
                                     **pos})
        for off in L.get("EVENT_PARAM_ST", []):
            if struct.unpack_from("<i", d, off + 0x0C)[0] != 4:  # Treasure
                continue
            td = off + struct.unpack_from("<q", d, off + 0x20)[0]
            idx = struct.unpack_from("<i", d, td + 0x08)[0]
            lot = struct.unpack_from("<i", d, td + 0x10)[0]
            if lot <= 0 or lot not in lots or not (0 <= idx < len(parts)):
                continue
            x, y, z = struct.unpack_from("<3f", d, parts[idx] + 0x20)
            tier = dd if aa in (60, 61) else 0
            if lot in best and best[lot][0] <= tier:
                continue
            best[lot] = (tier, aa, bb, cc, x, y, z)
    out = []
    for lot, (tier, aa, bb, cc, x, y, z) in best.items():
        b = lots[lot]
        flag = struct.unpack_from("<I", b, 0x80)[0]
        names, ids = [], []
        for s in range(8):
            iid = struct.unpack_from("<i", b, 4 * s)[0]
            cat = struct.unpack_from("<i", b, 0x20 + 4 * s)[0]
            num = b[0x8A + s]
            if iid > 0 and cat > 0:
                n = item_name(cat, iid)
                if n:
                    names.append(n + (" x%d" % num if num > 1 else ""))
                    ids.append([cat, iid])
        # follow-up rows (lot+1...) without own position belong to the same pickup
        nxt = lot + 1
        while nxt in lots and nxt not in best:
            b2 = lots[nxt]
            for s in range(8):
                iid = struct.unpack_from("<i", b2, 4 * s)[0]
                cat = struct.unpack_from("<i", b2, 0x20 + 4 * s)[0]
                if iid > 0 and cat > 0:
                    n = item_name(cat, iid)
                    if n:
                        names.append(n)
                        ids.append([cat, iid])
            nxt += 1
            if nxt - lot > 8:
                break
        pos = where(aa, bb, cc, x, y, z, tier)
        if not pos or not names:
            continue
        cat = struct.unpack_from("<i", b, 0x20)[0]
        icon = item_icon(cat, struct.unpack_from("<i", b, 0)[0])
        out.append({"t": "item", "id": lot, "flag": flag, "name": ", ".join(names), "cat": cat, "icon": icon,
                    "ids": ids, **pos})
    return out


def bosses():
    npc = {k: v for k, v in T.get("NpcName", {}).items() if k >= 900000000 and "dummy" not in v.lower()}
    out = []
    emevd_cache = {}
    for rid, b in G.param_rows("GameAreaParam"):
        flag = struct.unpack_from("<I", b, 0x44)[0]  # defeatBossFlagId (== boss entity id)
        x, y, z = struct.unpack_from("<3f", b, 0x48)
        aa, bb, cc = b[0x54], b[0x55], b[0x56]
        if not flag or (x == 0 and z == 0):
            continue
        pos = where(aa, bb, cc, x, y, z)
        if not pos:
            continue
        key = "m%02d_%02d_%02d_00" % (aa, bb, cc)
        if key not in emevd_cache:
            raw = A.read("/event/%s.emevd.dcx" % key)
            emevd_cache[key] = A.dcx(raw) if raw else b""
        ev = emevd_cache[key]
        # DisplayBossHealthBar(entity, slot, nameId): the name id sits next to the entity id in the args
        name = None
        needle = struct.pack("<I", rid)
        i = ev.find(needle)
        while i >= 0 and not name:
            for o in (4, 8, -4, -8, 12, -12, 16, -16, 20, -20, 24, -24):
                if 0 <= i + o <= len(ev) - 4:
                    v = struct.unpack_from("<i", ev, i + o)[0]
                    if v in npc:
                        name = npc[v]
                        break
            i = ev.find(needle, i + 1)
        out.append({"t": "boss", "id": rid, "flag": flag, "name": name, **pos})
    return out


# NpcParam offsets (Paramdex ER NpcParam.xml, checked: Margit 2521 x 1.656 = 4175 HP)
NPC_HP, NPC_CUT = 0x24, 0x1A4  # hp u32; 8 x f32 damage cut: neutral, slash, blow, thrust, magic, fire, thunder, dark
NPC_RES = (0x108, 0x10A, 0x10C, 0x10E, 0x1E0, 0x126, 0x128)  # u16 poison, rot, bleed, death, frost, sleep, madness
NPC_SP = 0x44  # spEffectID0..7: the 7000-7999 one is the area scaling (maxHpRate @0x10)


def boss_stats(data):
    """Per boss: NpcParam id from the MSB enemy part with the boss entity id, HP incl. area scaling, runes,
    damage cut rates, status resistances, a level hint from the scaling tier."""
    npc = dict(G.param_rows("NpcParam"))
    sp = dict(G.param_rows("SpEffectParam"))
    ga = dict(G.param_rows("GameAreaParam"))
    names = T.get("NpcName", {})
    data["bossNpc"] = {}  # every NpcParam of a boss fight (main + helpers like Godskins of the Spiritcaller fight)

    def stats(nid):
        r = npc[nid]
        tid = struct.unpack_from("<i", r, NPC_NAME)[0]
        st = {"name": names.get(tid) if tid > 0 else None}
        if nid >= 100000000:  # human NPC (invader-like): stats come from equipment, HP/cut values are meaningless
            st["human"] = True
            return st
        rate = 1.0
        for k in range(8):
            e = struct.unpack_from("<i", r, NPC_SP + 4 * k)[0]
            if 7000 <= e < 8000 and e in sp:
                rate = struct.unpack_from("<f", sp[e], 0x10)[0]
        st.update(hp=round(struct.unpack_from("<I", r, NPC_HP)[0] * rate),
                  cut=[round(v, 2) for v in struct.unpack_from("<8f", r, NPC_CUT)],
                  res=[struct.unpack_from("<H", r, o)[0] for o in NPC_RES], tier=round(rate, 3))
        return st

    for bo in data["bosses"]:
        bo["runes"] = struct.unpack_from("<I", ga[bo["id"]], 4)[0]
        for k in range(1, 4):
            hid = ENEMY.get(bo["flag"] + k)
            if hid in npc:
                data["bossNpc"][str(hid)] = stats(hid)
        nid = ENEMY.get(bo["flag"])
        if nid not in npc:
            continue
        st = stats(nid)
        data["bossNpc"][str(nid)] = st
        bo["npc"] = nid
        if not bo["name"]:
            bo["name"] = st["name"]
        for k in ("human", "hp", "cut", "res", "tier"):
            if k in st:
                bo[k] = st[k]

def dungeons(data, maps, OUT):
    """Per dungeon: floor plan from its navmesh (the walkable surface) -> data/dun_<key>.json, plus name and where
    its entrance is on the world map (the map point with the same name, else the projected middle)."""
    import hkt
    entrance = {p["name"]: p for p in data["points"] if p["name"] and p["m"][0] == "M"}
    out = []
    for mp in sorted(m for m in maps if int(m[1:3]) in DUNGEON_AA):
        aa, bb, cc, _ = parse_mapid(mp)
        raw = A.read("/map/m%02d/%s/%s.nvmhktbnd.dcx" % (aa, mp, mp))
        if raw is None:
            continue
        V, F = [], []
        for _, blob in A.bnd4_entries(A.dcx(raw)):
            try:
                mesh = hkt.navmesh(blob)
            except Exception as e:  # odd entry (cost/clearance-only meshes): skip, keep the rest
                print("navmesh skip", mp, e, file=sys.stderr)
                continue
            if mesh:
                base = len(V)
                V += [(round(x, 1), round(-z, 1), round(y, 1)) for x, y, z in mesh[0]]
                F += [[base + i for i in f] for f in mesh[1]]
        if not F:
            continue
        F.sort(key=lambda f: sum(V[i][2] for i in f) / len(f))  # low floors first, upper floors drawn on top
        xs, ys, hs = [v[0] for v in V], [v[1] for v in V], [v[2] for v in V]
        key = mp[:9]
        name = text("PlaceName", aa * 10000 + bb * 100 + cc) or text("PlaceName", aa * 1000 + bb * 10) or key
        e = entrance.get(name)
        if e:
            ow = (e["m"], e["x"], e["y"])
        else:
            ow = place(aa, bb, cc, (min(xs) + max(xs)) / 2, sum(hs) / len(hs), -(min(ys) + max(ys)) / 2)
        json.dump({"v": [c for v in V for c in v], "f": F},
                  open(os.path.join(OUT, "dun_%s.json" % key), "w"), separators=(",", ":"))
        out.append({"key": key, "name": name, "b": [min(xs), min(ys), max(xs), max(ys)],
                    "ow": list(ow[:3]) if ow else None})
    return out


def main(OUT, lang):
    global T
    T = G.fmg_texts(lang)
    os.makedirs(OUT, exist_ok=True)
    maps = map_list()
    print("maps", len(maps))
    data = {"graces": graces(), "points": map_points(), "labels": place_names(), "bosses": bosses(),
            "items": items(maps)}
    boss_stats(data)
    data["dungeons"] = dungeons(data, maps, OUT)
    # one marker per character and spot (low-detail tiles repeat the same placement)
    seen, data["npcs"] = set(), []
    for n in NPCS:
        k = (n["nameId"], n["m"], round(n["x"] / 3), round(n["y"] / 3))
        if k not in seen:
            seen.add(k)
            data["npcs"].append(n)
    data["npcNames"] = {str(nid): text("NpcName", struct.unpack_from("<i", r, NPC_NAME)[0])  # live enemy tooltips
                        for nid, r in NPC_ROWS.items() if 0 < struct.unpack_from("<i", r, NPC_NAME)[0] < 900000000
                        and text("NpcName", struct.unpack_from("<i", r, NPC_NAME)[0])}
    # unnamed bosses: name after nearest grace
    for bo in data["bosses"]:
        if not bo["name"]:
            near = min((g for g in data["graces"] if g["m"] == bo["m"]),
                       key=lambda g: (g["x"] - bo["x"]) ** 2 + (g["y"] - bo["y"]) ** 2, default=None)
            bo["name"] = "Boss near " + near["name"] if near else "Boss"
    for k, v in data.items():
        print(k, len(v))
    json.dump(data, open(os.path.join(OUT, "markers.json"), "w", encoding="utf-8"), ensure_ascii=False)
    # texts the live view needs: equipment names
    keep = {}
    ICON_OFF["EquipParamGem"] = 0x0
    goods_type = {rid: b[0x3E] for rid, b in G.param_rows("EquipParamGoods")}  # 0 tool, 1 key, 2 material ...
    for fmg, pn in (("WeaponName", "EquipParamWeapon"), ("ProtectorName", "EquipParamProtector"),
                    ("AccessoryName", "EquipParamAccessory"), ("GoodsName", "EquipParamGoods"),
                    ("GemName", "EquipParamGem")):
        icons = icon_table(pn)
        keep[fmg] = {str(i): [s, icons.get(i)] + ([goods_type.get(i, 0)] if fmg == "GoodsName" else [])
                     for i, s in T.get(fmg, {}).items() if "dummy" not in s.lower() and "[ERROR]" not in s}
    json.dump(keep, open(os.path.join(OUT, "names.json"), "w", encoding="utf-8"), ensure_ascii=False)
    # map fragments: master -> {bit: openEventFlagId}
    import tiles
    pieces = {m: {str(bit): v[0] for bit, v in r.items()} for m, r in tiles.piece_rects().items()}
    dlc = any(mp.startswith("m61") for mp in maps)
    json.dump({"pieces": pieces, "dlc": dlc}, open(os.path.join(OUT, "meta.json"), "w"))


if __name__ == "__main__":
    import gamepath
    A.set_game(gamepath.find())
    main(sys.argv[1], gamepath.language(A.GAME))
