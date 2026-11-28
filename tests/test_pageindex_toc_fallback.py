import asyncio
import importlib
import unittest
from types import SimpleNamespace
from unittest import mock

page_index_module = importlib.import_module("pageindex.page_index")


class PageIndexTocFallbackTests(unittest.TestCase):
    def test_meta_processor_falls_back_when_toc_transformer_returns_invalid_json(self):
        page_list = [("第一页 OCR 文本", 10), ("第二页 OCR 文本", 10)]
        opt = SimpleNamespace(model="test-model", toc_check_page_num=2)

        with mock.patch.object(
            page_index_module,
            "process_toc_with_page_numbers",
            side_effect=KeyError("table_of_contents"),
        ):
            with mock.patch.object(
                page_index_module,
                "process_toc_no_page_numbers",
                side_effect=KeyError("table_of_contents"),
            ):
                with mock.patch.object(
                    page_index_module,
                    "process_no_toc",
                    return_value=[{"title": "OCR", "physical_index": 1}],
                ) as no_toc_mock:
                    with mock.patch.object(
                        page_index_module,
                        "verify_toc",
                        new=mock.AsyncMock(return_value=(1.0, [])),
                    ):
                        result = asyncio.run(
                            page_index_module.meta_processor(
                                page_list,
                                mode="process_toc_with_page_numbers",
                                toc_content="损坏目录",
                                toc_page_list=[0],
                                opt=opt,
                            )
                        )

        self.assertEqual(result, [{"title": "OCR", "physical_index": 1}])
        self.assertTrue(no_toc_mock.called)


if __name__ == "__main__":
    unittest.main()
