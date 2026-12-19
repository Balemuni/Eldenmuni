"""Eldenmuni: live map + status window for Elden Ring (co-op aware) on the second monitor.

Reads the game read-only (files + process memory). Serves http://127.0.0.1:47811 and opens an app window.
"""
import json, math, os, socket, subprocess, sys, threading, time
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import live as L  # noqa: E402
import tiles as T  # noqa: E402
import build_data as BD  # noqa: E402
import setup as SETUP  # noqa: E402
import deaths as DEATHS  # noqa: E402
import explored as EXPLORED  # noqa: E402

WEB = os.path.join(ROOT, "web")
GEN = SETUP.GEN  # extracted from the player's own game: data/, icons/, sprites/
PORT = 47811
META = MARKERS = ALL_FLAGS = None
EX = None  # explored ground, see tools/explored.py

last_client = [time.time()]
state = {"connected": False, "players": None, "stats": None, "flags": [], "owned": {}, "t": 0, "flagsT": 0,
         "setup": {"ready": False, "step": "Starting…"}}
lock = threading.Lock()


def prepare():
    """Extract game data (first start / after a patch), then start live polling."""
    global META, MARKERS, ALL_FLAGS, TILES
    while True:
        try:
            def step(msg):
                print(msg)
                with lock:
                    state["setup"] = {"ready": False, "step": msg}
            _, info = SETUP.ensure(step)
            META = json.load(open(os.path.join(GEN, "data", "meta.json")))
            MARKERS = json.load(open(os.path.join(GEN, "data", "markers.json"), encoding="utf-8"))
            ALL_FLAGS = sorted({m["flag"] for k in MARKERS if isinstance(MARKERS[k], list) for m in MARKERS[k] if m.get("flag")}
                               | {int(f) for r in META["pieces"].values() for f in r.values()})
            TILES = T.TileSource()
            with lock:
                state["setup"] = {"ready": True, "lang": info.get("lang")}
            # below normal only once the first-start extraction is done: a busy game would starve it before
            import ctypes
            k32 = ctypes.windll.kernel32
            k32.GetCurrentProcess.restype = ctypes.c_void_p
            k32.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_uint]
            k32.SetPriorityClass(k32.GetCurrentProcess(), 0x4000)
            break
        except Exception as e:
            import traceback
            traceback.print_exc()
            msg = ("Elden Ring not found. Start the game once, or write the folder "
                   "\u2026\\ELDEN RING\\Game into gamepath.txt next to companion.py." if isinstance(e, FileNotFoundError) else
                   "Could not read the game data: %s" % e)
            with lock:
                state["setup"] = {"ready": False, "step": msg, "error": True}
            time.sleep(5)
    poll()


ENEMY_RANGE = 160  # metres: about what the game keeps active around you


def poll():
    lv = L.Live()
    global DT
    dt = DT = DEATHS.Deaths(os.path.join(ROOT, "cache", "deaths.json"))
    global EX
    EX = EXPLORED.Explored(os.path.join(ROOT, "cache", "explored.json"))
    last_flags = last_stats = last_boss = last_sets = last_save = 0
    who = None
    last_sent = None
    sets = []
    boss_ids = {b["flag"] for b in MARKERS["bosses"]}
    for b in MARKERS["bosses"]:  # multi-part bosses (Fire Giant ...): neighbour entity ids of the same fight
        boss_ids.update(b["flag"] + k for k in range(1, 4))
    runes = None
    warmed = {}
    while True:
        try:
            if not lv.attach():
                with lock:
                    state.update(connected=False, players=None, reason=lv.reason)
                time.sleep(2)
                continue
            now = time.time()
            pl = lv.players()
            players = None
            if pl:
                aa, bb, cc, dd = pl["map"]
                players = []
                for p in pl["list"]:
                    x, y, z = p["local"]
                    pos = BD.where(aa, bb, cc, x, y, z) if all(map(math.isfinite, (x, y, z))) else None
                    if pos:
                        players.append({"name": p["name"], "level": p["level"], "me": p["me"], "hp": p["hp"], **pos,
                                        "a": p["angle"], "attrs": p.get("attrs"), "equip": p.get("equip")})
            upd = {"connected": True, "players": players, "map": pl["map"] if pl else None, "t": now}
            if now - last_stats > 0.5:
                upd["stats"] = lv.stats()
                runes = upd["stats"]["runes"] if upd["stats"] else None
                who = upd["stats"]["name"] if upd["stats"] else who
                last_stats = now
            me = next((p for p in players or [] if p["me"]), None)
            if me and who:
                with lock:
                    EX.add(who, me["m"], me["x"], me["y"])
                upd["explored"] = {"who": who, "n": EX.counts(who)}
            if now - last_save > 30:
                with lock:
                    EX.save()
                last_save = now
            if players is not None and now - last_boss > 0.5:
                if now - last_sets > 10 or not sets:
                    sets, last_sets = lv.chr_sets(), now
                aa, bb, cc, _ = pl["map"]
                live_b, foes = [], []
                for eid, b in lv.bosses(sets, boss_ids, ENEMY_RANGE).items():
                    x, y, z = b["local"]
                    pos = BD.where(aa, bb, cc, x, y, z) if all(map(math.isfinite, (x, y, z))) else None
                    if pos and b["boss"]:
                        live_b.append({"id": eid, "npc": b["npc"], "hp": b["hp"], "max": b["max"], **pos})
                    elif pos:
                        foes.append({"npc": b["npc"], "hp": b["hp"], "max": b["max"], **pos})
                upd["bossesLive"], upd["enemies"] = live_b, foes
                last_boss = now
            if players is not None:
                upd["deaths"] = dt.update(players, runes, now, upd.get("stats", {}).get("name") if upd.get("stats") else None)
            if now - last_flags > 2:
                fl = lv.read_flags(ALL_FLAGS)
                owned = {}
                for m, bits in META["pieces"].items():
                    mask = 0
                    for bit, flag in bits.items():
                        if fl.get(int(flag)):
                            mask |= 1 << int(bit)
                    owned[m] = "%08x" % mask
                on, inv = [f for f, v in fl.items() if v], lv.inventory()
                upd["owned"] = owned
                if (on, inv) != last_sent:  # clients re-fetch flags/inventory only when something changed
                    last_sent = (on, inv)
                    upd.update(flags=on, flagsT=now, inventory=inv)
                for m, mask in owned.items():
                    if (m != "M10" or META["dlc"]) and warmed.get(m) != mask:
                        warmed[m] = mask
                        threading.Thread(target=TILES.warm, args=(m, int(mask, 16)), daemon=True).start()
                last_flags = now
            with lock:
                state.update(upd)
            time.sleep(0.1)
        except Exception as e:  # half-loaded data: retry; re-attach (full AOB scan) only if the game is gone
            if repr(e) != state.get("error"):  # log each distinct error once, not once a second
                print("poll:", repr(e))
            state["error"] = repr(e)
            if not (lv.p and lv.p.alive()):
                lv.p = None
                with lock:
                    state["connected"] = False
            time.sleep(1)


TILES = None
DT = None  # deaths tracker, created by poll()


def clean(o):
    """NaN/inf (garbage floats while a character loads) would make the JSON unreadable for the browser."""
    if isinstance(o, float):
        return o if math.isfinite(o) else None
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    return o


class H(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=WEB, **k)

    def translate_path(self, path):
        p = urlparse(path).path
        for d in ("/data/", "/icons/", "/sprites/"):
            if p.startswith(d):
                return os.path.join(GEN, d.strip("/"), os.path.basename(p))
        return super().translate_path(path)

    def end_headers(self):
        if not self.path.startswith(("/tile/", "/pyr/")):
            self.send_header("Cache-Control", "no-cache")  # app files may change with an update
        super().end_headers()

    def log_message(self, *a):
        pass

    def send_json(self, obj):
        b = json.dumps(clean(obj), ensure_ascii=False, allow_nan=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def send_bytes(self, data):
        if not data:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "image/webp")
        self.send_header("Cache-Control", "max-age=31536000, immutable")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        if self.server is not MAIN_SRV[0]:  # phone/tablet over the network: look, never change anything
            self.send_response(403)
            self.end_headers()
            return
        if urlparse(self.path).path == "/api/lan":
            n = min(int(self.headers.get("Content-Length") or 0), 10)
            return self.send_json(set_lan(self.rfile.read(n) == b"1"))
        if urlparse(self.path).path == "/api/stain-clear" and DT:  # "x" on the lost-runes card
            with lock:
                DT.clear_stain()
                state["deaths"] = DT.data
            return self.send_json({"ok": True})
        if urlparse(self.path).path == "/api/log":  # browser-side errors end up in companion.log
            n = min(int(self.headers.get("Content-Length") or 0), 4000)
            print("[browser]", self.rfile.read(n).decode("utf-8", "replace"))
            return self.send_json({"ok": True})
        self.send_response(404)
        self.end_headers()

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/api/state":
            last_client[0] = time.time()
            with lock:
                s = dict(state)
            since = float(self.headers.get("X-Flags-Since", "0") or 0)
            if s["flagsT"] <= since:
                s.pop("flags", None)
                s.pop("inventory", None)
            return self.send_json(s)
        if TILES is None and path.startswith(("/tile/", "/pyr/", "/api/levels")):
            return self.send_bytes(None)
        if path.startswith("/tile/"):
            # /tile/M00/L0/12_30/0001ffff.webp
            try:
                _, _, m, lv, cell, mask = path.split("/")
                data = TILES.png(m + "_" + lv, cell, int(mask.split(".")[0], 16))
            except Exception:
                data = None
            return self.send_bytes(data)
        if path.startswith("/pyr/"):
            # /pyr/M00/3/1_2/00078fff.webp
            try:
                _, _, m, z, cell, mask = path.split("/")
                tx, ty = map(int, cell.split("_"))
                data = TILES.pyr(m, int(z), tx, ty, int(mask.split(".")[0], 16))
            except Exception:
                data = None
            return self.send_bytes(data)
        if path == "/api/explored":  # ?who=&m=&from=n: cells added since n (lists only grow)
            q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
            with lock:
                cells = EX.cells(q.get("who", ""), q.get("m", ""), int(q.get("from", 0) or 0)) if EX else []
            return self.send_json(cells)
        if path == "/api/levels":
            return self.send_json(TILES.info())
        return super().do_GET()


# ---- phone / tablet: opt-in second listener on the local network (only GETs, see do_POST)
MAIN_SRV = [None]
LAN = {"srv": None, "on": False, "url": None, "error": None}
SETTINGS = os.path.join(ROOT, "cache", "settings.json")


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))  # UDP connect sends nothing: it only picks the outgoing interface
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


def set_lan(on, save=True):
    if LAN["srv"] and not on:
        LAN["srv"].shutdown()
        LAN["srv"].server_close()
        LAN["srv"] = None
    LAN.update(on=False, url=None, error=None)
    if on:
        ip = lan_ip()
        try:
            if not ip:
                raise OSError("this PC has no network connection")
            if not LAN["srv"]:
                LAN["srv"] = Server(("0.0.0.0", PORT + 2), H)
                threading.Thread(target=LAN["srv"].serve_forever, daemon=True).start()
            LAN.update(on=True, url="http://%s:%d/" % (ip, PORT + 2))
        except OSError as e:
            LAN["error"] = "Could not open the network port %d: %s" % (PORT + 2, e.strerror or e)
    if save:
        try:
            os.makedirs(os.path.dirname(SETTINGS), exist_ok=True)
            json.dump({"lan": LAN["on"]}, open(SETTINGS, "w"))
        except OSError:
            pass
    info = {k: LAN[k] for k in ("on", "url", "error")}
    with lock:
        state["lan"] = info
    return info


def open_window():
    url = "http://127.0.0.1:%d/" % PORT
    edge = next((p for p in (os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
                             os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
                             os.path.expandvars(r"%LocalAppData%\Microsoft\Edge\Application\msedge.exe"))
                 if os.path.isfile(p)), None)
    if not edge:  # no Edge: normal browser tab
        import webbrowser
        webbrowser.open(url)
        return
    prof = os.path.join(ROOT, "cache", "edge-profile")
    # second monitor if present (any monitor that is not the primary one at 0,0)
    import ctypes
    user32 = ctypes.windll.user32
    x, y, w, h = 100, 100, 1600, 1000
    mons = []

    def cb(hm, hdc, rc, lp):
        r = rc.contents
        mons.append((r.left, r.top, r.right - r.left, r.bottom - r.top))
        return 1
    import ctypes.wintypes as W
    PROC = ctypes.WINFUNCTYPE(ctypes.c_int, W.HMONITOR, W.HDC, ctypes.POINTER(W.RECT), W.LPARAM)
    user32.EnumDisplayMonitors(None, None, PROC(cb), 0)
    others = [m for m in mons if not (m[0] == 0 and m[1] == 0)]
    if others:
        x, y, w, h = others[0]
    subprocess.Popen([edge, "--app=" + url, "--user-data-dir=" + prof,
                      "--window-position=%d,%d" % (x, y), "--window-size=%d,%d" % (w, h),
                      "--no-first-run", "--disable-features=Translate"],
                     creationflags=0x08000000)


def watchdog(srv):
    # window closed -> no polling -> shut down so nothing lingers in the background
    # 5 min: a hidden/occluded window only polls about once a minute (browser timer throttling)
    while time.time() - last_client[0] < 300:
        time.sleep(5)
    srv.shutdown()


class Server(ThreadingHTTPServer):
    allow_reuse_address = False  # Windows would let a second instance share the port
    daemon_threads = True


def main():
    import ctypes
    if sys.stdout is None:  # pythonw: keep a log (started fresh once it passes 2 MB)
        os.makedirs(os.path.join(ROOT, "cache"), exist_ok=True)
        log = os.path.join(ROOT, "cache", "companion.log")
        big = os.path.isfile(log) and os.path.getsize(log) > 2_000_000
        sys.stdout = sys.stderr = open(log, "w" if big else "a", buffering=1)
    try:
        srv = Server(("127.0.0.1", PORT), H)
    except OSError:  # already running: just open another window
        if "--no-window" not in sys.argv:
            open_window()
        return
    MAIN_SRV[0] = srv
    try:
        lan = json.load(open(SETTINGS)).get("lan")
    except (OSError, ValueError):
        lan = False
    set_lan(bool(lan), save=False)
    threading.Thread(target=prepare, daemon=True).start()
    if "--no-window" not in sys.argv:
        threading.Thread(target=watchdog, args=(srv,), daemon=True).start()
        threading.Timer(0.5, open_window).start()
    print("Eldenmuni on http://127.0.0.1:%d" % PORT)
    srv.serve_forever()
    if EX:  # window closed: keep the last half minute of walking too
        with lock:
            EX.save()


if __name__ == "__main__":
    main()
