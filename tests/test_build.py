import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from src import build


class BuildTests(TestCase):
    def test_sentence_checks_marked_words(self):
        self.assertEqual(build.split("我 是 学生。"), ["我", "是", "学生", "。"])
        self.assertEqual(build.pinyin("我 没 吃 早饭。"), "Wǒ méi chī zǎofàn.")
        with self.assertRaisesRegex(ValueError, "猫咪"):
            build.split("他 喜欢 猫咪 吗？")
        self.assertEqual(build.split("他 回来 了 吗？"), ["他", "回来", "了", "吗", "？"])
        self.assertEqual(build.plain("这些 花2 真 漂亮！"), "这些花真漂亮！")

    def test_sentence_tones_use_context(self):
        for text, expected in [
            ("你 想 不 想 看 电影？", "Nǐ xiǎng bu xiǎng kàn diànyǐng?"),
            ("一 月 一 号。", "Yī yuè yī hào."),
            ("一 二 三。", "Yī èr sān."),
            ("一 百 块。", "Yì bǎi kuài."),
            ("二 零 二 一 年。", "Èr líng èr yī nián."),
            ("我 住 了 一 年。", "Wǒ zhù le yì nián."),
            ("二 零 一 一 年。", "Èr líng yī yī nián."),
            ("一 个。", "Yí gè."),
            ("不 是。", "Bú shì."),
            ("他 对 我 说：“谢谢！”", 'Tā duì wǒ shuō: "Xièxie!"'),
            ("米饭：三 元", "Mǐfàn: sān yuán"),
            ("我 想 一 想。", "Wǒ xiǎng yi xiǎng."),
            ("你 去 过2 中国 吗？", "Nǐ qù guo Zhōngguó ma?"),
            ("学校 后 面 是 我 家。", "Xuéxiào hòumiàn shì wǒ jiā."),
            ("我 想 吃 面条儿。", "Wǒ xiǎng chī miàntiáor."),
        ]:
            with self.subTest(text=text):
                self.assertEqual(build.pinyin(text), expected)

    def test_tone_pairs_count_syllables(self):
        self.assertEqual(build.tone_pair("桌子"), ("1 + neutral", "zhuozi"))
        self.assertEqual(build.tone_pair("一点儿"), ("4 + 3", "yidianr"))
        self.assertEqual(build.tone_pair("女儿"), ("3 + 2", "nü'er"))
        with self.assertRaisesRegex(ValueError, "two-syllable"):
            build.tone_pair("这儿")

    def test_rebuild_replaces_short_audio_and_keeps_other_files(self):
        clip = b"x" * 900
        with TemporaryDirectory() as folder:
            audio = Path(folder)
            (audio / "empty.mp3").touch()
            (audio / "cached.mp3").write_bytes(clip)
            (audio / "recording.mp3").write_bytes(b"my recording")
            clips = {"empty.mp3": ("你好", build.FEMALE), "cached.mp3": ("好", build.FEMALE)}
            speak = Mock(return_value=clip)
            with patch.object(build, "AUDIO", audio), patch.object(build, "CLIPS", clips):
                build.make_audio(speak)
            speak.assert_called_once_with("你好", build.FEMALE)
            self.assertEqual((audio / "empty.mp3").read_bytes(), clip)
            self.assertEqual((audio / "recording.mp3").read_bytes(), b"my recording")
            self.assertEqual(sorted(p.name for p in audio.iterdir()), ["cached.mp3", "empty.mp3", "recording.mp3"])

    def test_receptive_cards_and_grammar_note_update(self):
        original_rows = build.rows

        def edit_sentence(name, fields, **kwargs):
            rows = original_rows(name, fields, **kwargs)
            if name == "grammar.txt":
                key, pattern, why, sentence, translation = rows[0]
                rows[0] = key, pattern, why, sentence.removesuffix("。") + "！", translation
            return rows

        with (TemporaryDirectory() as folder, patch.object(build, "OUT", Path(folder) / "test.apkg"),
              patch.object(build, "rows", side_effect=edit_sentence),
              patch.object(build, "make_audio"), patch.object(build, "write_package") as package):
            package.side_effect = lambda path, decks: path.touch()
            build.main()
        decks = package.call_args.args[1]
        self.assertEqual(len(decks), 5)
        self.assertEqual(sum(len(note.cards) for deck in decks for note in deck.notes), 2243)
        self.assertFalse(any(note.guid.startswith("hsk1-2025-guide-") for deck in decks for note in deck.notes))
        notes = {note.guid: note for note in decks[0].notes}
        vocabulary = notes["hsk1-2025-你好"]
        self.assertEqual([template["name"] for template in vocabulary.model.templates], ["Read", "Listen"])
        listening = vocabulary.model.templates[1]["qfmt"]
        self.assertIn("{{WordAudio}}", listening)
        self.assertIn("{{SentenceAudio}}", listening)
        self.assertNotIn("{{Meaning}}", listening)
        self.assertNotIn("{{Hint}}", vocabulary.model.templates[0]["qfmt"])
        self.assertIn("{{Sentence}}", vocabulary.model.templates[0]["qfmt"])  # Kaishi-style front
        self.assertIn("{{Hint}}", vocabulary.model.templates[0]["afmt"])
        self.assertEqual(notes["hsk1-2025-context-turn-on"].fields[3], "请开一下电视。")
        grammar = notes["hsk1-2025-g-我哥哥不是医生。"]
        self.assertEqual(grammar.fields[0], "我哥哥不是医生！")
        self.assertEqual([template["name"] for template in grammar.model.templates], ["Listen", "Read"])
        self.assertIn("{{Sentence}}", grammar.model.templates[1]["qfmt"])
        self.assertNotIn("{{Translation}}", grammar.model.templates[1]["qfmt"])
        self.assertIn("a few", notes["hsk1-2025-几"].fields[2])
        self.assertEqual(notes["hsk1-2025-context-acceptable"].fields[2], "acceptable or good enough")
        self.assertEqual(notes["hsk1-2025-g-at-a-time"].fields[0], "我们在下午三点上课。")
        self.assertFalse(any(guid.startswith("hsk1-2025-use-") for guid in notes))  # the deck is receptive only
        self.assertIn("èr líng èr yī nián", notes["hsk1-2025-g-calendar-year"].fields[1])
        character_deck = next(deck for deck in decks if deck.name.endswith("Characters"))
        characters = {note.fields[0]: note for note in character_deck.notes}
        self.assertEqual(set(characters), {char for _, (char,) in build.level_rows("characters.txt", 1)})
        self.assertIn("觉得 · juéde", characters["觉"].fields[1])
        self.assertIn("睡觉 · shuìjiào", characters["觉"].fields[1])
        self.assertNotIn("红茶", characters["茶"].fields[1])  # HSK 1 characters show HSK 1 words only
        self.assertIn("HSK2", characters["绿"].tags)
        self.assertIn("留学", characters["留"].fields[1])
        level_two = notes["hsk2-2025-过2"]
        self.assertEqual((level_two.fields[0], level_two.fields[4]), ("过", "你去<b>过</b>中国吗？"))
        self.assertIn("HSK2", level_two.tags)
        first_level_two = notes["hsk2-2025-姓"].due
        self.assertTrue(all(note.due < first_level_two for note in notes.values()
                            if note.model == build.WORD and "HSK1" in note.tags))

    def test_practice_covers_all_exam_parts_and_tasks(self):
        practice = list(build.practice_notes())
        exam = [note for is_mock, note in practice if is_mock]
        self.assertEqual([int(note.fields[0]) for note in exam], list(range(1, 41)))
        self.assertEqual(len({note.fields[1] for note in exam}), 8)
        self.assertEqual(len({tag for note in exam for tag in note.tags if tag.startswith("task-")}), 15)
        for note in exam[:20]:
            _, _, question, audio, _, _, _, transcript, _ = note.fields
            self.assertFalse(question)
            self.assertTrue(transcript)
            halfway = len(audio) // 2
            self.assertTrue(audio and audio[:halfway] == audio[halfway:])
        self.assertTrue(all(note.fields[2] and not note.fields[3] for note in exam[20:]))
        self.assertIn("Zhè shì ＿＿ de shǒujī?", exam[30].fields[2])
        self.assertEqual(sum(not is_mock for is_mock, _ in practice), 8)

    def test_hsk2_practice_follows_hsk1(self):
        practice = list(build.practice_notes(2))
        exam = [note for is_mock, note in practice if is_mock]
        self.assertEqual([int(note.fields[0]) for note in exam], list(range(1, 51)))
        self.assertTrue(all(note.fields[3] for note in exam[:25]))  # listening plays audio
        self.assertFalse(any(note.fields[3] for note in exam[25:]))
        self.assertTrue(all("HSK2" in note.tags and note.guid.startswith("hsk2-") for _, note in practice))
        last_hsk1 = max(note.due for _, note in build.practice_notes(1))
        self.assertTrue(all(note.due > last_hsk1 for _, note in practice))
        self.assertEqual(sum(not is_mock for is_mock, _ in practice), 8)

    def test_shared_answers_stay_collapsed_until_section_key(self):
        exam = [note for is_mock, note in build.practice_notes() if is_mock]
        template = build.PRACTICE.templates[0]
        self.assertNotIn("{{SectionFeedback}}", template["qfmt"])
        self.assertIn("<details><summary>Review this question only</summary>", template["afmt"])
        for start in (10, 20, 25, 30):
            section = exam[start:start + 5]
            for note in section[:-1]:
                self.assertNotIn(note.fields[5], note.fields[8])
            for note in section:
                self.assertIn(f"{note.fields[0]}. {note.fields[5]}", section[-1].fields[8])
        self.assertFalse(exam[0].fields[8])

    def test_practice_id_follows_the_question_when_reordered(self):
        sections = json.loads((build.DATA / "practice.json").read_text(encoding="utf-8"))
        items = sections[0]["items"]
        items[0], items[1] = items[1], items[0]
        with TemporaryDirectory() as folder, patch.object(build, "DATA", Path(folder)):
            (build.DATA / "practice.json").write_text(json.dumps(sections), encoding="utf-8")
            first, second = [note for _, note in build.practice_notes()][:2]
        self.assertEqual((first.guid, first.fields[0]), ("hsk1-2025-exam-practice-2", "1"))
        self.assertEqual((second.guid, second.fields[0]), ("hsk1-2025-exam-practice-1", "2"))
        self.assertIn("苹果", second.fields[7])

    def test_required_content_fails_before_generation(self):
        with TemporaryDirectory() as folder, patch.object(build, "DATA", Path(folder)):
            (build.DATA / "words.txt").write_text("我||hint|我 是 学生。|I am a student.\n", encoding="utf-8")
            with patch.object(build, "make_audio") as make_audio:
                with self.assertRaisesRegex(ValueError, r"words.txt:1: field 2 is required"):
                    build.main()
                make_audio.assert_not_called()

    def test_tone_word_must_be_in_vocabulary(self):
        original_rows = build.rows

        def typo(name, fields, **kwargs):
            rows = original_rows(name, fields, **kwargs)
            return [("ni", "nǐ", "3", "你", "你好吗")] if name == "tones.txt" else rows

        with patch.object(build, "rows", side_effect=typo), patch.object(build, "make_audio"):
            with self.assertRaisesRegex(ValueError, "tones.txt: '你好吗' is not in words.txt"):
                build.main()

    def test_duplicate_notes_fail_before_generation(self):
        original_rows = build.rows

        def duplicate_tone(name, fields, **kwargs):
            rows = original_rows(name, fields, **kwargs)
            return rows + rows[:1] if name == "tones.txt" else rows

        with (patch.object(build, "rows", side_effect=duplicate_tone),
              patch.object(build, "make_audio") as make_audio):
            with self.assertRaisesRegex(ValueError, "duplicate note ID.*ni3"):
                build.main()
            make_audio.assert_not_called()

    def test_packaging_error_preserves_existing_deck(self):
        def fail(*args):
            raise OSError("simulated packaging error")

        with TemporaryDirectory() as folder:
            out = Path(folder) / "test.apkg"
            out.write_bytes(b"existing deck")
            with (patch.object(build, "OUT", out), patch.object(build, "make_audio"),
                  patch.object(build.ZipFile, "write", side_effect=fail)):
                with self.assertRaisesRegex(OSError, "simulated packaging error"):
                    build.main()
            self.assertEqual(out.read_bytes(), b"existing deck")
            self.assertEqual(list(out.parent.iterdir()), [out])
