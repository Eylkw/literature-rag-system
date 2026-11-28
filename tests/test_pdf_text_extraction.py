import os
import tempfile
import unittest
from unittest import mock

import PyPDF2

from pageindex.utils import ensure_extractable_pdf_text
from pageindex.client import PageIndexClient


class PdfTextExtractionTests(unittest.TestCase):
    def test_textless_pdf_reports_ocr_actionable_error(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            pdf_path = os.path.join(tmpdir, "blank.pdf")
            writer = PyPDF2.PdfWriter()
            writer.add_blank_page(width=200, height=200)
            with open(pdf_path, "wb") as f:
                writer.write(f)

            with self.assertRaisesRegex(ValueError, "PDF 文本抽取为空.*OCR"):
                ensure_extractable_pdf_text(pdf_path)

    def test_textless_pdf_can_use_ocr_page_texts(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            pdf_path = os.path.join(tmpdir, "scan.pdf")
            writer = PyPDF2.PdfWriter()
            writer.add_blank_page(width=200, height=200)
            with open(pdf_path, "wb") as f:
                writer.write(f)

            with mock.patch(
                "pageindex.utils.ocr_pdf_page_texts",
                return_value=[{"page": 1, "content": "OCR 识别文本", "source": "ocr"}],
            ):
                pages = ensure_extractable_pdf_text(pdf_path, allow_ocr=True)

            self.assertEqual(pages[0]["content"], "OCR 识别文本")
            self.assertEqual(pages[0]["source"], "ocr")

    def test_pdf_index_passes_ocr_pages_to_pageindex(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            workspace = os.path.join(tmpdir, "workspace")
            os.makedirs(workspace)
            pdf_path = os.path.join(tmpdir, "scan.pdf")
            writer = PyPDF2.PdfWriter()
            writer.add_blank_page(width=200, height=200)
            with open(pdf_path, "wb") as f:
                writer.write(f)

            ocr_pages = [{"page": 1, "content": "OCR 识别文本", "source": "ocr"}]
            with mock.patch("pageindex.client.ensure_extractable_pdf_text", return_value=ocr_pages):
                with mock.patch(
                    "pageindex.client.page_index",
                    return_value={"doc_name": "scan.pdf", "doc_description": "", "structure": []},
                ) as index_mock:
                    doc_id = PageIndexClient(workspace=workspace).index(pdf_path)

            kwargs = index_mock.call_args.kwargs
            self.assertEqual(kwargs["page_list"][0][0], "OCR 识别文本")
            with open(os.path.join(workspace, f"{doc_id}.json"), "r", encoding="utf-8") as f:
                doc = __import__("json").load(f)
            self.assertEqual(doc["pages"][0]["content"], "OCR 识别文本")
            self.assertEqual(doc["text_source"], "ocr")
            with open(os.path.join(workspace, "_meta.json"), "r", encoding="utf-8") as f:
                meta = __import__("json").load(f)
            self.assertEqual(meta[doc_id]["text_source"], "ocr")


if __name__ == "__main__":
    unittest.main()
