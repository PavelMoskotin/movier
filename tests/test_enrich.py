import csv
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import enrich


class EnrichmentTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(dir=".")
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.images = self.root / "img"
        self.images.mkdir()
        self.data = self.root / "2025.txt"

    def test_only_short_unenriched_lines_without_posters_are_looked_up(self):
        existing = 'tt1234567,"A, title",2025,"One, Two"'
        original = (
            existing + "\r\n"
            "https://www.imdb.com/title/tt2345678/\n"
            "tt3456789\n"
            + "x" * 201 + " tt4567890\n"
            "tt5678901 and tt6789012\n"
        )
        self.data.write_bytes(original.encode())
        (self.images / "tt3456789.jpg").write_bytes(b"existing")
        with patch.object(enrich, "lookup", return_value=(
            ["tt2345678", 'A "quoted", title', "2025", "Actor One, Actor Two"],
            b"\xff\xd8\xffposter",
        )) as lookup:
            enrich.enrich_file(self.data, self.images, "secret")
            lookup.assert_called_once_with("tt2345678", "secret")
        lines = self.data.read_bytes().decode().split("\n")
        self.assertEqual(lines[0], existing + "\r")
        self.assertEqual(next(csv.reader([lines[1]])), [
            "tt2345678", 'A "quoted", title', "2025", "Actor One, Actor Two"
        ])
        self.assertEqual(lines[2:], original.split("\n")[2:])
        self.assertEqual((self.images / "tt2345678.jpg").read_bytes(), b"\xff\xd8\xffposter")
        with patch.object(enrich, "lookup") as lookup:
            enrich.enrich_file(self.data, self.images, "secret")
            lookup.assert_not_called()

    def test_failures_leave_original_line_retryable_without_leaking_key(self):
        self.data.write_text("tt1234567\n", encoding="utf-8")
        errors = io.StringIO()
        with patch.object(enrich, "lookup", side_effect=ValueError("secret")), \
                patch("sys.stderr", errors):
            enrich.enrich_file(self.data, self.images, "secret")
        self.assertNotIn("secret", errors.getvalue())
        self.assertEqual(self.data.read_text(encoding="utf-8"), "tt1234567\n")
        self.assertFalse((self.images / "tt1234567.jpg").exists())
        with patch.object(enrich, "lookup", return_value=(
            ["tt1234567", "Title", "2025", "Actor"], b"\xff\xd8\xff"
        )) as lookup:
            enrich.enrich_file(self.data, self.images, "secret")
            lookup.assert_called_once()
        self.assertEqual(self.data.read_text(encoding="utf-8"), "tt1234567,Title,2025,Actor\n")

    def test_legacy_csv_records_with_different_column_counts_are_preserved(self):
        records = [
            "tt1234567,Title",
            "tt1234567,Title,2025",
            "tt1234567,Title,2025,Actor,Extra",
            '"tt1234567","A, title"',
            "Title,tt1234567",
        ]
        self.data.write_text("\n".join(records) + "\n", encoding="utf-8")
        with patch.object(enrich, "lookup") as lookup:
            enrich.enrich_file(self.data, self.images, "secret")
            lookup.assert_not_called()
        self.assertEqual(self.data.read_text(encoding="utf-8"), "\n".join(records) + "\n")

    def test_data_write_failure_removes_new_poster_for_retry(self):
        self.data.write_text("tt1234567\n", encoding="utf-8")
        atomic_write = enrich.atomic_write

        def write(path, data):
            if path == self.data:
                raise OSError("disk error")
            atomic_write(path, data)

        with patch.object(enrich, "lookup", return_value=(
            ["tt1234567", "Title", "2025", "Actor"], b"\xff\xd8\xff"
        )), patch.object(enrich, "atomic_write", side_effect=write):
            with self.assertRaises(OSError):
                enrich.enrich_file(self.data, self.images, "secret")
        self.assertEqual(self.data.read_text(encoding="utf-8"), "tt1234567\n")
        self.assertFalse((self.images / "tt1234567.jpg").exists())

    def test_lookup_sanitizes_newlines_and_rejects_untrusted_poster(self):
        info = {
            "Response": "True", "imdbID": "tt1234567", "Title": "A\nTitle",
            "Year": "2025", "Actors": 'One,\r\n"Two"',
            "Poster": "https://m.media-amazon.com/poster.jpg",
        }
        with patch.object(enrich, "download", side_effect=[
            json.dumps(info).encode(), b"\xff\xd8\xffposter"
        ]) as download:
            fields, _ = enrich.lookup("tt1234567", "secret")
        self.assertEqual(fields, ["tt1234567", "A Title", "2025", 'One,  "Two"'])
        self.assertEqual(download.call_count, 2)
        for poster in (
            "http://m.media-amazon.com/poster.jpg",
            "https://m.media-amazon.com.evil.example/poster.jpg",
            "https://m.media-amazon.com@evil.example/poster.jpg",
            "https://m.media-amazon.com:444/poster.jpg",
        ):
            info["Poster"] = poster
            with self.subTest(poster=poster), \
                    patch.object(enrich, "download", return_value=json.dumps(info).encode()) as download:
                with self.assertRaises(ValueError):
                    enrich.lookup("tt1234567", "secret")
                download.assert_called_once()

    def test_lookup_rejects_invalid_response_and_non_jpeg(self):
        info = {
            "Response": "True", "imdbID": "tt1234567", "Title": "Title",
            "Year": "2025", "Actors": "Actor",
            "Poster": "https://m.media-amazon.com/poster.jpg",
        }
        with patch.object(enrich, "download", side_effect=[
            json.dumps(info).encode(), b"not an image"
        ]):
            with self.assertRaises(ValueError):
                enrich.lookup("tt1234567", "secret")
        with patch.object(enrich, "download", return_value=b'{"Response":"False"}'):
            with self.assertRaises(ValueError):
                enrich.lookup("tt1234567", "secret")


if __name__ == "__main__":
    unittest.main()
