from pathlib import Path
import tempfile
import unittest

from super_pdf_compressor.cli import format_bytes, iter_inputs, output_for, parse_args
from super_pdf_compressor.ghostscript import CompressionOptions, build_command


class CliTests(unittest.TestCase):
    def test_format_bytes(self):
        self.assertEqual(format_bytes(512), "512 B")
        self.assertEqual(format_bytes(2048), "2.0 KB")

    def test_iter_inputs_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.pdf").write_bytes(b"%PDF")
            (root / "b.txt").write_text("ignore", encoding="utf-8")
            self.assertEqual(iter_inputs(root, recursive=False), [root / "a.pdf"])

    def test_output_for_single_file(self):
        args = parse_args(["in.pdf", "-o", "out.pdf"])
        self.assertEqual(output_for(Path("in.pdf"), args, multiple=False), Path("out.pdf"))

    def test_build_command_contains_profile_and_output(self):
        command = build_command(
            "gs",
            Path("input.pdf"),
            Path("output.pdf"),
            CompressionOptions(profile="screen", color_dpi=72, grayscale=True),
        )
        self.assertIn("-dPDFSETTINGS=/screen", command)
        self.assertIn("-dColorImageResolution=72", command)
        self.assertIn("-sColorConversionStrategy=Gray", command)
        self.assertIn("-sOutputFile=output.pdf", command)


if __name__ == "__main__":
    unittest.main()
