"""Cut map/menu sprites from menu/hi/01_common atlases into web/sprites/<name>.png (read-only)."""
import io, os, re
import archive as A
from PIL import Image
import xml.etree.ElementTree as ET

def main(OUT):
    os.makedirs(OUT, exist_ok=True)
    tex = {n: d for n, d in A.tpf_textures(A.read("/menu/hi/01_common.tpf.dcx"))}
    lay = A.dcx(A.read("/menu/hi/01_common.sblytbnd.dcx"))
    n = 0
    names = []
    for name, data in A.bnd4_entries(lay):
        root = ET.fromstring(data.decode("utf-8", "replace"))
        atlas = root.get("imagePath", "").replace(".png", "")
        if atlas not in tex or not (atlas.startswith("SB_Icon") or atlas.startswith("SB_MapCursor")):
            continue
        img = Image.open(io.BytesIO(tex[atlas])).convert("RGBA")
        for st in root:
            sn = st.get("name", "").replace(".png", "")
            if atlas.startswith("SB_Icon") and not sn.startswith(("MENU_MAP", "MENU_Map")):
                continue  # item icons come from 00_solo already
            x, y, w, h = (int(st.get(k)) for k in ("x", "y", "width", "height"))
            img.crop((x, y, x + w, y + h)).save(os.path.join(OUT, sn + ".png"))
            names.append(sn)
            n += 1
    print("sprites", n)


if __name__ == "__main__":
    import sys
    main(sys.argv[1])
