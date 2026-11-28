import os
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(__file__))
sys.path.insert(0, ROOT)

from pageindex.utils import ConfigLoader


class ConfigLoaderEnvTests(unittest.TestCase):
    def test_model_env_overrides_yaml_and_uses_openai_provider_prefix(self):
        with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as config_file:
            config_file.write(
                'model: "openai/original-model"\n'
                'retrieve_model: "openai/original-model"\n'
                "toc_check_page_num: 20\n"
                "max_page_num_each_node: 10\n"
                "max_token_num_each_node: 20000\n"
                'if_add_node_id: "yes"\n'
                'if_add_node_summary: "yes"\n'
                'if_add_doc_description: "no"\n'
                'if_add_node_text: "no"\n'
            )
            config_path = config_file.name

        with patch.dict(os.environ, {"MODEL": "deepseek-v4-flash"}, clear=False):
            config = ConfigLoader(config_path).load({})

        try:
            self.assertEqual(config.model, "openai/deepseek-v4-flash")
        finally:
            os.unlink(config_path)


if __name__ == "__main__":
    unittest.main()
