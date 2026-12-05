import contextlib
import io
import json
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

from groundcheck.cases import EXAMPLES_DIR
from groundcheck.cli import main
from groundcheck.server import Handler

REF_PATH = str(EXAMPLES_DIR / "acme_policy.md")


def run_cli(*argv: str) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
        code = main(list(argv))
    return code, buf.getvalue()


class Cli(unittest.TestCase):
    def test_demo_passes_its_own_checks(self):
        code, out = run_cli("demo")
        self.assertEqual(code, 0)
        self.assertIn("example cases behave as expected", out)

    def test_check_exit_codes(self):
        ok, _ = run_cli("check", "-r", REF_PATH, "--answer-text", "Gift cards are non-refundable.")
        bad, _ = run_cli("check", "-r", REF_PATH, "--answer-text", "Gift cards can be refunded.")
        forced, _ = run_cli("check", "-r", REF_PATH, "--answer-text", "Gift cards can be refunded.", "--exit-zero")
        self.assertEqual((ok, bad, forced), (0, 1, 0))

    def test_json_output(self):
        _, out = run_cli("check", "-r", REF_PATH, "--answer-text", "We ship to PO boxes.", "-f", "json")
        data = json.loads(out)
        self.assertEqual(data["claims"][0]["verdict"], "CONTRADICTED")

    def test_missing_file_is_a_clean_error(self):
        code, _ = run_cli("check", "-r", "/nonexistent.txt", "--answer-text", "hi")
        self.assertEqual(code, 2)

    def test_answer_from_file(self):
        with TemporaryDirectory() as d:
            p = Path(d, "answer.txt")
            p.write_text("Standard shipping takes 3 to 5 business days.", encoding="utf-8")
            code, _ = run_cli("check", "-r", REF_PATH, "-a", str(p))
            self.assertEqual(code, 0)


class Server(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def post(self, payload):
        req = urllib.request.Request(self.base + "/api/check", json.dumps(payload).encode(),
                                     {"Content-Type": "application/json"})
        return urllib.request.urlopen(req)

    def test_index_and_examples(self):
        self.assertIn(b"Groundcheck", urllib.request.urlopen(self.base + "/").read())
        examples = json.loads(urllib.request.urlopen(self.base + "/api/examples").read())
        self.assertGreaterEqual(len(examples), 3)

    def test_check_endpoint(self):
        with self.post({"reference": "Gift cards are non-refundable.", "answer": "Gift cards can be refunded."}) as r:
            data = json.loads(r.read())
        self.assertEqual(data["summary"]["overall"], "FAIL")

    def test_validation_errors_are_400(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self.post({"reference": "", "answer": "x"})
        self.assertEqual(ctx.exception.code, 400)


if __name__ == "__main__":
    unittest.main()
