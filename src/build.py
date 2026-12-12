#!/usr/bin/env python3
"""Build build/HSK1.apkg from the text files in data/."""
import hashlib, html, json, re, unicodedata
import sqlite3
from contextlib import closing
from itertools import count
from pathlib import Path
from stat import S_ISREG
from tempfile import TemporaryDirectory
from time import time
from zipfile import ZipFile

import genanki

ROOT = Path(__file__).resolve().parent.parent
DATA, AUDIO, OUT = ROOT / "data", ROOT / "audio", ROOT / "build" / "HSK1.apkg"
# Qwen3-TTS (Apache-2.0) runs locally; its output may be shared freely.
TTS_MODEL = "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice"
FEMALE, MALE = "Serena", "Uncle_Fu"
INSTRUCT = "请用标准普通话，语速稍慢，吐字清楚。"
LOOKAHEAD = 5  # a sentence may use words taught at most this many places later
SECOND_CARD_DELAY = 25  # the second card of a note comes this many places after the first
# A lone character the voice may misread; the sentence audio covers these words.
NO_WORD_AUDIO = {"只", "还", "长", "教", "累"}
NAMES = {"王": "Wáng", "李": "Lǐ", "北京": "Běijīng"}
DIGITS = frozenset("零一二三四五六七八九")
PUNCT = {"，": ",", "。": ".", "！": "!", "？": "?", "：": ":", "、": ",", "“": '"', "”": '"'}
TONES = {"̄": 1, "́": 2, "̌": 3, "̀": 4}
BLANK = "＿＿"
CHARACTER_COUNTS = {1: 246, 2: 125}
# A recognition character with no HSK 1-2 word to show it in.
CHARACTER_EXAMPLES = {"留": "留学 · liúxué · to study abroad (HSK 3)"}


def rows(name, fields, *, optional=()):
    out = []
    for number, line in enumerate((DATA / name).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        row = tuple(field.strip() for field in line.split("|"))
        if len(row) != fields:
            raise ValueError(f"{name}:{number}: expected {fields} fields, found {len(row)}")
        for index, field in enumerate(row, 1):
            if not field and index not in optional:
                raise ValueError(f"{name}:{number}: field {index} is required")
        out.append(row)
    return out


def level_rows(name, fields, **options):
    """Rows of name and of its HSK 2 file (words.txt, words2.txt), in course order, each with its level."""
    second = name.replace(".txt", "2.txt")
    out = [(1, row) for row in rows(name, fields, **options)]
    return out + ([(2, row) for row in rows(second, fields, **options)] if (DATA / second).exists() else [])


OFFICIAL = {1: dict(rows("hsk1_official.txt", 2)), 2: dict(rows("hsk2_official.txt", 2))}
# Forms the grammar syllabus lists without a vocabulary entry: measure words, 没, reduplication.
GRAMMAR_FORMS = {"杯": "bēi", "没": "méi", "泳": "yǒng", "看看": "kànkan", "慢慢": "mànmàn", "高高兴兴": "gāogāoxìngxìng"}
PINYIN = OFFICIAL[1] | OFFICIAL[2] | NAMES | GRAMMAR_FORMS


def plain(text):
    """Chinese as shown on cards: no word spaces and no sense digits (花1, 过2)."""
    return re.sub(r"[\s0-9]", "", text)


def split(sentence, *, allow_blank=False):
    """Validate the word boundaries marked by spaces and punctuation."""
    parts = re.split(rf"([{re.escape(''.join(PUNCT))}])|\s+", sentence)
    tokens = [part for part in parts if part]
    if not any(token in PINYIN for token in tokens):
        raise ValueError(f"expected HSK words separated by spaces: {sentence!r}")
    for token in tokens:
        if token not in PINYIN and token not in PUNCT and not (allow_blank and token == BLANK):
            raise ValueError(f"not an HSK 1-2 word: {token!r} in {sentence!r}")
    return tokens


def first_tone(token):
    return next((TONES[c] for c in unicodedata.normalize("NFD", PINYIN.get(token, "")) if c in TONES), 0)


def tone_pair(word):
    """Tones of a two-syllable word, as spoken, and its pinyin without tone marks."""
    marks = unicodedata.normalize("NFD", PINYIN[word])
    vowels = re.findall(r"[aeiou][aeiou\u0300-\u036f]*", marks, re.IGNORECASE)
    if len(vowels) != 2:
        raise ValueError(f"expected a two-syllable word: {word}")
    tones = [next((str(TONES[c]) for c in vowel if c in TONES), "neutral") for vowel in vowels]
    unmarked = unicodedata.normalize("NFC", "".join(c for c in marks if c not in TONES))
    pair = " + ".join(tones)
    return "2 + 3 (written 3 + 3)" if pair == "3 + 3" else pair, unmarked


def pinyin(sentence, *, allow_blank=False):
    tokens = split(sentence, allow_blank=allow_blank)
    text = ""
    for i, t in enumerate(tokens):
        if t in PUNCT:
            text = text + ' "' if t == "“" else text.rstrip() + PUNCT[t] + " "
            continue
        if t == BLANK:
            text += BLANK + " "
            continue
        previous = tokens[i - 1] if i else ""
        following = tokens[i + 1] if i + 1 < len(tokens) else ""
        py, nxt = PINYIN[t], first_tone(following)
        ends_calendar_year = following == "年" and previous in DIGITS
        if t == "不":
            if previous == following and following in PINYIN:
                py = "bu"
            elif nxt == 4:
                py = "bú"
        if t == "一" and previous == following and following in PINYIN:
            py = "yi"  # 想一想
        elif (t == "一" and nxt and not ends_calendar_year and previous not in ("第", "十", "星期", "零")
                and following not in ("月", "日", "号") and following not in DIGITS):
            py = "yí" if nxt == 4 else "yì"
        if t in ("们", "面"):  # suffixes join the word before: tóngxuémen, hòumiàn
            text = text.rstrip()
        text += py + " "
    text = re.sub(r" +", " ", text).strip()
    text = text.replace("qián biān", "qiánbian").replace("hòu biān", "hòubian")
    return re.sub(r'(^"?|[.!?]"? "?|: ")(\w)', lambda m: m[1] + m[2].upper(), text)


CLIPS = {}


def sound(text, voice=FEMALE):
    name = "hsk_" + hashlib.sha1(f"{TTS_MODEL}|{voice}|{INSTRUCT}|{text}".encode()).hexdigest()[:12] + ".mp3"
    CLIPS[name] = (text, voice)
    return f"[sound:{name}]"


def valid_audio(path):
    # shortcut: size catches empty and very short clips, add decoding if corrupt clips pass.
    try:
        info = path.stat()
    except FileNotFoundError:
        return False
    return S_ISREG(info.st_mode) and info.st_size > 800


def load_tts():
    """Return speak(text, voice) -> MP3 bytes. Imported here, so a build with every clip saved needs no torch."""
    import io
    import soundfile
    import torch
    from qwen_tts import Qwen3TTSModel

    # sdpa is about twice as fast as the default; batching is faster still but changes the speech.
    model = Qwen3TTSModel.from_pretrained(TTS_MODEL, device_map="cuda:0" if torch.cuda.is_available() else "cpu",
                                          dtype=torch.bfloat16, attn_implementation="sdpa")

    def speak(text, voice, sample=False):
        spoken = text if text[-1] in PUNCT else text + "。"  # a lone syllable without a stop gets cut short
        chars = len(re.findall(r"[\u4e00-\u9fff]", text))
        for attempt in range(4):
            sampled = sample or attempt > 0  # greedy first: it gives the cleanest single syllables
            wavs, rate = model.generate_custom_voice(
                text=spoken, language="Chinese", speaker=voice, instruct=INSTRUCT, do_sample=sampled,
                subtalker_dosample=sampled, max_new_tokens=12 * (2 + len(spoken)))
            seconds = len(wavs[0]) / rate
            if 0.12 * chars <= seconds <= 1 + 0.6 * chars:  # otherwise cut off or rambling
                out = io.BytesIO()
                soundfile.write(out, wavs[0], rate, format="MP3")
                return out.getvalue()
        raise ValueError(f"audio for {text!r} is {seconds:.1f}s long after {attempt + 1} tries")

    return speak


def make_audio(speak=None):
    todo = [(n, *c) for n, c in CLIPS.items() if not valid_audio(AUDIO / n)]
    print(f"audio: {len(todo)} new of {len(CLIPS)}")
    if not todo:
        return
    speak = speak or load_tts()
    AUDIO.mkdir(exist_ok=True)
    for done, (name, text, voice) in enumerate(todo, 1):
        tmp = AUDIO / f".tmp_{name}"
        tmp.write_bytes(speak(text, voice))
        if not valid_audio(tmp):
            raise ValueError(f"empty or incomplete audio: {name}")
        tmp.replace(AUDIO / name)
        if done % 50 == 0:
            print(f"audio: {done} of {len(todo)}", flush=True)


class Card(genanki.Card):
    def write_to_db(self, cursor, timestamp, deck_id, note_id, id_gen, due=0):
        super().write_to_db(cursor, timestamp, deck_id, note_id, id_gen, due + SECOND_CARD_DELAY * self.ord)


class Note(genanki.Note):
    def _front_back_cards(self):
        return [Card(c.ord) for c in super()._front_back_cards()]


CSS = (ROOT / "src" / "card.css").read_text(encoding="utf-8")
SENTENCE = """<div class="box"><div class="zh" lang="zh-Hans">{{Sentence}}</div>
<div class="py">{{SentencePinyin}}</div><div class="en">{{Translation}}</div>{{SentenceAudio}}</div>"""


def model(id, name, fields, templates):
    return genanki.Model(id, name, fields=[{"name": f} for f in fields.split()], css=CSS,
                         templates=[{"name": n, "qfmt": q, "afmt": a} for n, q, a in templates])


WORD_LABEL = '<div class="word" lang="zh-Hans">{{Word}}</div>'
WORD_PINYIN = '<div class="pinyin">{{Pinyin}}</div>'
WORD_MEANING = '<hr id="answer"><div class="meaning">{{Meaning}}</div>'
WORD_HINT = '{{#Hint}}<div class="hint">{{Hint}}</div>{{/Hint}}'
WORD_ANSWER = WORD_LABEL + WORD_PINYIN + '{{WordAudio}}' + WORD_MEANING + WORD_HINT + SENTENCE
READ_SENTENCE = '<div class="box"><div class="zh" lang="zh-Hans">{{Sentence}}</div></div>'
WORD = model(1741000011, "HSK 1 Word",
    "Word Pinyin Meaning Hint Sentence SentencePinyin Translation Gap WordAudio SentenceAudio ListeningPrompt", [
    ("Read", WORD_LABEL + READ_SENTENCE, WORD_ANSWER),
    ("Listen",
     '{{#ListeningPrompt}}<div class="prompt">{{ListeningPrompt}}</div>{{WordAudio}}{{SentenceAudio}}{{/ListeningPrompt}}',
     WORD_ANSWER)])
RULE = '<div class="rule"><b>{{Pattern}}</b><br>{{Explanation}}</div>'
GRAMMAR = model(1741000012, "HSK 1 Grammar",
    "Sentence SentencePinyin Translation Pattern Explanation SentenceAudio ReadingPrompt", [
    ("Listen", '<div class="prompt">Listen. What does it mean?</div>{{SentenceAudio}}',
     '<hr id="answer">' + SENTENCE + RULE),
    ("Read", '{{#ReadingPrompt}}<div class="prompt">{{ReadingPrompt}}</div>' + READ_SENTENCE + '{{/ReadingPrompt}}',
     '<hr id="answer">' + SENTENCE + RULE)])
CONTEXT = model(1741000014, "HSK 1 Vocabulary in Context",
    "Word Pinyin Meaning Sentence SentencePinyin Translation SentenceAudio", [
    ("Read in Context", '<div class="prompt">What does this word mean here?</div>' + WORD_LABEL + READ_SENTENCE,
     WORD_LABEL + WORD_PINYIN + WORD_MEANING + SENTENCE)])
TONE = model(1741000013, "HSK 1 Tone", "Marked Syllable Tone Word WordPinyin Audio", [
    ("Tone", '<div class="prompt">Name the tone of each syllable (1 to 4, or neutral)</div><div class="syllable">{{Syllable}}</div>{{Audio}}',
     '<div class="syllable">{{Marked}}</div>{{Audio}}<hr id="answer"><div class="meaning">Tone {{Tone}}</div>'
     '<div class="box"><span class="zh" lang="zh-Hans">{{Word}}</span> <span class="py">{{WordPinyin}}</span></div>')])
CHARACTER = model(1741000016, "HSK 1 Character", "Character Examples Audio", [
    ("Recognize Character", '<div class="prompt">Which word contains this character?</div>'
     '<div class="word" lang="zh-Hans">{{Character}}</div>',
     '<div class="word" lang="zh-Hans">{{Character}}</div><hr id="answer">'
     '<div class="box study-text">{{Examples}}</div>{{Audio}}')])
PRACTICE_FEEDBACK = ('<div class="meaning">{{Answer}}</div><div class="rule">{{Explanation}}</div>'
                     '{{#Transcript}}<div class="box study-text">{{Transcript}}</div>{{/Transcript}}')
PRACTICE = model(1741000017, "HSK 1 Exam Practice",
    "Number Section Question Audio Choices Answer Explanation Transcript SectionFeedback", [
    ("Exam Practice", '<div class="prompt">{{Number}} · {{Section}}</div>'
     '{{#Question}}<div class="box study-text">{{Question}}</div>{{/Question}}{{Audio}}'
     '<div class="box study-text">{{Choices}}</div>',
     '{{FrontSide}}<hr id="answer">'
     '{{#SectionFeedback}}<div class="rule study-text">{{SectionFeedback}}</div>'
     '<details><summary>Review this question only</summary>' + PRACTICE_FEEDBACK + '</details>{{/SectionFeedback}}'
     '{{^SectionFeedback}}' + PRACTICE_FEEDBACK + '{{/SectionFeedback}}')])


def note(model, guid, due, tag, *fields, level=1):
    return Note(model=model, guid=guid, due=due, tags=[f"HSK{level}", tag],
                fields=[html.escape(f, quote=False) for f in fields])


def study_line(text):
    return f"{plain(text)}\n{pinyin(text, allow_blank=True)}"


def practice_notes(level=1):
    """Exam practice for one level (practice.json, practice2.json); the last section is everyday reading."""
    name = "practice.json" if level == 1 else f"practice{level}.json"
    sections = json.loads((DATA / name).read_text(encoding="utf-8"))
    if len(sections) < 2 or any(len(section["items"]) != 5 for section in sections[:-1]):
        raise ValueError(f"{name}: each exam section needs five questions, followed by everyday reading")
    for section_number, section in enumerate(sections):
        is_mock = section_number < len(sections) - 1
        title = section.get("title", "").strip()
        if not title or not section["items"]:
            raise ValueError(f"practice section {section_number + 1} needs a title and questions")
        shared = "choices" in section
        if shared and (len(section["items"]) != 5 or {item.get("answer") for item in section["items"]} != set("ABCDE")
                       or any("choices" in item for item in section["items"])):
            raise ValueError(f"{title} must use each shared choice once")
        section_answers = []
        for i, item in enumerate(section["items"]):
            number = section_number * 5 + i + 1 if is_mock else i + 1
            for field in ("id", "text", "topic", "why", "answer"):
                if not item.get(field, "").strip():
                    raise ValueError(f"{title}, question {number}: {field} is required")
            choices = item.get("choices", section.get("choices", []))
            letters = "ABCDE"[:len(choices)]
            answer = item["answer"]
            if (not 3 <= len(choices) <= 5 or answer not in list(letters) or not all(c.strip() for c in choices)
                    or len({c.strip() for c in choices}) != len(choices)):
                raise ValueError(f"invalid choices or answer for practice item {number}")
            labels = choices if section.get("pictures") else [" / ".join(study_line(c).splitlines()) for c in choices]
            options = "\n".join(f"{letter}. {label}" for letter, label in zip(letters, labels))
            turns = item["text"].split(" / ")
            transcript = "\n\n".join(study_line(turn) for turn in turns)
            audio = ""
            if "Listening" in title:
                audio = "".join(sound(plain(turn), (MALE, FEMALE)[j % 2])
                                for j, turn in enumerate(turns))
                audio *= 2
            tag = "exam-practice" if is_mock else "everyday-reading"
            answer_text = f"{answer}. {labels[letters.index(answer)]}"
            section_feedback = ""
            if shared:
                section_answers.append(f"{number}. {answer_text}\n{item['why']}" + (f"\n{transcript}" if audio else ""))
                section_feedback = ("Answer key\n\n" + "\n\n".join(section_answers) if i == 4 else
                                    "Keep your answer and continue. The key appears after the fifth question.")
            # Each level's set follows all of the previous level's.
            item_note = note(PRACTICE, f"hsk{level}-2025-{item['id'].strip()}", number + 1000 * (level - 1), tag,
                             str(number), title, "" if audio else transcript, audio, options,
                             answer_text, item["why"], transcript if audio else "", section_feedback, level=level)
            item_note.tags.append(f"task-{item['topic']}")
            yield is_mock, item_note


def write_package(path, decks):
    # genanki leaves its temporary database behind when it owns the file.
    database = path.with_name("collection.anki2")
    timestamp = time()
    with closing(sqlite3.connect(database)) as conn:
        genanki.Package(decks).write_to_db(conn.cursor(), timestamp, count(int(timestamp * 1000)))
        conn.commit()
    with ZipFile(path, "w") as archive:
        archive.write(database, database.name)
        media = {str(index): name for index, name in enumerate(CLIPS)}
        archive.writestr("media", json.dumps(media))
        for index, name in media.items():
            archive.write(AUDIO / name, index)


def main():
    CLIPS.clear()
    words, grammar = level_rows("words.txt", 5, optional=(3,)), level_rows("grammar.txt", 5)
    context = level_rows("context.txt", 5)
    place = {w[0]: i for i, (_, w) in enumerate(words)}
    word_level = {w[0]: level for level, w in words}
    if len(place) != len(words):
        raise ValueError("duplicate word")
    for level, official in OFFICIAL.items():
        listed = {w[0] for lv, w in words if lv == level}
        if listed != set(official):
            raise ValueError(f"HSK {level}: missing {set(official) - listed}, extra {listed - set(official)}")

    main_deck = genanki.Deck(1741000111, "HSK 1::1 Words and sentences")
    tone_deck = genanki.Deck(1741000112, "HSK 1::2 Tones")
    character_deck = genanki.Deck(1741000114, "HSK 1::3 Characters")
    reading_deck = genanki.Deck(1741000115, "HSK 1::4 Everyday reading")
    practice_deck = genanki.Deck(1741000116, "HSK 1::5 Exam practice")
    word_details = {}
    errors = []
    for i, (level, (word, meaning, hint, zh, en)) in enumerate(words):
        try:
            tokens = split(zh)
        except ValueError as error:
            errors.append(str(error))
            continue
        if word not in tokens:
            errors.append(f"{word}: not a separate word in {zh} {tokens}")
            continue
        late = [t for t in tokens if place.get(t, 0) > i + LOOKAHEAD]
        if late:
            errors.append(f"{word}: {zh} uses {late} too early")
        sentence, shown = plain(zh), plain(word)
        py = PINYIN[word]
        toneless = not first_tone(word)  # particles sound wrong on their own
        audio = "" if toneless or shown in NO_WORD_AUDIO else sound(shown)
        word_details[word] = (py, meaning, audio)
        prompt = ("Listen for the word, then use the sentence for context." if audio else
                  "Listen. What does the sentence mean?")
        word_note = note(WORD, f"hsk{level}-2025-{word}", i, "word", shown, py, meaning, hint,
            sentence, pinyin(zh), en, "", audio, sound(sentence, (FEMALE, MALE)[i % 2]), prompt, level=level)
        # The Read card shows the sentence with the word in bold, as Kaishi does.
        word_note.fields[4] = "".join(f"<b>{html.escape(plain(t))}</b>" if t == word else html.escape(plain(t))
                                      for t in tokens)
        main_deck.add_note(word_note)
    if errors:
        raise ValueError("\n".join(errors))
    for i, (level, (key, pattern, why, zh, en)) in enumerate(grammar):
        tokens = split(zh)
        sentence = plain(zh)
        due = max(place.get(token, 0) for token in tokens) + 10
        main_deck.add_note(note(GRAMMAR, f"hsk{level}-2025-g-{key}", due, "grammar", sentence,
            pinyin(zh), en, pattern, why, sound(sentence, (MALE, FEMALE)[i % 2]), "Read. What does it mean?",
            level=level))
    for i, (level, (key, word, meaning, zh, en)) in enumerate(context):
        tokens = split(zh)
        if word not in place or word not in tokens:
            raise ValueError(f"context card needs its HSK word {word!r} in {zh!r}")
        sentence = plain(zh)
        due = max(place.get(token, 0) for token in tokens) + 10
        main_deck.add_note(note(CONTEXT, f"hsk{level}-2025-context-{key}", due, "word-context", plain(word),
            PINYIN[word], meaning, sentence, pinyin(zh), en, sound(sentence, (FEMALE, MALE)[i % 2]), level=level))
    def known(file, word):
        if word not in place:
            raise ValueError(f"{file}: {word!r} is not in words.txt")

    for level, (syllable, marked, tone, char, word) in level_rows("tones.txt", 5):
        known("tones.txt", word)
        tone_deck.add_note(note(TONE, f"hsk{level}-2025-t-{syllable}{tone}", place[word], "tone", marked, syllable,
            tone, plain(word), PINYIN[word], sound(char), level=level))

    for level, (word,) in level_rows("pairs.txt", 1):
        known("pairs.txt", word)
        tones, unmarked = tone_pair(word)
        # Give the single-syllable cards a head start.
        tone_deck.add_note(note(TONE, f"hsk{level}-2025-t-{word}", place[word] + SECOND_CARD_DELAY, "tone-pair",
            PINYIN[word], unmarked, tones, word, PINYIN[word], sound(word), level=level))

    characters = level_rows("characters.txt", 1)
    for level, expected in CHARACTER_COUNTS.items():
        listed = {char for lv, (char,) in characters if lv == level}
        if len(listed) != expected or len(listed) != sum(lv == level for lv, _ in characters):
            raise ValueError(f"expected {expected} distinct HSK {level} recognition characters")
    for level, (char,) in characters:
        words_with_char = [word for word in place if char in word and word_level[word] <= level]
        if len(char) != 1 or not (words_with_char or char in CHARACTER_EXAMPLES):
            raise ValueError(f"no vocabulary context for character {char!r}")
        examples = sorted(words_with_char, key=lambda word: (plain(word) == char, place[word]))[:2]
        readings = "\n".join([f"{plain(word)} · {word_details[word][0]} · {word_details[word][1]}" for word in examples]
                             or [CHARACTER_EXAMPLES[char]])
        audio = "".join(word_details[word][2] for word in examples)
        due = place[words_with_char[0]] if words_with_char else len(place)
        character_deck.add_note(note(CHARACTER, f"hsk{level}-2025-char-{char}", due,
            "character", char, readings, audio, level=level))

    for level in (1, 2):
        for is_mock, item_note in practice_notes(level):
            (practice_deck if is_mock else reading_deck).add_note(item_note)

    decks = [main_deck, tone_deck, character_deck, reading_deck, practice_deck]
    seen = set()
    card_count = 0
    for deck in decks:
        for entry in deck.notes:
            if entry.guid in seen:
                raise ValueError(f"duplicate note ID: {entry.guid}")
            seen.add(entry.guid)
            if not entry.cards:
                raise ValueError(f"note produces no cards: {entry.guid}")
            card_count += len(entry.cards)

    make_audio()
    OUT.parent.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=OUT.parent, prefix=".hsk1-") as folder:
        staged = Path(folder) / OUT.name
        write_package(staged, decks)
        staged.replace(OUT)
    print(f"wrote {OUT}: {card_count:,} cards across {len(decks)} subdecks")


if __name__ == "__main__":
    main()
