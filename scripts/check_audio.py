# List word and tone clips that a speech recognizer hears with other sounds or tones, to listen to by hand.
# Run from the repo root, after the audio exists:
#   uv run --no-project -p 3.12 --with-requirements requirements.txt --with-requirements requirements-audio.txt python scripts/check_audio.py
# The recognizer (Paraformer, via FunASR) is weak on lone syllables: it flags about 1 in 8 good clips,
# so treat the list as clips to check, not as errors. Misread words go in NO_WORD_AUDIO in src/build.py.
# With --retake, each listed clip gets up to 8 new sampled takes, and the first one the recognizer hears
# right replaces it. Listen to whatever stays on the list afterwards.
import re, sys, tempfile, unicodedata
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, ".")
from funasr import AutoModel
from pypinyin import Style, pinyin

from src import build

captured = {}
with (patch.object(build, "make_audio"), patch.object(build, "OUT", Path(tempfile.mkdtemp()) / "x.apkg"),
      patch.object(build, "write_package", side_effect=lambda p, d: (captured.setdefault("decks", d), p.touch()))):
    build.main()


def clip(field):
    found = re.search(r"\[sound:([^\]]+)\]", field)
    return found and found[1]


checks = []  # (label, expected pinyin with tone marks, clip, the word if the clip reads one)
for deck in captured["decks"]:
    for note in deck.notes:
        if note.model is build.WORD and clip(note.fields[8]):
            checks.append((note.fields[0], note.fields[1], clip(note.fields[8]), note.fields[0]))
        elif note.model is build.TONE:
            word = note.fields[3] if "tone-pair" in note.tags else None
            checks.append((word or note.fields[1], note.fields[0], clip(note.fields[5]), word))


def letters_and_tones(marked):
    """'jiāo' -> ('jiao', [1]); neutral syllables carry no mark and add no tone."""
    decomposed = unicodedata.normalize("NFD", marked.lower())
    tones = [build.TONES[c] for c in decomposed if c in build.TONES]
    letters = "".join(c for c in decomposed if c.isascii() and c.isalpha() or c == "̈")
    return unicodedata.normalize("NFC", letters).replace("ü", "v"), tones


def heard_letters_and_tones(text):
    syllables = [p[0] for p in pinyin(re.sub(r"[^一-鿿]", "", text), style=Style.TONE3,
                                      neutral_tone_with_five=True)]
    tones = [int(s[-1]) for s in syllables if s[-1] in "1234"]
    return "".join(s.rstrip("12345") for s in syllables).replace("ü", "v"), tones


model = AutoModel(model="paraformer-zh", disable_update=True, log_level="ERROR")


def heard(paths):
    return [r["text"].replace(" ", "") for r in model.generate(input=[str(p) for p in paths], batch_size=16)]


def right(text, marked, word):
    # Hearing the exact word passes: pypinyin marks neutral tones, 一, 不 and 儿 unlike the official lists.
    return text == word or heard_letters_and_tones(text) == letters_and_tones(marked)


texts = heard(build.AUDIO / c for _, _, c, _ in checks)
flagged = [(label, marked, name, text, word) for (label, marked, name, word), text in zip(checks, texts)
           if not right(text, marked, word)]

if "--retake" in sys.argv[1:]:
    speak = build.load_tts()
    kept = []
    for label, marked, name, text, word in flagged:
        take = build.AUDIO / f".tmp_{name}"
        for _ in range(8):
            take.write_bytes(speak(*build.CLIPS[name], sample=True))
            if right(heard([take])[0], marked, word):
                take.replace(build.AUDIO / name)
                print(f"retook {label}\taudio/{name}")
                break
        else:
            take.unlink()
            kept.append((label, marked, name, text, word))
    flagged = kept

for label, marked, name, text, _ in flagged:
    print(f"{label}\t{marked}\theard {text or '(nothing)'}\taudio/{name}")
print(f"{len(flagged)} of {len(checks)} clips to listen to")
