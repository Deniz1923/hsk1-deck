from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from src import build


class AnkiImportTests(TestCase):
    def test_fresh_import_orders_cards(self):
        try:
            from anki.collection import Collection
            from anki.import_export_pb2 import ImportAnkiPackageOptions, ImportAnkiPackageRequest
        except ImportError:
            self.skipTest("Anki's Python package is required for the import test")

        def import_package(collection, path):
            collection.import_anki_package(ImportAnkiPackageRequest(
                package_path=str(path), options=ImportAnkiPackageOptions()))

        def cards(collection, guid):
            ids = collection.db.list(
                "select cards.id from cards join notes on cards.nid = notes.id where guid = ?", guid)
            result = [collection.get_card(card_id) for card_id in ids]
            return {card.template()["name"]: card for card in result}

        word, grammar = "hsk1-2025-老师", "hsk1-2025-g-我哥哥不是医生。"
        with TemporaryDirectory() as folder:
            path = Path(folder)
            current = path / "current.apkg"
            with patch.object(build, "OUT", current), patch.object(build, "make_audio"):
                build.main()

            with closing(Collection(str(path / "fresh.anki2"))) as fresh:
                import_package(fresh, current)
                self.assertEqual(fresh.card_count(), 2243)
                vocabulary, sentence = cards(fresh, word), cards(fresh, grammar)
                self.assertEqual(vocabulary["Listen"].due - vocabulary["Read"].due, build.SECOND_CARD_DELAY)
                self.assertEqual(sentence["Read"].due - sentence["Listen"].due, build.SECOND_CARD_DELAY)
