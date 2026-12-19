"""Lost runes (bloodstain) + partner deaths, derived from live HP/position/runes (no extra memory reads).

The game drops the bloodstain where you died, or at the ledge before a deadly fall; runes held at death are in it.
Picking them up = runes jump by about that amount near the spot. Dying again before that = the old stain is gone.
"""
import json, math, os
from collections import deque

FALL = 12.0  # metres: height loss within the last seconds that counts as a deadly fall


class Deaths:
    def __init__(self, path=None):
        self.path = path
        self.data = {"stain": None, "partners": {}}
        if path and os.path.exists(path):
            try:
                self.data.update(json.load(open(path)))
            except ValueError:
                pass
        self.hist, self.alive = {}, {}
        self.runes = self.prev_runes = None
        self.who = None  # character name: a stain belongs to one character

    def _save(self):
        if self.path:
            tmp = self.path + ".tmp"  # temp file + replace: a crash mid-write must not wipe the stain
            with open(tmp, "w") as f:
                json.dump(self.data, f)
            os.replace(tmp, self.path)

    @staticmethod
    def _spot(hist):
        """Death spot, or the ledge where a deadly fall began (start of the continuous descent)."""
        i = len(hist) - 1
        while i > 0 and hist[i - 1][1] == hist[-1][1] and hist[i - 1][4] > hist[i][4] + 0.3:
            i -= 1
        return hist[i] if hist[i][4] - hist[-1][4] > FALL else hist[-1]

    def update(self, players, runes, now, who=None):
        if who:
            self.who = who
        mine = next((p for p in players or [] if p["me"] and p.get("hp")), None)
        if runes is not None and mine and mine["hp"][0] > 0:
            self.runes = runes  # runes held while alive = what the stain will contain
        changed = False
        me = None
        for p in players or []:
            key = "__me__" if p["me"] else p["name"]
            hp = p.get("hp")
            if not hp:
                continue
            alive = hp[0] > 0
            hist = self.hist.setdefault(key, deque(maxlen=80))  # ~8 s at 10 Hz
            if alive:
                hist.append((now, p["m"], p["x"], p["y"], p["h"]))
                if p["me"]:
                    me = p
            elif self.alive.get(key, True) and hist:  # just died
                _, m, x, y, h = self._spot(hist)
                if p["me"]:
                    held = self.runes or 0
                    self.data["stain"] = {"m": m, "x": x, "y": y, "h": h, "runes": held, "t": now,
                                          "who": self.who} if held else None
                else:
                    self.data["partners"][p["name"]] = {"m": m, "x": x, "y": y, "h": h, "t": now}
                hist.clear()
                changed = True
            self.alive[key] = alive
        st = self.data["stain"]
        if st and me and runes is not None and self.prev_runes is not None and st.get("who") in (None, self.who):
            gained = runes - self.prev_runes
            # the stain position is a guess (fall ledge, last safe spot), the amount is exact: the game hands back
            # exactly the lost runes. Exact amount anywhere, or most of it (pickup + a kill in the same tick) nearby.
            exact = abs(gained - st["runes"]) <= max(1, st["runes"] * 0.005)
            near = me["m"] == st["m"] and math.hypot(me["x"] - st["x"], me["y"] - st["y"]) < 120
            if exact or (near and gained >= max(1, st["runes"] * 0.9)):
                self.data["stain"] = None
                changed = True
        if runes is not None and (me or not players):
            self.prev_runes = runes
        for n, d in list(self.data["partners"].items()):
            if now - d["t"] > 600:
                del self.data["partners"][n]
                changed = True
        if changed:
            self._save()
        return self.data

    def clear_stain(self):
        self.data["stain"] = None
        self._save()


if __name__ == "__main__":  # self-check
    D = Deaths()
    me = lambda hp, x, h=10: {"me": True, "name": "A", "hp": [hp, 100], "m": "M00", "x": x, "y": 0, "h": h}
    pa = lambda hp: {"me": False, "name": "B", "hp": [hp, 100], "m": "M00", "x": 5, "y": 5, "h": 0}
    for i in range(10):
        D.update([me(100, i), pa(100)], 5000, i)
    D.update([me(0, 10), pa(0)], 0, 11)  # both die
    s = D.data["stain"]
    assert s and s["runes"] == 5000 and s["x"] == 9, s
    assert "B" in D.data["partners"]
    D.update([me(100, 500)], 0, 12)  # respawn far away
    D.update([me(100, 500)], 300, 13)  # killed an enemy: not a pickup
    assert D.data["stain"]
    D.update([me(100, 12)], 300, 14)
    D.update([me(100, 10)], 5300, 15)  # picked up
    assert D.data["stain"] is None
    # stain spot guessed far off, but exactly the lost amount comes back: picked up
    D3 = Deaths()
    for i in range(5):
        D3.update([me(100, i)], 4766, i)
    D3.update([me(0, 5)], 0, 6)
    D3.update([me(100, 900)], 0, 7)
    D3.update([me(100, 900)], 4766, 8)
    assert D3.data["stain"] is None, D3.data
    # deadly fall: stain on the ledge, not in the pit
    D2 = Deaths()
    for i, h in enumerate([50, 50, 50, 40, 20, 5]):
        D2.update([me(100, i, h)], 100, i)
    D2.update([me(0, 6, 0)], 0, 7)
    assert D2.data["stain"]["h"] == 50 and D2.data["stain"]["x"] == 2, D2.data["stain"]
    print("deaths ok")
