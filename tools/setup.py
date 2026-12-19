"""First start / after a game patch: extract everything the companion shows from the player's own game copy."""
import json, os, shutil, time
import archive as A
import gamepath

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
CACHE = os.path.join(ROOT, "cache")
GEN = os.path.join(CACHE, "gen")
VERSION = 7  # bump when the extraction code changes


def ensure(progress=print):
    """-> GEN dir, building it if missing or stale."""
    game = gamepath.find()
    if not game:
        raise FileNotFoundError("Elden Ring not found")
    A.set_game(game)
    stamp = {"v": VERSION, "game": game, "exe": gamepath.stamp(game)}
    info_p = os.path.join(GEN, "build.json")
    try:
        old = json.load(open(info_p))
        if all(old.get(k) == v for k, v in stamp.items()):
            return GEN, old
    except (OSError, ValueError):
        pass
    t = time.time()
    progress("Decrypting game archives")
    for d in ("gen", "tiles", "pyr"):
        shutil.rmtree(os.path.join(CACHE, d), ignore_errors=True)
    for f in ("tile_index.json", "71_maptile.tpfbhd", "71_maptile.tpfbdt"):  # last two: old 1.2 GB copy
        try:
            os.remove(os.path.join(CACHE, f))
        except OSError:
            pass
    A.archives()
    lang = gamepath.language(game)
    tmp = GEN + ".part"
    shutil.rmtree(tmp, ignore_errors=True)
    import build_data, build_icons, build_mapicons, tiles
    progress("Reading map markers and texts")
    build_data.main(os.path.join(tmp, "data"), lang)
    progress("Unpacking item icons")
    build_icons.main(os.path.join(tmp, "icons"))
    progress("Unpacking map symbols")
    build_mapicons.main(os.path.join(tmp, "sprites"))
    progress("Indexing map tiles")
    tiles.build_index()
    stamp.update(lang=lang, seconds=round(time.time() - t))
    json.dump(stamp, open(os.path.join(tmp, "build.json"), "w"))
    os.replace(tmp, GEN)
    return GEN, stamp


if __name__ == "__main__":
    print(ensure())
