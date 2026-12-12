# HSK 1–2 Anki deck

An Anki course for the 2025 HSK 1 and HSK 2 syllabus (about CEFR A1–A2). Learn the vocabulary, hear
and read grammar in context. Every card is receptive: you read or listen, then check. HSK 2 comes after
all of HSK 1 in the same subdecks, and its notes carry the `HSK2` tag. The exam sets are optional
checks for each level.
Words, sentences, dialogues and tone syllables come with Mandarin audio, made with an open speech
model (see [Make the audio](#make-the-audio)).
Import **`build/HSK1.apkg`** into Anki (File → Import). It also works on AnkiDroid and AnkiMobile.

| Deck | Cards |
|---|---|
| 1 Words and sentences | HSK 1: 300 words and 102 grammar examples, each with a reading and a listening card, and 27 vocabulary-in-context cards. HSK 2: 200 words and 93 grammar examples, each with a reading and a listening card |
| 2 Tones | HSK 1: 197 single-syllable and 39 two-syllable listening cards. HSK 2: 83 and 30 more |
| 3 Characters | All 246 HSK 1 and 125 HSK 2 recognition characters with vocabulary examples |
| 4 Everyday reading | 16 short menus, timetables, messages, notices, and similar texts, 8 per level |
| 5 Exam practice | 40 original HSK 1 questions across all 8 exercise formats, then 50 HSK 2 questions in the reading and listening formats of the 2025 exam |
| **Total** | **2,243** |

Start with **1 Words and sentences** and study **2 Tones** and **3 Characters** alongside it.
Words come in teaching order. A reading card shows the word above an example sentence, with the
word in bold. The examples use words introduced earlier or scheduled within the next five vocabulary entries. Pinyin appears on the backs of vocabulary and grammar cards.
On the tone cards, listen for a high steady pitch (1), a rise (2), a low or dipping pitch (3),
or a fall (4). Unmarked syllables in tone pairs can be neutral. Two written third tones in a row
usually sound like a rising tone followed by a third tone. Move on to everyday reading once
the basic sentences feel familiar.

In **Deck Options → New Cards/Day → This deck**, start with 10 to 15 new cards a day for Words
and sentences and 5 for Tones. Press *Again* when you need the answer during regular reviews.

## Take a practice set

Open **5 Exam practice** on its own. The 40 HSK 1 questions come first, then the 50 HSK 2 questions
(titles start with *HSK 2*). For a first pass, use **New Cards/Day → Today only** to allow 40 cards
for HSK 1, or 50 once you reach HSK 2. With Anki's default display order, the new cards appear in
question order. Each listening prompt plays twice. For HSK 1, allow about 12 minutes for listening
and 20 for reading; for HSK 2, about 17 and 25. The HSK 2 set leaves out the exam's writing part
because this deck has no writing cards.

Write down each choice before flipping. In a shared bank, use each choice once and leave
**Review this question only** closed. Flip and advance through the first four questions, then
check all five answers and explanations after flipping the fifth. On other questions, the
explanation is visible as soon as you flip. On a timed first pass, use **Easy** to advance
without repeating a card in the same session and keep your score on paper. Picture questions
use pictograms.

## Build it yourself

Everything the deck needs is in this repository: the text in `data/`, the audio in `audio/`, and
the build script `src/build.py`, which writes `build/HSK1.apkg`. You need
[git](https://git-scm.com/) and [uv](https://docs.astral.sh/uv/); uv downloads the right Python
and packages by itself. Clone the repository and run, from its folder:

```
uv run --no-project --with-requirements requirements.txt src/build.py
uv run --no-project --with-requirements requirements.txt python -m unittest discover -s tests
```

The first command rebuilds the package from the saved audio, so it needs no GPU and takes seconds.
The second runs the tests. Add `--with anki` after `--no-project` to also run the import test,
which imports the deck into a new Anki collection and checks the card order.

### Edit the content

Edit the files in `data/`, then rebuild. Each text file starts with a comment that describes it or
names its `|`-separated columns, and lines starting with `#` are comments. HSK 1 rows go in `words.txt`, `grammar.txt`, `context.txt`, `characters.txt`, `tones.txt`,
`pairs.txt` and `practice.json`. HSK 2 rows go in `words2.txt`, `grammar2.txt`, `characters2.txt`,
`tones2.txt`, `pairs2.txt` and `practice2.json`; their sentences may use any HSK 1 word.
`hsk1_official.txt` and `hsk2_official.txt` are the official word lists, and the build fails if the
words files leave out or add a word.

Separate Chinese words with spaces in the sentence fields. Punctuation also marks a boundary.
The build checks each marked word against the HSK 1 and HSK 2 lists, the deck's name list,
or the grammar forms in `GRAMMAR_FORMS` (such as 杯, 没 and 看看). A digit after a word picks one
of two HSK 2 words written the same way: 花1 (spend) or 花2 (flower), 过1 (guò) or 过2 (guo), and
点2 (to order). The spaces and digits are removed from the Chinese shown on cards and from the
audio text. Pinyin is generated from the word lists, with the tone changes of 一 and 不.

The practice files are JSON lists of sections. Each section has a `title`, its `items`, and
optionally `pictures` (choices are emoji) and shared `choices` that its five items use once each.
Every section but the last has five items; the last is everyday reading. An item has an `id`, the
`text` (turns or lines separated by ` / `, with the question last), its own `choices` unless the
section shares them, the `answer` letter, a `topic` and a `why` explanation. Sections whose title
contains "Listening" play their text as audio, alternating the two voices, instead of showing it.

Keep the first field in each grammar or vocabulary-in-context row and the `id` on
each practice question when editing or reordering. Anki uses these IDs to keep review history
with the original cards. Give new entries unique IDs.

The build checks everything before it makes audio, and replaces the existing deck only after the
new package is complete.

### Make the audio

The audio comes from [Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS), an open model (Apache 2.0)
that runs on your own computer, so the clips can be shared freely. The build uses the
`Qwen3-TTS-12Hz-1.7B-CustomVoice` model with two of its built-in voices: Serena reads every word
and tone syllable, and Serena and Uncle_Fu take turns on sentences and dialogues. Every clip is
read with the same instruction to speak standard Mandarin slowly and clearly (`INSTRUCT` in
`src/build.py`).

Each clip's file name is a hash of the model, voice, instruction and text. The build reuses a clip
when its file exists and only makes the missing ones, so new or changed Chinese text needs new
audio. That needs Python 3.12 and, in practice, an NVIDIA GPU with 8 GB of memory and a current
driver (tested on Linux with an RTX 4070 Laptop GPU):

```
uv run --no-project -p 3.12 --with-requirements requirements.txt --with-requirements requirements-audio.txt src/build.py
```

The first run downloads the model, about 4.5 GB, into the Hugging Face cache (`~/.cache/huggingface`).
A clip takes about 2 seconds, so a new sentence takes seconds and all 1,392 clips about 45 minutes.
Clips are saved one by one, so a stopped run picks up where it left off. The build decodes greedily,
which keeps lone syllables short and clean, and tries again with sampling when a clip comes out cut
off or far too long. A GPU can still produce slightly different audio for the same text, so a
rebuild does not reproduce the saved clips bit for bit; that is why the clips are kept in git.

After changing text or audio settings:

1. List the clips nothing uses any more, then delete them with `git rm`:
   `uv run --no-project --with-requirements requirements.txt python scripts/unused_audio.py`
2. Check that the package matches the sources (0 differing notes, 0 missing or unused clips):
   `uv run --no-project --with-requirements requirements.txt python scripts/check_package.py`
3. List word and tone clips worth listening to. A speech recognizer transcribes each clip, and the
   script lists the ones it heard with other sounds or tones:
   `uv run --no-project -p 3.12 --with-requirements requirements.txt --with-requirements requirements-audio.txt python scripts/check_audio.py`
   Add `--retake` to give each listed clip up to 8 new takes and keep the first one the recognizer
   hears right; the saved clips went through this. The recognizer is weak on lone syllables, so
   most clips still listed afterwards are fine. Listen to them; if a lone character is read wrong,
   add the word to `NO_WORD_AUDIO` in `src/build.py`. Its card then plays only the sentence.
   Characters with two readings, such as 还, 长 and 教, are already there.

## Report a mistake

The sentences, translations and questions were written for this deck, and not all of them have been
checked by a native speaker. The audio is synthetic and can misread a word. If you find a mistake,
please open an issue with the card's text.

## License

The code is under the MIT License, and the deck content (the files in `data/`, `audio/` and
`build/`) under CC BY-SA 4.0. See `LICENSE` and `ATTRIBUTION.md`.
