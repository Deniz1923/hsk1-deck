# Compare build/HSK1.apkg with a fresh build from data/ (notes, media). Run from the repo root like unused_audio.py.
import sys, json, zipfile, sqlite3, tempfile, os
sys.path.insert(0, ".")
from unittest.mock import patch
from pathlib import Path
from src import build
captured = {}
with patch.object(build, "make_audio"), patch.object(build, "write_package", side_effect=lambda p, d: (captured.setdefault("d", d), p.touch())), patch.object(build, "OUT", Path(tempfile.mkdtemp())/"x.apkg"):
    build.main()
decks = captured["d"]
src = {n.guid: n.fields for d in decks for n in d.notes}
z = zipfile.ZipFile("build/HSK1.apkg")
t = tempfile.mkdtemp(); z.extract("collection.anki2", t)
db = sqlite3.connect(os.path.join(t, "collection.anki2"))
pkg = {g: f.split("\x1f") for g, f in db.execute("select guid, flds from notes")}
print("notes src/pkg", len(src), len(pkg))
diff = [g for g in src if pkg.get(g) != list(src[g])]
print("differing notes", len(diff), diff[:5])
print("missing in pkg", set(src)-set(pkg), "extra", set(pkg)-set(src))
used = set(build.CLIPS)
files = set(os.listdir("audio"))
print("clips", len(used), "files", len(files), "orphans", len(files-used), "missing", len(used-files))
media = json.loads(z.read("media")); print("media in pkg", len(media))
