# List audio/ files the current data no longer uses. Run from the repo root: uv run --no-project --with-requirements requirements.txt python scripts/unused_audio.py
import sys, os, tempfile; sys.path.insert(0, ".")
from unittest.mock import patch
from pathlib import Path
from src import build
with patch.object(build, "make_audio"), patch.object(build, "write_package", side_effect=lambda p, d: p.touch()), patch.object(build, "OUT", Path(tempfile.mkdtemp())/"x.apkg"):
    build.main()
print("\n".join(sorted(set(os.listdir("audio")) - set(build.CLIPS))))
