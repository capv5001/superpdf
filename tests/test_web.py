import unittest

from super_pdf_compressor.web import safe_filename


class WebTests(unittest.TestCase):
    def test_safe_filename_removes_path_and_symbols(self):
        self.assertEqual(safe_filename("../../mi:archivo.pdf"), "mi_archivo.pdf")

    def test_safe_filename_adds_pdf_extension(self):
        self.assertEqual(safe_filename("documento"), "documento.pdf")


if __name__ == "__main__":
    unittest.main()
