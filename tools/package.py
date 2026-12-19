"""Build dist/Eldenmuni.zip: a portable folder a friend can unzip and start (no Python install needed).

Layout:  Eldenmuni.exe  (tiny launcher)  |  runtime\\ (Python 3.10 + Pillow, trimmed)  |  app\\ (code + web UI)
No game files are shipped: every map tile, icon and text is read from the friend's own Elden Ring on first start.
"""
import modulefinder, os, py_compile, shutil, subprocess, sys, sysconfig, zipfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
DIST = os.path.join(ROOT, "dist")
OUT = os.path.join(DIST, "Eldenmuni")
PY = os.path.dirname(sys.executable)
SITE = sysconfig.get_paths()["purelib"]
STDLIB = sysconfig.get_paths()["stdlib"]
CSC = os.path.expandvars(r"%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe")
PYDS = ["_ctypes", "_socket", "select", "unicodedata", "pyexpat", "_elementtree", "_queue", "_bz2", "_lzma",
        "_hashlib"]
DLLS = ["libffi-7.dll", "libcrypto-1_1.dll"]
APP_FILES = ["companion.py"] + ["tools/%s.py" % m for m in
                                ("archive", "build_data", "build_icons", "build_mapicons", "deaths", "gamedata",
                                 "gamepath", "hkt", "live", "mem", "setup", "tiles", "explored")]
WEB_FILES = ["index.html", "app.js", "style.css", "logo.png", "favicon.png", "bosstips.json"]
PIL_SKIP = ("_avif", "_imagingcms", "_imagingft", "_imagingmath", "_imagingmorph", "_imagingtk")

LAUNCHER = r'''
using System; using System.Diagnostics; using System.IO; using System.Windows.Forms;
class Eldenmuni {
  [STAThread] static void Main() {
    string d = AppDomain.CurrentDomain.BaseDirectory;
    string py = Path.Combine(d, @"runtime\pythonw.exe"), app = Path.Combine(d, @"app\companion.py");
    if (!File.Exists(py) || !File.Exists(app)) {
      MessageBox.Show("Please extract the whole ZIP file first (right-click > Extract All) " +
        "and then start Eldenmuni.exe inside the extracted folder.", "Eldenmuni", MessageBoxButtons.OK, MessageBoxIcon.Information);
      return;
    }
    var psi = new ProcessStartInfo(py, "\"" + app + "\"");
    psi.WorkingDirectory = Path.Combine(d, "app");
    psi.UseShellExecute = false;
    Process.Start(psi);
  }
}
'''

README = """Eldenmuni - live map, status and boss info for Elden Ring (second monitor)
==============================================================================

Easy Anti-Cheat has to be off
-----------------------------
Eldenmuni reads the game's memory. With Easy Anti-Cheat running it refuses to read
anything (ban protection) and shows "Easy Anti-Cheat is running".
Play offline with EAC disabled, e.g. with Seamless Coop (ersc_launcher.exe) or by
starting the game without EAC. Never use it in the official online mode.

Start
-----
1. Extract the whole ZIP (right-click > Extract All), e.g. to the desktop.
2. Start Eldenmuni.exe (Elden Ring may already be running).
   Windows may warn "Windows protected your PC": click "More info" > "Run anyway"
   (the EXE is not signed).
3. First start: Eldenmuni reads map, graces, items and icons from YOUR game for
   1-2 minutes. After that it starts in seconds.

What it shows
-------------
- The real in-game map with your map fragments, Sites of Grace, places, bosses
  (defeated / open) and items (picked up / open). All / Open / Done view (key V).
- You live on the map; in co-op also your partner (name, level, HP, distance, trail).
- Level, runes, flasks, attributes, equipment and the full inventory with icons.
- Lost runes after death: bloodstain on the map with amount and distance.
- Boss card when you stand at a living boss: live HP, runes, recommended level,
  damage types, status resistances, phases and tactics.
- Caves, catacombs, tunnels and divine towers get their own floor plan (the game has
  no map for them); on the world map the entrance shows what's still inside.
- Underground and legacy dungeons: the map switches automatically.
- This session: play time, deaths, runes earned/dropped, new bosses/items/graces.
- Item filter: show only Golden Seeds, Sacred Tears, Smithing Stones, Bell Bearings ...
- Journal tab: bosses by region with level and runes, every cave with "items 2 / 6",
  merchants and NPC spots. Click a line to jump there on the map.
- Merchants and NPCs on the map, enemies around you with their health.
- "Explored": darkens what the loaded character hasn't walked through yet.
- Update: unzip the new version over the old folder. Notes, settings and explored
  ground are in app\cache and stay.
- Level calculator: how many levels your runes buy, how many runes are missing.
- Phone / tablet: "Phone" button at the top right of the side panel. Off by default.
  When on, any device in your Wi-Fi can open the map (read-only). Windows asks once
  whether Python may use the network: allow it for private networks.
- Right-click the map = own note, right-click it again = delete.
  Mouse wheel = zoom, drag = move, F = follow on/off.

Good to know
------------
- Read-only: it reads game files and memory, it never changes the game or your save.
- The window opens on your second monitor (or the main one if you have only one).
  In exclusive fullscreen a click into the window minimizes the game (Windows).
- Game not found? Write the folder ...\\ELDEN RING\\Game into app\\gamepath.txt.
- Close the window = Eldenmuni quits by itself after about 5 minutes.
- After a game patch it re-reads the data automatically.
"""


def stdlib_zip(path):
    mf = modulefinder.ModuleFinder(path=[os.path.join(ROOT, "tools"), STDLIB, os.path.join(PY, "DLLs"), SITE],
                                   excludes=["tkinter", "test", "unittest", "pydoc", "numpy", "cryptography", "cffi",
                                             "IPython", "olefile", "defusedxml", "typing_extensions"])
    mf.run_script(os.path.join(ROOT, "companion.py"))
    for extra in ("build_data", "build_icons", "build_mapicons", "setup", "gamepath", "tiles", "deaths", "hkt", "explored"):
        mf.import_hook(extra)
    for extra in ("PIL.Image", "PIL.DdsImagePlugin", "PIL.WebPImagePlugin", "PIL.PngImagePlugin", "zstandard",
                  "encodings", "webbrowser", "xml.etree.ElementTree", "ctypes.wintypes", "http.server", "winreg",
                  "traceback", "shutil", "zlib"):
        try:
            mf.import_hook(extra)
        except ImportError:
            pass
    # all codecs (+ their imports, e.g. idna -> stringprep): they are looked up by name at runtime
    for fn in os.listdir(os.path.join(STDLIB, "encodings")):
        if fn.endswith(".py") and fn != "__init__.py":
            try:
                mf.import_hook("encodings." + fn[:-3])
            except ImportError:
                pass
    tools = os.path.join(ROOT, "tools")
    n = 0
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, mod in sorted(mf.modules.items()):
            f = mod.__file__
            if not f or not f.endswith(".py") or f.startswith(tools) or not f.startswith(STDLIB):
                continue
            rel = os.path.relpath(f, STDLIB).replace(os.sep, "/")
            pyc = os.path.join(DIST, "_pyc", rel + "c")
            py_compile.compile(f, pyc, dfile=rel, doraise=True)
            z.write(pyc, rel[:-3] + ".pyc")
            n += 1
    return n


def main():
    shutil.rmtree(OUT, ignore_errors=True)
    rt = os.path.join(OUT, "runtime")
    os.makedirs(rt)
    for f in ("python.exe", "pythonw.exe", "python310.dll", "python3.dll", "vcruntime140.dll", "vcruntime140_1.dll",
              "LICENSE.txt"):
        shutil.copy2(os.path.join(PY, f), rt)
    for p in PYDS:
        shutil.copy2(os.path.join(PY, "DLLs", p + ".pyd"), rt)
    for f in DLLS:
        shutil.copy2(os.path.join(PY, "DLLs", f), rt)
    print("stdlib modules", stdlib_zip(os.path.join(rt, "python310.zip")))
    # Pillow (only the parts used: DDS decode, WebP/PNG encode)
    pil_dst = os.path.join(rt, "site-packages", "PIL")
    shutil.copytree(os.path.join(SITE, "PIL"), pil_dst,
                    ignore=lambda d, names: [n for n in names if n == "__pycache__" or n.startswith(PIL_SKIP)])
    for d in os.listdir(SITE):
        if d.lower().startswith("pillow") and d.endswith(".dist-info"):
            lic = os.path.join(SITE, d, "LICENSE")
            if os.path.exists(lic):
                shutil.copy2(lic, os.path.join(rt, "site-packages", "PIL-LICENSE.txt"))
    # zstandard: regulation.bin of current patches is ZSTD-compressed
    shutil.copytree(os.path.join(SITE, "zstandard"), os.path.join(rt, "site-packages", "zstandard"),
                    ignore=shutil.ignore_patterns("__pycache__"))
    open(os.path.join(rt, "python310._pth"), "w").write("python310.zip\n.\nsite-packages\n")
    # app
    app = os.path.join(OUT, "app")
    for f in APP_FILES:
        os.makedirs(os.path.dirname(os.path.join(app, f)), exist_ok=True)
        shutil.copy2(os.path.join(ROOT, f), os.path.join(app, f))
    for f in WEB_FILES:
        os.makedirs(os.path.join(app, "web"), exist_ok=True)
        shutil.copy2(os.path.join(ROOT, "web", f), os.path.join(app, "web", f))
    # launcher exe (.NET Framework 4 compiler ships with every Windows 10/11)
    cs = os.path.join(DIST, "_launcher.cs")
    open(cs, "w").write(LAUNCHER)
    subprocess.check_call([CSC, "/nologo", "/target:winexe", "/optimize", "/out:" + os.path.join(OUT, "Eldenmuni.exe"),
                           "/win32icon:" + os.path.join(ROOT, "assets", "eldenmuni.ico"),
                           "/r:System.Windows.Forms.dll", cs])
    open(os.path.join(OUT, "README.txt"), "w", encoding="utf-8-sig").write(README.replace("\n", "\r\n"))
    # zip
    zpath = os.path.join(DIST, "Eldenmuni.zip")
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for base, _, files in os.walk(OUT):
            for f in files:
                full = os.path.join(base, f)
                z.write(full, os.path.join("Eldenmuni", os.path.relpath(full, OUT)))
    shutil.rmtree(os.path.join(DIST, "_pyc"), ignore_errors=True)
    os.remove(cs)
    print("zip", zpath, round(os.path.getsize(zpath) / 1e6, 1), "MB")


if __name__ == "__main__":
    main()
