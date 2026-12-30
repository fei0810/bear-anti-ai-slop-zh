"""Regression checks for real Markdown and source-preservation failure modes."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import lint_zh


class ProseChecks(unittest.TestCase):
    def assert_clean(self, text):
        self.assertEqual(lint_zh.check_text(text), ([], []))

    def test_bold_and_emphasis_are_not_english(self):
        self.assert_clean("**核心目标**：在 Q4 完成验证。\n*重点*是可核验。\n__核心__条件保持。")

    def test_rendered_spacing_is_still_checked(self):
        errors, hints = lint_zh.check_text("**API**调用需要检查。")
        self.assertFalse(errors)
        self.assertIn("spacing", [x[1] for x in hints])

    def test_heading_is_checked(self):
        errors, hints = lint_zh.check_text("# 检查API阀值")
        self.assertTrue(errors)
        self.assertIn("spacing", [x[1] for x in hints])

    def test_identifiers_and_paths_are_preserved(self):
        self.assert_clean("保留 sample_id、config.yaml、user_id 和 /tmp/cache.json。")

    def test_inline_json_is_not_prose(self):
        self.assert_clean('请求内容为 {"id": "abc", "data": [{"api_version": 2}]}。')

    def test_inline_code_multiple_backticks(self):
        self.assert_clean("保留 `api` 与 ``字段 `id` 原样``。")

    def test_fence_length_and_character(self):
        self.assert_clean("````text\nAPI阀值\n```\n仍然是API阀值\n~~~\n````\n正文正常。")

    def test_yaml_frontmatter_is_metadata(self):
        self.assert_clean("---\nname: api\ndescription: 原始API阀值\n---\n正文正常。")

    def test_horizontal_rule_does_not_hide_document(self):
        errors, _ = lint_zh.check_text("---\n部署阀值。\n---")
        self.assertTrue(errors)

    def test_source_quote_is_preserved(self):
        self.assert_clean("> 原文：检查API阀值。\n> 保留样例。\n正文正常。")

    def test_comments_and_reference_targets(self):
        self.assert_clean("<!-- API阀值\n保留原始API\n-->正文正常。\n[ref]: https://example.org/api")

    def test_link_label_is_checked_but_url_is_not(self):
        errors, hints = lint_zh.check_text("[检查API阀值](https://example.org/api?user_id=2)。")
        self.assertTrue(errors)
        self.assertIn("spacing", [x[1] for x in hints])
        self.assertFalse(any(x[1] == "case" for x in hints))

    def test_plain_text_typo_is_error(self):
        errors, _ = lint_zh.check_text("部署前确认阀值。")
        self.assertEqual(len(errors), 1)

    def test_professional_words_require_judgment(self):
        errors, hints = lint_zh.check_text("分子对齐后检查相关性。")
        self.assertFalse(errors)
        self.assertIn("wording", [x[1] for x in hints])
        self.assertFalse(any(x[1] == "reference" for x in hints))

    def test_sequence_hint_is_specific_to_procedures(self):
        sentence = "先核对条件，然后执行操作。"
        self.assertFalse(lint_zh.check_text(sentence)[1])
        self.assertIn("sequence", [x[1] for x in lint_zh.check_text(sentence, "procedure")[1]])

    def test_cli_json_and_read_only_behavior(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.md"
            original = "# 标题\n**核心目标**：保留 sample_id。\n"
            path.write_text(original, encoding="utf-8")
            result = subprocess.run([sys.executable, str(Path(__file__).with_name("lint_zh.py")), str(path), "--json"], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["errors"], 0)
            self.assertEqual(path.read_text(encoding="utf-8"), original)


if __name__ == "__main__":
    unittest.main()
