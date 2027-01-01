import contextlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from jsontidy.cli import InvalidJSON, MAX_DEPTH, MAX_INPUT, main, read_json, render


class JsonTidyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.input = self.root / "input.json"
        self.output = self.root / "output.json"

    @staticmethod
    def decode(data):
        return read_json(io.BytesIO(data))

    def run_cli(self, args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(args)
        return code, out.getvalue(), err.getvalue()

    def test_pretty_and_compact(self):
        obj = self.decode(b'{"b":[1,true,null],"a":"x"}')
        self.assertEqual(render(obj), '{\n  "b": [\n    1,\n    true,\n    null\n  ],\n  "a": "x"\n}\n')
        self.assertEqual(render(obj, compact=True), '{"b":[1,true,null],"a":"x"}\n')

    def test_sort_recursive(self):
        obj = self.decode(b'{"b":{"z":1,"a":2},"a":0}')
        self.assertEqual(render(obj, compact=True, sort_keys=True), '{"a":0,"b":{"a":2,"z":1}}\n')

    def test_preserve_numeric_spelling_and_precision(self):
        raw = b'[-0,1.2300,1e999,1E-999,1234567890123456789012345678901234567890]'
        self.assertEqual(render(self.decode(raw), compact=True).encode(), raw + b"\n")

    def test_large_integer(self):
        raw = b"8"*5000
        self.assertEqual(render(self.decode(raw)).encode(), raw+b"\n")

    def test_scalar_and_unicode(self):
        self.assertEqual(render(self.decode('"😀"'.encode("utf-8"))), '"\\ud83d\\ude00"\n')
        self.assertEqual(render(self.decode(b"true")), "true\n")
        self.assertEqual(render(self.decode(b'"\\ud83d\\ude00"')), '"\\ud83d\\ude00"\n')

    def test_empty_containers(self):
        self.assertEqual(render(self.decode(b"[]")), "[]\n")
        self.assertEqual(render(self.decode(b"{}")), "{}\n")

    def test_reject_duplicates_nested_and_equivalent(self):
        for raw in (b'{"secret":1,"secret":2}', b'{"nested":{"x":1,"x":2}}', b'{"a":1,"\\u0061":2}'):
            with self.subTest(raw=raw), self.assertRaisesRegex(InvalidJSON, "duplicate object key"):
                self.decode(raw)

    def test_reject_nonfinite(self):
        for raw in (b"NaN", b"Infinity", b"-Infinity", b'{"n":NaN}'):
            with self.subTest(raw=raw), self.assertRaisesRegex(InvalidJSON, "nonfinite"):
                self.decode(raw)

    def test_reject_invalid_json(self):
        for raw in (b"", b"1 2", b"[1,]", b"{/*comment*/}", b"01", b"+1", b"1.", b".1", b'{"x":"bad\x01"}', b'{"x":1}\x00'):
            with self.subTest(raw=raw), self.assertRaises(InvalidJSON):
                self.decode(raw)

    def test_reject_invalid_utf8_bom_surrogates(self):
        for raw in (b'{"x":"\xff"}', b"\xef\xbb\xbf{}", b'"\\ud800"', b'{"\\udfff":1}'):
            with self.subTest(raw=raw), self.assertRaises(InvalidJSON):
                self.decode(raw)

    def test_depth_boundary_and_strings(self):
        valid = b"["*MAX_DEPTH + b'"}]]{{"' + b"]"*MAX_DEPTH
        self.decode(valid)
        with self.assertRaisesRegex(InvalidJSON, "nesting exceeds"):
            self.decode(b"["*(MAX_DEPTH+1)+b"0"+b"]"*(MAX_DEPTH+1))
        self.decode(b'["escaped \\"[[[[", "backslash \\\\"]')

    def test_input_output_limits(self):
        with self.assertRaisesRegex(InvalidJSON, "input exceeds"):
            self.decode(b" "*(MAX_INPUT+1))
        with patch("jsontidy.cli.MAX_OUTPUT", 10), self.assertRaisesRegex(InvalidJSON, "output exceeds"):
            render(self.decode(b'{"hello":"world"}'))

    def test_error_message_no_raw_values(self):
        self.input.write_bytes(b'{"privateKEY":"privateVALUE", "privateKEY":2}')
        code, out, err = self.run_cli(["validate", str(self.input)])
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertNotIn("privateKEY", err)
        self.assertNotIn("privateVALUE", err)
        self.input.write_bytes(b'{"privateKEY":"privateVALUE" garbage}')
        code, out, err = self.run_cli(["validate", str(self.input)])
        self.assertEqual(code, 1)
        self.assertIn("line 1, column ", err)
        self.assertNotIn("privateVALUE", err)

    def test_cli_no_clobber_and_new_output(self):
        self.input.write_text('{"demo":1}', encoding="utf-8")
        code, out, err = self.run_cli(["format", str(self.input), "--output", str(self.output)])
        self.assertEqual((code,out,err), (0,"",""))
        previous = self.output.read_bytes()
        self.input.write_text('{"demo":2}', encoding="utf-8")
        self.assertEqual(self.run_cli(["format", str(self.input), "--output", str(self.output)])[0], 2)
        self.assertEqual(self.output.read_bytes(), previous)

    def test_invalid_input_does_not_create_output(self):
        self.input.write_text("invalid", encoding="utf-8")
        self.assertEqual(self.run_cli(["format", str(self.input), "--output", str(self.output)])[0], 1)
        self.assertFalse(self.output.exists())

    def test_missing_input(self):
        self.assertEqual(self.run_cli(["validate", str(self.input)])[0], 2)

    def test_stdin(self):
        with patch("sys.stdin", io.TextIOWrapper(io.BytesIO(b'{"k":2}'), encoding="utf-8")):
            self.assertEqual(self.run_cli(["format", "--compact"]), (0,'{"k":2}\n',""))

    def test_bad_arguments_safe(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as status:
            main(["private-argument"])
        self.assertEqual(status.exception.code, 2)
        self.assertNotIn("private-argument", err.getvalue())


if __name__ == "__main__":
    unittest.main()
