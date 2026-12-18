"""Find the Elden Ring install and its text language (no hard-coded paths, works on any PC)."""
import json, os, re, winreg

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
CONFIG = os.path.join(ROOT, "gamepath.txt")  # optional manual override: one line with the ...\ELDEN RING\Game folder
APPID = "1245620"
# Steam language -> Elden Ring msg folder
LANGS = {"english": "engus", "german": "deude", "french": "frafr", "italian": "itait", "spanish": "spaes",
         "latam": "spaar", "japanese": "jpnjp", "koreana": "korkr", "polish": "polpl", "brazilian": "porbr",
         "russian": "rusru", "schinese": "zhocn", "tchinese": "zhotw", "thai": "thath", "arabic": "araae"}


def _ok(d):
    return d and os.path.isfile(os.path.join(d, "eldenring.exe")) and os.path.isfile(os.path.join(d, "Data0.bhd"))


def _steam_libraries():
    roots = []
    for hive, key in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"),
                      (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam")):
        try:
            with winreg.OpenKey(hive, key) as k:
                for name in ("SteamPath", "InstallPath"):
                    try:
                        roots.append(winreg.QueryValueEx(k, name)[0])
                    except OSError:
                        pass
        except OSError:
            pass
    libs = []
    for r in roots:
        r = os.path.normpath(r)
        libs.append(r)
        vdf = os.path.join(r, "steamapps", "libraryfolders.vdf")
        if os.path.isfile(vdf):
            txt = open(vdf, encoding="utf-8", errors="replace").read()
            libs += [p.replace("\\\\", "\\") for p in re.findall(r'"path"\s+"([^"]+)"', txt)]
    seen, out = set(), []
    for l in libs:
        if l.lower() not in seen:
            seen.add(l.lower())
            out.append(l)
    return out


def _running():
    try:
        import mem
        return mem.process_dir("eldenring.exe")
    except Exception:
        return None


def find():
    if os.path.isfile(CONFIG):
        d = open(CONFIG, encoding="utf-8-sig").read().strip().strip('"')
        if _ok(d):
            return d
    d = _running()
    if _ok(d):
        return d
    for lib in _steam_libraries():
        d = os.path.join(lib, "steamapps", "common", "ELDEN RING", "Game")
        if _ok(d):
            return d
    return None


def language(game_dir):
    """msg folder for game texts: English (the app is English-only), else the Steam game language."""
    import archive as A
    lib = os.path.normpath(os.path.join(game_dir, "..", "..", ".."))  # ...\steamapps
    acf = os.path.join(lib, "appmanifest_%s.acf" % APPID)
    lang = None
    if os.path.isfile(acf):
        m = re.search(r'"language"\s+"([^"]+)"', open(acf, encoding="utf-8", errors="replace").read())
        lang = m and LANGS.get(m.group(1).lower())
    for cand in ("engus", lang):
        if cand and A.read("/msg/%s/item.msgbnd.dcx" % cand) is not None:
            return cand
    return "engus"


def stamp(game_dir):
    """Changes when the game is patched -> rebuild extracted data."""
    st = os.stat(os.path.join(game_dir, "eldenring.exe"))
    reg = os.stat(os.path.join(game_dir, "regulation.bin"))
    return "%d-%d-%d" % (st.st_size, int(st.st_mtime), int(reg.st_mtime))


if __name__ == "__main__":
    g = find()
    print(json.dumps({"game": g, "libs": _steam_libraries()}, indent=1))
