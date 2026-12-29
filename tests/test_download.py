"""Getting the model, without the internet."""
import hashlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from svara_fast import download


def large(path, data):
    return {"path": path, "size": len(data), "oid": "x", "lfs": {"oid": hashlib.sha256(data).hexdigest()}}


class Answer(io.BytesIO):
    status = 200


class Download(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def token(self, environment=None):
        return download.find_token(environment or {}, [self.folder])

    def test_token(self):
        with self.assertRaisesRegex(SystemExit, ".env"):
            self.token()
        (self.folder / ".env").write_text('# note\nHF_TOKEN = "hf_abc"\n', "utf-8")
        self.assertEqual(self.token(), "hf_abc")
        (self.folder / ".env").write_text("HF_TOKEN=abc\n", "utf-8-sig")
        self.assertEqual(self.token(), "hf_abc")
        self.assertEqual(self.token({"HF_TOKEN": " hf_other "}), "hf_other")

    def test_the_token_does_not_follow_to_another_server(self):
        with mock.patch("urllib.request.urlopen") as opened:
            download.ask("https://huggingface.co/x", "hf_secret")
        request = opened.call_args.args[0]
        self.assertNotIn("Authorization", request.headers)
        self.assertIn("Authorization", request.unredirected_hdrs)

    def test_a_file_is_checked_and_not_fetched_twice(self):
        file = large("onnx/a.bin", b"model")
        with mock.patch.object(download, "ask", return_value=Answer(b"model")) as ask:
            self.assertTrue(download.fetch(file, "t", self.folder))
            self.assertFalse(download.fetch(file, "t", self.folder))
        self.assertEqual(ask.call_count, 1)
        self.assertEqual((self.folder / "onnx/a.bin").read_bytes(), b"model")

    def test_a_wrong_file_is_never_put_in_place(self):
        with mock.patch.object(download, "ask", return_value=Answer(b"wrong")), self.assertRaises(SystemExit):
            download.fetch(large("a.bin", b"model"), "t", self.folder)
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_continues_where_it_stopped(self):
        (self.folder / "a.bin.part").write_bytes(b"mo")
        rest = Answer(b"del")
        rest.status = 206
        with mock.patch.object(download, "ask", return_value=rest) as ask:
            download.fetch(large("a.bin", b"model"), "t", self.folder)
        self.assertEqual(ask.call_args.args[2], 2)
        self.assertEqual((self.folder / "a.bin").read_bytes(), b"model")

    def test_a_complete_part_needs_no_connection(self):
        (self.folder / "a.bin.part").write_bytes(b"model")
        with mock.patch.object(download, "ask") as ask:
            download.fetch(large("a.bin", b"model"), "t", self.folder)
        ask.assert_not_called()
        self.assertEqual((self.folder / "a.bin").read_bytes(), b"model")

    def test_nothing_is_written_outside_the_folder(self):
        with self.assertRaisesRegex(SystemExit, "outside"):
            download.fetch(large("../a.bin", b"model"), "t", self.folder)


if __name__ == "__main__":
    unittest.main()
