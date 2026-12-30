"""Exercise the integrated CLI from a working directory outside the skill."""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

RUNNER = Path(__file__).resolve().with_name("check_writing.py")
EXT = ("--report", "--audience", "external")
CITE = ("--report", "--verify-quotes", "--quote-source", "来源.txt")


def cite(quote, path="来源.txt"):
    return f"摘自 [来源]({path})\n\n```text\n{quote}\n```"


class IntegratedCLI(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name) / "文章"
        self.base.mkdir()
        (self.base / "来源.txt").write_text("初测通过。复测失败。", encoding="utf-8")

    def run_check(self, body, *flags, expected=0, use_file=False):
        if use_file:
            (self.base / "测试稿.md").write_text(body, encoding="utf-8")
        file = "测试稿.md" if use_file else "-"
        p = subprocess.run(
            [sys.executable, "-B", str(RUNNER), file, *flags],
            input=None if use_file else body,
            cwd=self.base,
            encoding="utf-8",
            capture_output=True,
            check=False,
        )
        self.assertEqual(p.returncode, expected, p.stderr + p.stdout[:600])
        if expected == 2:
            return {}
        r = json.loads(p.stdout)
        self.assertTrue(r["text_checks_only"] and r["manual_required"])
        self.assertEqual(r["automated_passed"], expected == 0)
        self.assertEqual(bool(r["blocking"]), expected != 0)
        if "report" in r:
            self.assertEqual(r["report"]["passed"], r["automated_passed"])
        return r

    def test_hints_do_not_override_meaning(self):
        r = self.run_check("电路闭环测试还没完成。")
        self.assertTrue(r["STE"]["hints"])
        self.assertNotIn("report", r)

    def test_nested_procedure_and_indented_code(self):
        r = self.run_check("- 步骤\n    - 子项：检查API阀值", "--mode", "procedure", expected=1)
        self.assertEqual(r["STE"]["errors"][0][0], 2)
        self.run_check("    - 执行阀值", "--mode", "procedure")
        self.run_check("```\n- 步骤\n    - 子项：检查API阀值\n```")

    def test_public_copy_and_custom_internal_names(self):
        self.run_check("对本团队的启发是精简表单。", *EXT, expected=1)
        self.run_check("这条建议会融入产品内置功能。", *EXT, expected=1)
        self.run_check("庭院计划周五开放。", "--public", "--forbid-terms", "庭院计划", expected=1)
        self.run_check("庭院周五开放。", "--public", "--forbid-terms", "庭院计划")
        self.run_check("这篇文章对我的启发很大。", "--public")

    def test_options(self):
        self.run_check("请看。", "--audience", "rd", expected=2)
        self.run_check("请看。", *EXT, "--card", expected=2)
        self.run_check("请看。", "--report", "--feedback", expected=2)
        self.run_check(" ", expected=2)

    def test_length_is_not_card_structure(self):
        r = self.run_check("这周没有进行测试，尚无复测记录。" * 9, "--report", "--card", expected=1)
        self.assertIn("card_two_choices", r["blocking"])
        self.assertIn("card_report_link", r["blocking"])

    def test_list_paragraph(self):
        self.run_check("- **关键结论。**" + "今天起风了。" * 55, "--report", expected=1)
        self.run_check("- 甲。\n- 乙。", "--report")

    def test_protected_quote(self):
        self.run_check("> 原文写的是“阀值”。", "--report")
        self.run_check("> `/Users/example/files`", *EXT, expected=1)

    def test_bold_paragraph(self):
        self.run_check("**关键判断。**" + "今天起风了。" * 55, "--report", expected=1)

    def test_heading_status(self):
        r = self.run_check("# 这是测试长度超过十六个汉字的一段标题", "--report", expected=1)
        self.assertIn("long_heading", r["blocking"])

    def test_table_without_outer_pipes(self):
        self.run_check(
            "甲|乙|丙|丁|戊|己\n---|---|---|---|---|---\n甲|乙|丙|丁|戊|己", "--report", expected=1
        )

    def test_public_raw_text(self):
        for s in [
            "`/Users/example/a.md`",
            "```\n内部评分 78 分\n```",
            "<!-- 内部评分 80 -->",
            "---\nfile: /home/example/doc\n---\n材料。",
            "文件在 file:///资料中。",
        ]:
            with self.subTest(s=s):
                r = self.run_check(s, *EXT, expected=1)
                self.assertTrue(r["public_scan"])
                self.assertNotIn("/Users/example/", json.dumps(r, ensure_ascii=False))

    def test_public_blog_is_not_report(self):
        r = self.run_check("上周是我第一次来。", "--public")
        self.assertNotIn("report", r)
        self.run_check("<!-- 青瓦计划 -->", "--public", "--forbid-terms", "青瓦计划", expected=1)
        self.run_check("外部说明里写了 API_KEY=" + "x" * 18, "--public", expected=1)

    def test_public_links(self):
        (self.base / "笔记.md").write_text("笔记", encoding="utf-8")
        self.run_check("[笔记](笔记.md)", *EXT, expected=1)
        self.run_check("[来源](https://example.org/article)", *EXT)
        self.run_check("[内部](http://example.org)", *EXT, expected=1)

    def test_large_image(self):
        (self.base / "样例.webp").write_bytes(bytes(209000))
        self.run_check("![样例](样例.webp)", "--report", expected=1)

    def test_feedback_uses_its_own_scope(self):
        self.run_check("你可以看看。", *EXT)
        self.run_check("你可以看看。", *EXT, "--feedback", expected=1)
        opening = "试用时，填完表单后能看见哪些地方还没有填对，原来填好的内容都还在。输入日期、地址和邮编时，页面会分别显示出错的字段，用户可以只改其中一处。"
        closing = "如果上传失败后仍能看见已经填好的内容，用户就可以直接更换附件再试一次。下次验证时，可以在提交前后各检查一次，确认重新上传后不需要从头填表。"
        body = opening + "\n\n1. 建议注明附件大小。\n2. 建议在出错后保留附件。\n\n" + closing
        self.run_check(body, *EXT, "--feedback")
        self.run_check(body.replace("2.", "3."), *EXT, "--feedback", expected=1)

    def test_quotes_are_ordered(self):
        self.run_check(cite("初测通过。[...]复测失败。"), *CITE, use_file=True)
        self.run_check(cite("复测失败。[...]初测通过。"), *CITE, expected=1)
        self.run_check(cite("初测通过。[...]初测通过。"), *CITE, expected=1)

    def test_quote_permissions(self):
        self.run_check(cite("初测通过。"), "--report", expected=1)
        outside = self.base.parent / "另处.txt"
        outside.write_text("初测通过。", encoding="utf-8")
        self.run_check(cite("初测通过。", "../另处.txt"), *CITE, expected=1)
        (self.base / "跳转.txt").symlink_to(outside)
        self.run_check(cite("初测通过。", "跳转.txt"), *CITE, expected=1)

    def test_incomplete_quotes(self):
        first = cite("初测通过。")
        r = self.run_check(first + "\n\n摘自 [来源](来源.txt)\n复测通过。", *CITE, expected=1)
        self.assertEqual(r["report"]["expected_quotes"], 2)
        self.assertEqual(r["report"]["verified_quotes"], 1)
        self.run_check(first[:-3], *CITE, expected=1)
        self.run_check("原话「初测通过。」", *CITE, expected=1)

    def test_stdin_base(self):
        external_dir = self.base / "原件"
        external_dir.mkdir()
        (external_dir / "来源.txt").write_text("这回通过了。", encoding="utf-8")
        self.run_check(cite("这回通过了。"), *CITE, "--base-dir", "原件")
        self.run_check(cite("这回通过了。"), *CITE, "--base-dir", "原件", use_file=True, expected=2)

    def test_rd_quotes_and_zero(self):
        self.run_check(cite("初测通过。"), *CITE, "--audience", "rd")
        self.run_check(cite("初测通过。"), *CITE, "--audience", "rd", "--code-policy", "zero", expected=1)

    def test_rd_defaults_and_code(self):
        self.run_check("请查看 `mode` 参数。", "--report", "--audience", "rd", expected=1)
        self.run_check("请查看 `mode` 参数。", "--report", "--audience", "rd", "--code-policy", "technical")

    def test_authorized_source_only(self):
        from unittest.mock import patch

        import check_writing
        import delivery_checks

        policy = check_writing.checker("reporting", "check_report")
        # The file exists inside the folder, but was not separately approved.
        with patch.object(Path, "read_text", side_effect=AssertionError("意外读取")):
            counts, issues = delivery_checks.excerpts(cite("初测通过。"), self.base, policy, True, [])
        self.assertEqual(counts["verified"], 0)
        self.assertIn((1, "quote_source_not_approved"), issues)
        self.run_check(cite("初测通过。"), *EXT, "--verify-quotes", expected=2)
        self.run_check(cite("初测通过。"), "--report", "--verify-quotes", expected=1)

    def test_sample_and_score(self):
        for flags in [EXT, ("--public",)]:
            r = self.run_check("本次找到入口的有 83/100 名受访者，占 83%。", *flags)
            self.assertFalse(r["public_scan"])
            self.run_check("公开样本命中 83/100（83.0%）。", *flags)
            for detail in [
                "83/100。",
                "得分为83/100分。",
                "评委打分 8.5/10。",
                "已删除内部评分（原为 78 分）。",
                "有 83/100 名受访者提交了问卷。内部评分 75/100。",
                "本次只有 83/100。",
            ]:
                self.run_check(detail, *flags, expected=1)
            self.run_check("已删除内部评分。", *flags)

    def test_scientific_names_and_codes(self):
        self.run_check("维生素 B1 与补体 C3，以及 L2 正则化。", *EXT, "--strict")
        self.run_check("维生素 B1 和补体 C3 属于 B2 组。", *EXT, "--strict", expected=1)
        self.run_check("函数的单调性与双臂临床试验。", *EXT, "--strict")
        self.run_check("先按双臂做分列桶。", *EXT, "--strict", expected=1)

    def test_correct_calendar_and_real_typo(self):
        self.run_check("编辑在次日回了信。", "--report")
        self.run_check("编辑在次日回了信，请在次核对。", "--report", expected=1)
        r = self.run_check("阀值错误。", "--report", expected=1)
        self.assertEqual(json.dumps(r).count('"typo"'), 1)

    def test_omission_and_change_of_polarity(self):
        (self.base / "来源.txt").write_text("初测通过。更换了样本。复测未通过。", encoding="utf-8")
        r = self.run_check(cite("初测通过。……复测未通过。"), *CITE)
        self.assertEqual(r["fenced_quotes"]["omissions"], [1])
        for mark in ("……", "[...]"):
            r = self.run_check(cite("复测" + mark + "通过。"), *CITE, expected=1)
            self.assertIn("quote_omits_condition", r["blocking"])
        self.run_check(cite("复测未通过。……初测通过。"), *CITE, expected=1)
        self.run_check(cite("复测未通过。……复测未通过。"), *CITE, expected=1)

    def test_inline_map(self):
        note = "请检查阀值。"
        (self.base / "原始记录.txt").write_text(note + "内部评分 78 分。", encoding="utf-8")
        mapping = self.base / "核对.json"
        data = {"line": 1, "index": 1, "source": "原始记录.txt"}
        mapping.write_text(json.dumps([data]))
        flags = ("--quote-map", str(mapping))
        claim = "记录员写道「" + note + "」"
        self.run_check(claim, *EXT, expected=1)
        self.run_check(claim, "--public", *flags)
        self.run_check(claim, "--report", "--audience", "rd", *flags)
        r = self.run_check(claim, *EXT, *flags)
        self.assertEqual(r["inline_quotes"]["verified"], 1)
        self.assertNotIn("原始记录", json.dumps(r, ensure_ascii=False))
        for body in [
            claim + "请布署。",
            claim + "「第二处」",
            claim.replace("阀", "阈"),
            claim.replace(note, "内部评分 78 分。"),
        ]:
            self.run_check(body, *EXT, *flags, expected=1)
        for bad in [
            [],
            [data, data],
            [dict(data, line=3)],
            [dict(data, index=True)],
            [dict(data, source="../原始记录.txt")],
        ]:
            mapping.write_text(json.dumps(bad))
            self.run_check(claim, *EXT, *flags, expected=1)

    def test_manual_sensitivity_and_invalid_map(self):
        (self.base / "清单.json").write_text("null")
        self.run_check("他说「好」。", "--quote-map", "清单.json", expected=1)
        self.run_check("正文。<!-- 春季代号 -->", "--report", "--forbid-terms", "春季代号", expected=1)
        self.run_check("检索接口返回 HTTP 429。", "--report", expected=1)
        self.run_check("检索接口返回 HTTP 429。", "--report", "--audience", "rd")
        self.run_check("本次共检索 429 本书。", "--report")

    def test_ends_of_appendices(self):
        for heading in ("## 附录", "## 六、附录", "## 3. 附录"):
            appendix = heading + "\n\n### 记录\n\nTask 1 数据。\n\n" + "本次记录。" * 70
            r = self.run_check(appendix, *EXT)
            self.assertNotIn("internal_shorthand", str(r))
            r = self.run_check(appendix + "\n\n## 结论\n\nB2 组。", *EXT)
            self.assertIn("internal_shorthand", str(r))
            self.run_check(appendix + "\n\n## 后续安排\n\n" + "今天起风了。" * 55, *EXT, expected=1)
            self.run_check(appendix + "\n\n内部评分 79 分。", *EXT, expected=1)
        self.run_check("```\n## 附录\n```\n\n" + "今天起风了。" * 55, "--report", expected=1)

    def test_tables_and_tails(self):
        self.run_check("甲 | 乙\n---|---\n甲 | 乙 | 丙", "--report", expected=1)
        self.run_check("甲 | 乙\n---|---\n甲 | 乙", "--report")
        link = "- 测试结果 [甲](https://example.org/a) · [乙](https://example.org/b)\n"
        self.run_check(link, "--report")
        self.run_check(link * 2, "--report", expected=1)
        self.run_check("## 附录\n\n" + link * 2, "--report")

    def test_complete_example(self):
        guide = (RUNNER.parents[1] / "references/feedback.md").read_text(encoding="utf-8")
        body = guide.split("## 完整的对外反馈\n", 1)[1].split("\n## ", 1)[0].strip()
        for heading in ("", "# 试用反馈\n", "# 试用反馈\n\n"):
            self.run_check(heading + body, *EXT, "--feedback")
        self.run_check(body.split("\n\n", 1)[1], *EXT, "--feedback", expected=1)
        self.run_check(body.rsplit("\n\n", 1)[0], *EXT, "--feedback", expected=1)
        self.run_check(body.replace("2. ", "3. "), *EXT, "--feedback", expected=1)

    def test_source_links_and_local_addresses(self):
        self.run_check("口径摘自 [年报](https://example.org/a.pdf)。", *EXT)
        self.run_check("参见 [原文](https://example.org/a)。", "--public")
        for url in [
            "https://localhost:8443/a",
            "https://127.0.0.1/a",
            "https://10.0.0.1/a",
            "https://reports.internal/a",
            "https://[::1]/a",
            "https://service.local/a",
        ]:
            self.run_check("[文档](" + url + ")", *EXT, expected=1)
            self.run_check("请看 " + url, "--public", expected=1)
        r = self.run_check("这是“检查”。", *EXT, expected=1)
        self.assertTrue(any("直角引号" in x.get("message", "") for x in r["report"]["errors"]))

    def test_alternative_fence_and_continuation(self):
        for ticks in ("````", "~~~"):
            self.run_check(cite("初测通过。……复测失败。").replace("```", ticks), *CITE)
        self.run_check("- 记录结果\n    第二行检查阀值。", "--mode", "procedure", expected=1)
        self.run_check("- 记录结果\n\n    第二行检查阀值。", "--mode", "procedure")
        self.run_check("### 附录口径\n\n" + "天气晴朗。" * 70, "--report", expected=1)

    def test_heading_numbers_and_scope(self):
        self.run_check("## （一）" + "书" * 16, "--report")
        self.run_check("## （一）" + "书" * 17, "--report", expected=1)
        self.run_check("内部打分 85 分。", *EXT, expected=1)
        self.run_check("评委给分 38/50。", *EXT, expected=1)
        self.run_check("我们见过 38/50 位参与者。", *EXT)
        self.run_check("这台电脑的 L2 缓存。", *EXT, "--strict")
        self.run_check(
            "## 附录\n\n甲|乙|丙|丁|戊|己\n---|---|---|---|---|---\n甲|乙|丙|丁|戊|己",
            "--report",
            expected=1,
        )

    def test_feedback_and_card_boundaries(self):
        guide = (RUNNER.parents[1] / "references/feedback.md").read_text(encoding="utf-8")
        body = guide.split("## 完整的对外反馈\n", 1)[1].split("\n## ", 1)[0].strip()
        self.run_check("# 报名表\n\n## 试用反馈\n" + body, *EXT, "--feedback")
        self.run_check(body.replace("2. ", "> 2. "), *EXT, "--feedback", expected=1)
        r = self.run_check("内部签核专用。\n\n[完整报告](#本页)", "--report", "--card", expected=1)
        self.assertIn("card_report_link", r["blocking"])


if __name__ == "__main__":
    unittest.main()
