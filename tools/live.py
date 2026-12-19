"""Live state of the running game: players (incl. co-op partners), stats, equipment, event flags.

Read-only (ReadProcessMemory). Pointers found by AOB scan; offsets from eldenring-practice-tool /
fromsoftware-rs, verified on the 2026-10 exe.
"""
import math, struct, threading, time
import mem

AOBS = {
    "WorldChrMan": "48 8B 05 ?? ?? ?? ?? 48 85 C0 74 0F 48 39 88",
    "GameDataMan": "48 8B 05 ?? ?? ?? ?? 48 85 C0 74 05 48 8B 40 58 C3 C3",
    "EventFlagMan": "48 8B 3D ?? ?? ?? ?? 48 85 FF ?? ?? 32 C0 E9",
}
# WorldChrMan
WCM_PLAYER_SET_CAP, WCM_PLAYER_SET = 0x10EF0, 0x10EF8
WCM_MAIN_PLAYER = 0x1E508
# ChrIns / PlayerIns
CHR_BLOCK = 0x30
CHR_MODULES = 0x190
CHR_NPCPARAM, CHR_ENTITY = 0x60, 0x1E8  # verified on Fire Giant / Borealis / Night's Cavalry
MOD_DATA, MOD_PHYS = 0x0, 0x68
PHYS_ORIENT, PHYS_POS = 0x50, 0x70
DATA_HP = 0x138
PLAYER_GAMEDATA = 0x580
PLAYER_LOCAL_POS, PLAYER_MAPID = 0x6C0, 0x6D0
# PlayerGameData
PG_HP, PG_FP, PG_ST = 0x10, 0x1C, 0x2C
PG_ATTRS, PG_LEVEL, PG_RUNES, PG_RUNEMEM = 0x3C, 0x68, 0x6C, 0x70
PG_NAME = 0x9C
PG_SCADU, PG_ASH = 0xFC, 0xFD
PG_EQUIP = 0x398  # ChrAsm equipment param ids, 22 slots x u32
PG_ARMSTYLE, PG_SLOT_L, PG_SLOT_R = 0x328, 0x32C, 0x330
# inventory: array of 24-byte entries {u32 gaitem handle, u32 item id (category in top nibble), u32 count, ...}
PG_INV, PG_INV_CAP = 0xB10, 0xA80
SLOTS = ["L1", "R1", "L2", "R2", "L3", "R3", "Arrow1", "Bolt1", "Arrow2", "Bolt2", "Arrow3", "Bolt3",
         "Head", "Chest", "Hands", "Legs", "_", "Talisman1", "Talisman2", "Talisman3", "Talisman4", "_"]
ATTRS = ["Vigor", "Mind", "Endurance", "Strength", "Dexterity", "Intelligence", "Faith", "Arcane"]


_eac = [0, False]


def eac_running():
    """Easy Anti-Cheat active = vanilla online game: never touch the process then (ban safety)."""
    import subprocess
    if time.time() - _eac[0] > 10:
        st = False
        for svc in ("EasyAntiCheat_EOS", "EasyAntiCheat"):
            r = subprocess.run(["sc", "query", svc], capture_output=True, text=True, creationflags=0x08000000)
            st = st or "RUNNING" in r.stdout
        _eac[:] = [time.time(), st]
    return _eac[1]


def decode_map(v):
    return [(v >> 24) & 0xFF, (v >> 16) & 0xFF, (v >> 8) & 0xFF, v & 0xFF]


class Live:
    def __init__(self):
        self.p = None
        self.reason = "noproc"
        self.ptrs = {}
        self.flag_index = None  # group -> ('pool', offset) | ('ext', addr)
        self.flag_size = None
        self.lock = threading.Lock()

    # ---- attach -----------------------------------------------------------
    def attach(self):
        if self.p and self.p.alive():
            return True
        self.p, self.flag_index = None, None
        self.reason = "noproc"
        pid = mem.find_pid()
        if not pid:
            return False
        if eac_running():
            self.reason = "eac"
            return False
        try:
            p = mem.Proc(pid)
        except OSError:  # game runs elevated or is protected
            self.reason = "access"
            return False
        img = p.image()
        ptrs = {}
        for k, pat in AOBS.items():
            hits = mem.aob(img, pat)
            if hits:
                ptrs[k] = mem.rip_target(img, p.base, hits[0])
        if len(ptrs) != len(AOBS):
            p.close()
            self.reason = "version"  # still starting up, or a patch moved the code
            return False
        self.p, self.ptrs = p, ptrs
        return True

    # ---- event flags ------------------------------------------------------
    def _build_flag_index(self):
        p = self.p
        vmf = p.ptr(self.ptrs["EventFlagMan"])
        if not vmf:
            return False
        head = p.ptr(vmf + 0x38)
        size = p.u32(vmf + 0x40)
        if not head:
            return False
        idx = {}
        stack, node = [], p.ptr(head + 8)
        guard = 0
        while (stack or node) and guard < 200000:  # in-order walk of the MSVC red-black tree
            guard += 1
            while node and node != head:
                raw = p.read(node, 0x38)
                if not raw or raw[0x19]:
                    break
                stack.append((node, raw))
                node = struct.unpack_from("<Q", raw, 0)[0]
            if not stack:
                break
            n, raw = stack.pop()
            key = struct.unpack_from("<I", raw, 0x20)[0]
            mode = struct.unpack_from("<I", raw, 0x28)[0]
            if mode == 1:
                idx[key] = ("pool", struct.unpack_from("<I", raw, 0x30)[0] * 125)
            elif mode == 2:
                idx[key] = ("ext", struct.unpack_from("<Q", raw, 0x30)[0])
            node = struct.unpack_from("<Q", raw, 0x10)[0]
        self.flag_index, self.flag_size = idx, size
        self.vmf = vmf
        return True

    def read_flags(self, flag_ids):
        """{flag: 0/1} for the given ids (unknown groups -> missing)."""
        p = self.p
        vmf = p.ptr(self.ptrs["EventFlagMan"])
        if not vmf:
            return {}
        if self.flag_index is None or vmf != getattr(self, "vmf", None) or p.u32(vmf + 0x40) != self.flag_size:
            if not self._build_flag_index():
                return {}
        pool_ptr = p.ptr(vmf + 0x28)
        count = p.u32(vmf + 0x24) or 0
        pool = p.read(pool_ptr, count * 125) if pool_ptr and count else None
        ext_cache = {}
        out = {}
        for f in flag_ids:
            g, i = divmod(f, 1000)
            loc = self.flag_index.get(g)
            if not loc:
                continue
            if loc[0] == "pool":
                if not pool:
                    continue
                b = pool[loc[1] + (i >> 3)]
            else:
                blk = ext_cache.get(loc[1])
                if blk is None:
                    blk = ext_cache[loc[1]] = p.read(loc[1], 125) or b"\0" * 125
                b = blk[i >> 3]
            out[f] = (b >> (7 - (i & 7))) & 1
        return out

    # ---- characters -------------------------------------------------------
    def _phys(self, chr_ins):
        p = self.p
        mods = p.ptr(chr_ins + CHR_MODULES)
        ph = p.ptr(mods + MOD_PHYS) if mods else None
        if not ph:
            return None, None
        pos = p.read(ph + PHYS_POS, 12)
        q = p.read(ph + PHYS_ORIENT, 16)
        if not pos or not q:
            return None, None
        x, y, z, w = struct.unpack("<4f", q)
        fx, fz = 2 * (x * z + w * y), 1 - 2 * (x * x + y * y)  # forward = rotate (0,0,1)
        return struct.unpack("<3f", pos), math.atan2(-fx, -fz)  # model faces -Z (verified vs. movement)

    def _hp(self, chr_ins):
        p = self.p
        mods = p.ptr(chr_ins + CHR_MODULES)
        dm = p.ptr(mods + MOD_DATA) if mods else None
        if not dm:
            return None
        hp = p.i32(dm + DATA_HP)
        mx = p.i32(dm + DATA_HP + 0x4)
        return [hp, mx] if hp is not None else None

    def _pgd(self, pg):
        p = self.p
        name = p.wstr(pg + PG_NAME, 16)
        return {"name": name, "level": p.u32(pg + PG_LEVEL)}

    def players(self):
        """Main player + net players with positions in the main player's block frame."""
        p = self.p
        wcm = p.ptr(self.ptrs["WorldChrMan"])
        if not wcm:
            return None
        main = p.ptr(wcm + WCM_MAIN_PLAYER)
        if not main:
            return None
        mapid = p.u32(main + PLAYER_MAPID)
        local = p.read(main + PLAYER_LOCAL_POS, 12)
        mphys, mang = self._phys(main)
        if mapid in (None, 0xFFFFFFFF) or not local or not mphys:
            return None
        lx, ly, lz = struct.unpack("<3f", local)
        res = {"map": decode_map(mapid), "list": []}
        cap = p.u32(wcm + WCM_PLAYER_SET_CAP) or 0
        arr = p.ptr(wcm + WCM_PLAYER_SET)
        seen = set()
        entries = [main] + [p.ptr(arr + i * 0x10) for i in range(min(cap, 8))] if arr else [main]
        for chr_ins in entries:
            if not chr_ins or chr_ins in seen:
                continue
            seen.add(chr_ins)
            pg = p.ptr(chr_ins + PLAYER_GAMEDATA)
            if not pg:
                continue
            info = self._pgd(pg)
            if not info["name"]:
                continue
            phys, ang = self._phys(chr_ins)
            if not phys:
                continue
            # physics positions share one havok frame; express them in the main player's block frame
            x = lx + (phys[0] - mphys[0])
            y = ly + (phys[1] - mphys[1])
            z = lz + (phys[2] - mphys[2])
            info.update({"local": [x, y, z], "angle": ang, "hp": self._hp(chr_ins), "me": chr_ins == main})
            if chr_ins != main:  # what the game syncs about the partner: attributes + visible equipment
                a, e = p.read(pg + PG_ATTRS, 32), p.read(pg + PG_EQUIP, 88)
                if a and e:
                    info["attrs"] = dict(zip(ATTRS, struct.unpack("<8I", a)))
                    info["equip"] = {SLOTS[i]: v for i, v in enumerate(struct.unpack("<22i", e)) if SLOTS[i] != "_"}
            res["list"].append(info)
        return res

    def chr_sets(self):
        """(cap, array) of every ChrSet in WorldChrMan: found by shape (u32 count, pointer to 16-byte entries
        whose first entry is a live ChrIns), so it survives small layout shifts."""
        p = self.p
        wcm = p.ptr(self.ptrs["WorldChrMan"])
        blk = p.read(wcm, 0x1E600) if wcm else None
        out = []
        if not blk:
            return out
        for o in range(0, len(blk) - 16, 8):
            cap, arr = struct.unpack_from("<IQ", blk, o)[0], struct.unpack_from("<Q", blk, o + 8)[0]
            if not (1 <= cap <= 3000 and 0x10000 < arr < 0x7FFFFFFFFFFF):
                continue
            raw = p.read(arr, min(cap, 8) * 0x10)
            if not raw:
                continue
            for i in range(len(raw) // 0x10):
                c = struct.unpack_from("<Q", raw, i * 0x10)[0]
                vt = p.ptr(c) if c > 0x10000 else None
                if vt and p.base <= vt < p.base + 0x8000000 and p.ptr(c + CHR_MODULES):
                    out.append((cap, arr))
                    break
        return out

    @staticmethod
    def _area(blk):
        """Map block -> comparable area: the open world (m60/m61 tiles) is one area, everything else its own block.
        None for 0xFFFFFFFF / garbage (non-character entries the shape scan can pick up)."""
        if blk in (None, 0xFFFFFFFF):
            return None
        aa, bb = blk >> 24, (blk >> 16) & 0xFF
        if aa in (60, 61):
            return aa
        return (aa, bb, (blk >> 8) & 0xFF) if 10 <= aa <= 59 else None

    def bosses(self, sets, wanted, near=0):
        """Loaded boss characters: {entity: {npc, hp, max, local xyz}} for entity ids in `wanted`.
        With near > 0 every other living non-player character within `near` metres is added too,
        keyed by its ChrIns address (entity ids are 0 for most common enemies)."""
        p = self.p
        wcm = p.ptr(self.ptrs["WorldChrMan"])
        main = p.ptr(wcm + WCM_MAIN_PLAYER) if wcm else None
        if not main:
            return {}
        local = p.read(main + PLAYER_LOCAL_POS, 12)
        mphys, _ = self._phys(main)
        if not local or not mphys:
            return {}
        lx, ly, lz = struct.unpack("<3f", local)
        mine = self._area(p.u32(main + CHR_BLOCK))
        cap = p.u32(wcm + WCM_PLAYER_SET_CAP) or 0
        arr = p.ptr(wcm + WCM_PLAYER_SET)
        players = {main} | ({p.ptr(arr + i * 0x10) for i in range(min(cap, 8))} if arr else set())
        out = {}
        for cap, arr in sets:
            raw = p.read(arr, min(cap, 3000) * 0x10) or b""
            for i in range(len(raw) // 0x10):
                c = struct.unpack_from("<Q", raw, i * 0x10)[0]
                if c < 0x10000 or c in players:
                    continue
                eid = p.u32(c + CHR_ENTITY)
                boss = eid in wanted
                if (not boss and not near) or (eid in out if boss else c in out):
                    continue
                # only characters of the map block you are in: a cave next to you is loaded too, and its
                # enemies would otherwise show up on the surface (verified at Gaol Cave, 2026-12-19)
                if mine is None or self._area(p.u32(c + CHR_BLOCK)) != mine:
                    continue
                phys = self._phys(c)[0]  # position first: most characters are out of range, skip their HP reads
                if not phys:
                    continue
                dx, dy, dz = phys[0] - mphys[0], phys[1] - mphys[1], phys[2] - mphys[2]
                if not boss and dx * dx + dy * dy + dz * dz > near * near:
                    continue
                hp = self._hp(c)
                if not hp or not (0 < hp[1] <= 3_000_000 and 0 <= hp[0] <= hp[1]) or (not boss and hp[0] <= 0):
                    continue
                out[eid if boss else c] = {"npc": p.i32(c + CHR_NPCPARAM), "hp": hp[0], "max": hp[1], "boss": boss,
                                           "local": [lx + dx, ly + dy, lz + dz]}
        return out

    def inventory(self):
        """[[category, item id, count], ...] category 0 weapon, 1 armor, 2 talisman, 4 goods, 8 ash of war."""
        p = self.p
        gdm = p.ptr(self.ptrs["GameDataMan"])
        pg = p.ptr(gdm + 0x8) if gdm else None
        raw = p.read(pg + PG_INV, PG_INV_CAP * 24) if pg else None
        if not raw:
            return None
        out = []
        for h, iid, n in struct.iter_unpack("<III12x", raw):
            if h in (0, 0xFFFFFFFF) or not n or (h >> 28) not in (8, 9, 0xA, 0xB, 0xC):
                continue
            out.append([iid >> 28, iid & 0xFFFFFFF, n])
        return out

    def stats(self):
        p = self.p
        gdm = p.ptr(self.ptrs["GameDataMan"])
        pg = p.ptr(gdm + 0x8) if gdm else None
        if not pg:
            return None
        raw = [p.read(pg + o, n) for o, n in ((PG_HP, 12), (PG_FP, 12), (PG_ST, 12), (PG_ATTRS, 32), (PG_EQUIP, 88))]
        if not all(raw):  # character (re)loading
            return None
        hp, fp, st = (struct.unpack("<3i", r) for r in raw[:3])
        attrs, equip = struct.unpack("<8I", raw[3]), struct.unpack("<22i", raw[4])
        return {
            "name": p.wstr(pg + PG_NAME, 16),
            "level": p.u32(pg + PG_LEVEL), "runes": p.u32(pg + PG_RUNES), "runeMemory": p.u32(pg + PG_RUNEMEM),
            "hp": [hp[0], hp[1]], "fp": [fp[0], fp[1]], "stamina": [st[0], st[1]],
            "attrs": dict(zip(ATTRS, attrs)),
            "scadu": p.u8(pg + PG_SCADU), "ash": p.u8(pg + PG_ASH),
            "equip": {SLOTS[i]: v for i, v in enumerate(equip) if SLOTS[i] != "_"},
            "armStyle": p.u32(pg + PG_ARMSTYLE),
            "slotL": p.u32(pg + PG_SLOT_L), "slotR": p.u32(pg + PG_SLOT_R),
        }


if __name__ == "__main__":
    lv = Live()
    print("attach", lv.attach())
    t = time.time()
    print(lv.read_flags([62010, 62051, 71000, 10000800, 60100]), time.time() - t)
    t = time.time()
    print(lv.read_flags([62010, 62051, 71000, 10000800, 60100]), time.time() - t)
    print(lv.players())
    s = lv.stats()
    print({k: v for k, v in s.items() if k != "equip"})
    print(s["equip"])
