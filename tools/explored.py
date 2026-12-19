"""Explored ground per character: the cells each character has walked through, kept across sessions.

Recorded by the server from the live position, so it does not depend on an open window, and the phone view
sees the same data. Cells: 16 m on the world maps, 4 m inside dungeons (key "mAA_BB_CC").
Stored as append-only lists so clients can fetch only what is new (from index n).
"""
import json, os


def save_json(path, obj):
    """Write via a temp file: a crash mid-write must not leave a half file that loses everything."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)


def cell_size(m):
    return 4 if m[:1] == "m" else 16


def key(m, x, y):
    c = cell_size(m)
    return (int(x // c) + 32768) * 65536 + int(y // c) + 32768


class Explored:
    def __init__(self, path=None):
        self.path, self.data, self.sets, self.dirty = path, {}, {}, False
        if path and os.path.exists(path):
            try:
                self.data = json.load(open(path, encoding="utf-8"))
            except ValueError:
                pass

    def add(self, who, m, x, y):
        lst = self.data.setdefault(who, {}).setdefault(m, [])
        st = self.sets.get((who, m))
        if st is None:
            st = self.sets[(who, m)] = set(lst)
        k = key(m, x, y)
        if k not in st:
            st.add(k)
            lst.append(k)
            self.dirty = True

    def counts(self, who):
        return {m: len(v) for m, v in self.data.get(who, {}).items()}

    def cells(self, who, m, start=0):
        return self.data.get(who, {}).get(m, [])[start:]

    def save(self):
        if self.dirty and self.path:
            self.dirty = False
            save_json(self.path, self.data)


if __name__ == "__main__":  # self-test
    import tempfile
    p = os.path.join(tempfile.mkdtemp(), "e.json")
    e = Explored(p)
    e.add("A", "M00", 100, 100); e.add("A", "M00", 110, 105); e.add("A", "M00", 120, 100); e.add("A", "m31_00_00", -3.5, 2)
    assert e.counts("A") == {"M00": 2, "m31_00_00": 1}, e.counts("A")
    assert key("m31_00_00", -3.5, 2) == (-1 + 32768) * 65536 + 32768
    e.save()
    f = Explored(p)
    assert f.cells("A", "M00", 1) == e.cells("A", "M00", 1) and f.counts("B") == {}
    f.add("A", "M00", 100, 100); assert not f.dirty
    print("explored ok")
