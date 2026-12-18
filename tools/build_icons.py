"""Extract item icons (menu/hi/00_solo MENU_Knowledge_*) to web/icons/<id>.png (read-only on game files)."""
import io, os
import archive as A
from PIL import Image

def main(OUT):
    os.makedirs(OUT, exist_ok=True)
    bhd = A.read("/menu/hi/00_solo.tpfbhd")
    bdt = A.read("/menu/hi/00_solo.tpfbdt")
    n = 0
    for name, data in A.bnd4_entries(bhd, bdt):
        if "MENU_Knowledge_" not in name:
            continue
        iid = int(name.split("_")[-1].split(".")[0])
        for _, dds in A.tpf_textures(data):
            im = Image.open(io.BytesIO(dds))
            im.thumbnail((160, 160))
            im.save(os.path.join(OUT, "%d.webp" % iid), "WEBP", quality=90)
            n += 1
            break
    print("icons", n)


if __name__ == "__main__":
    import sys
    main(sys.argv[1])
