from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi import HTTPException

from super_pdf_compressor.ghostscript import CompressionOptions, CompressionResult
from super_pdf_compressor.web import Job, delete_job, download_job, jobs, process_job, safe_filename


class WebTests(unittest.TestCase):
    def tearDown(self):
        for job_id in list(jobs):
            delete_job(job_id)

    def test_safe_filename_removes_path_and_symbols(self):
        self.assertEqual(safe_filename("../../mi:archivo.pdf"), "mi_archivo.pdf")

    def test_safe_filename_adds_pdf_extension(self):
        self.assertEqual(safe_filename("documento"), "documento.pdf")

    def test_process_job_deletes_original_immediately(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            input_path = root / "input.pdf"
            output_path = root / "output.pdf"
            input_path.write_bytes(b"%PDF-original")
            job = Job("job-process", "test.pdf", input_path, output_path, "ebook", 100)
            jobs[job.id] = job

            def fake_compress(*args, **kwargs):
                output_path.write_bytes(b"small")
                return CompressionResult(input_path, output_path, 100, 5, ["gs"])

            with patch("super_pdf_compressor.web.compress_pdf", side_effect=fake_compress):
                process_job(job.id, CompressionOptions())

            self.assertFalse(input_path.exists())
            self.assertTrue(output_path.exists())
            self.assertEqual(jobs[job.id].status, "done")

    def test_download_is_claimed_only_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            input_path = root / "input.pdf"
            output_path = root / "output.pdf"
            output_path.write_bytes(b"%PDF-result")
            job = Job("job-download", "test.pdf", input_path, output_path, "ebook", 100, status="done")
            jobs[job.id] = job

            response = download_job(job.id)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(jobs[job.id].status, "downloading")
            with self.assertRaises(HTTPException):
                download_job(job.id)


if __name__ == "__main__":
    unittest.main()
