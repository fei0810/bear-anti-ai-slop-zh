"""Unit tests for check_report.py deterministic report gates."""

from __future__ import annotations

import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import check_report  # noqa: E402


class CheckReportTests(unittest.TestCase):
    def test_01_clean_internal_report_passes_zero_error_zero_warn(self) -> None:
        doc = (
            "# 论文检索工具横向对比报告\n\n"
            "报告版本：1.0 初稿\n"
            "评估对象：检索助手 A 与检索助手 B\n"
            "评测日期：2026-12-04\n\n"
            "**核心结论：** 在 14 道生物医学文献检索题中，检索助手 A 完整命中 11 题（78.6%），"
            "比默认工作区的 7 题（50.0%）高出 28.6 个百分点，且平均耗时缩短 32%。\n\n"
            "## 一、对比结果\n\n"
            "| 方案名称 | 命中题数 | 平均耗时 | 主要短板 |\n"
            "| --- | --- | --- | --- |\n"
            "| 默认工作区 | 7/14（50.0%） | 48.2 秒 | 跨篇数值对比容易漏掉附表条件 |\n"
            "| 检索助手 A | 11/14（78.6%） | 32.8 秒 | 遇到纯图片扫描页时漏检图表 |\n\n"
            "## 二、亮点拆解\n\n"
            "### 2.1 原页码核对机制\n\n"
            "检索助手 A 在返回每条结论前会回查原始页码与表格编号，14 题中仅出现 1 处页码偏差。\n"
        )
        res = check_report.check_text(doc)
        self.assertEqual(res["errors"], [])
        self.assertEqual(res["warnings"], [])
        self.assertTrue(res["passed"])

    def test_02_typos_emdash_curly_quotes_emoji_br_are_errors(self) -> None:
        doc = (
            "# 测试报告\n\n"
            "这里有一个阀值错误——而且混用了“弯引号”和表情 😀，表格里还塞了<br>标签。\n"
        )
        res = check_report.check_text(doc)
        codes = {e["code"] for e in res["errors"]}
        self.assertIn("typo", codes)
        self.assertIn("em_dash", codes)
        self.assertIn("curly_quote", codes)
        self.assertIn("emoji", codes)
        self.assertIn("raw_br", codes)

    def test_03_blockquote_exempts_style_but_catches_placeholder_and_leak(self) -> None:
        clean_quote = (
            "# 测试报告\n\n"
            "> 用户原话：请帮我检查这份稿件——看看“结论”有没有写错。\n\n"
            "正文保持干净表达，说明检查结果。\n"
        )
        res = check_report.check_text(clean_quote)
        self.assertEqual(res["errors"], [])

        leaky_quote = (
            "# 对外反馈报告\n\n"
            "> 内部记录：本题暂定 82/100，【待写说明】。\n"
        )
        res2 = check_report.check_text(leaky_quote, audience="external")
        codes = {e["code"] for e in res2["errors"]}
        self.assertIn("placeholder", codes)
        self.assertIn("external_leak", codes)

    def test_04_nested_fences_and_inline_code_do_not_false_trigger(self) -> None:
        doc = (
            "# 测试报告\n\n"
            "保留字段 `api_url` 与 ``包含 `阀值` 的原样字符串``。\n\n"
            "````markdown\n"
            "这里有——破折号和阀值\n"
            "```\n"
            "嵌套代码块里的“弯引号”和 😀\n"
            "````\n\n"
            "正文恢复正常检查。\n"
        )
        res = check_report.check_text(doc)
        self.assertEqual(res["errors"], [])

    def test_05_placeholders_and_empty_metadata_are_errors(self) -> None:
        doc = (
            "# <作品名称> 报告\n\n"
            "评测日期：XXX\n"
            "作品作者：\n\n"
            "正文残留【待写核心结论】。\n"
        )
        res = check_report.check_text(doc)
        ph_errors = [e for e in res["errors"] if e["code"] == "placeholder"]
        self.assertGreaterEqual(len(ph_errors), 4)

    def test_06_broken_links_images_and_colon_line_pseudo_links(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "exists.md").write_text("ok", encoding="utf-8")
            (root / "中文截图.png").write_bytes(b"png")
            doc = (
                "# 链接检查\n\n"
                "有效链接：[存在](exists.md)、[中文图](%E4%B8%AD%E6%96%87%E6%88%AA%E5%9B%BE.png)。\n"
                "失效链接：[缺失](missing.md)、![缺图](./img/nope.png)、[伪行号](exists.md:12)。\n"
            )
            res = check_report.check_text(doc, base_dir=root)
            broken = [e for e in res["errors"] if e["code"] == "broken_link"]
            self.assertEqual(len(broken), 3)

    def test_07_table_column_limit_and_mismatch(self) -> None:
        doc = (
            "# 表格检查\n\n"
            "| 列一 | 列二 | 列三 | 列四 | 列五 | 列六 |\n"
            "| --- | --- | --- | --- | --- | --- |\n"
            "| 1 | 2 | 3 | 4 | 5 | 6 |\n\n"
            "| 对象 | 结论 | 备注 |\n"
            "| --- | --- | --- |\n"
            "| 方案一 | 通过 |\n"
        )
        res = check_report.check_text(doc, max_cols=5)
        codes = [e["code"] for e in res["errors"]]
        self.assertIn("table_cols", codes)
        self.assertIn("table_mismatch", codes)

    def test_08_minimal_code_policy_backtick_rules(self) -> None:
        doc = (
            "# `BadTitle` 报告\n\n"
            "评测模型：`DeepSeek-V4`\n\n"
            "耗时 `52.8 秒`，得分 `16.5/20`，模型 `Kimi K3` 表现稳定。\n"
        )
        res = check_report.check_text(doc, code_policy="minimal")
        err_codes = {e["code"] for e in res["errors"]}
        warn_codes = {w["code"] for w in res["warnings"]}
        self.assertIn("title_backtick", err_codes)
        self.assertIn("meta_backtick", err_codes)
        self.assertIn("noisy_backtick", warn_codes)

    def test_09_zero_code_policy_rejects_backticks_fences_and_backslashes(self) -> None:
        doc = (
            "# 研发兼容说明\n\n"
            "请检查 `config.json` 与 C:\\temp 路径。\n\n"
            "```text\n"
            "log line\n"
            "```\n"
        )
        res = check_report.check_text(doc, audience="rd", code_policy="zero")
        zc = [e for e in res["errors"] if e["code"] == "zero_code"]
        self.assertGreaterEqual(len(zc), 3)

    def test_10_external_audience_blocks_internal_leaks_and_paths(self) -> None:
        doc = (
            "# 外部反馈报告\n\n"
            "本项目内部参考分 83/100，默认 B 档，含单点提名，详见评委 1 分钟决策卡。\n"
            "对本团队的启发很大，建议拆解合入，原件见 [日志](./evidence/run.json) 或 [本地](file:///Users/example/a.md)。\n"
            "宿主机路径 /Users/example/secret/file.txt 不应出现。请您知悉。\n"
        )
        res = check_report.check_text(doc, audience="external")
        err_codes = {e["code"] for e in res["errors"]}
        warn_codes = {w["code"] for w in res["warnings"]}
        self.assertIn("external_leak", err_codes)
        self.assertIn("private_path", err_codes)
        self.assertIn("tone_nin", warn_codes)

    def test_11_card_mode_length_bounds(self) -> None:
        too_short = "# 决策卡\n\n内容太短。\n"
        res_short = check_report.check_text(too_short, card=True)
        self.assertIn("card_length", {e["code"] for e in res_short["errors"]})

        too_long = "# 决策卡\n\n" + ("这是一段用于测试长度超限的决策卡片正文内容。" * 45) + "\n"
        res_long = check_report.check_text(too_long, card=True)
        self.assertIn("card_length", {e["code"] for e in res_long["errors"]})

        ok_card = (
            "# 一分钟决策卡\n\n"
            + ("本轮对比验证了新版本检索流程在 14 道生物医学题上的准确率与耗时表现，建议先在小范围团队内试用后再全面放开。" * 6)
            + "\n"
        )
        res_ok = check_report.check_text(ok_card, card=True)
        self.assertEqual(res_ok["errors"], [])

    def test_12_verify_quotes_matches_verbatim_and_catches_tampering(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "orig.txt").write_text(
                "第一行原始输出内容。\n第二行详细计算结果：平均偏差 0.12%。\n第三行最终结论确认通过。\n",
                encoding="utf-8",
            )
            good_doc = (
                "# 原件核验通过示例\n\n"
                "摘自 [orig.txt](./orig.txt)：\n\n"
                "```text\n"
                "第一行原始输出内容。\n"
                "...\n"
                "第三行最终结论确认通过。\n"
                "```\n"
            )
            res_good = check_report.check_text(good_doc, base_dir=root, verify_quotes=True)
            self.assertEqual(res_good["errors"], [])
            self.assertEqual(res_good["verified_quotes"], 1)

            bad_doc = (
                "# 原件篡改示例\n\n"
                "摘自 [orig.txt](./orig.txt)：\n\n"
                "```text\n"
                "第一行被改写过的虚假输出内容。\n"
                "```\n"
            )
            res_bad = check_report.check_text(bad_doc, base_dir=root, verify_quotes=True)
            self.assertIn("quote_verify", {e["code"] for e in res_bad["errors"]})

    def test_13_long_paragraph_and_jargon_warn_and_strict_fails(self) -> None:
        long_para = "本轮测试围绕文献核对与表格复算展开。" * 16  # > 260 chars
        doc = (
            "# 密度与黑话测试\n\n"
            f"{long_para}\n\n"
            "这套方案实现了端到端闭环赋能，并坐实了撞墙早退问题。\n"
        )
        res = check_report.check_text(doc)
        self.assertEqual(res["errors"], [])
        warn_codes = {w["code"] for w in res["warnings"]}
        self.assertIn("long_paragraph", warn_codes)
        self.assertIn("jargon", warn_codes)

        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp) / "warn_doc.md"
            p.write_text(doc, encoding="utf-8")
            script = pathlib.Path(__file__).with_name("check_report.py")
            r_normal = subprocess.run([sys.executable, str(script), str(p)], capture_output=True, text=True)
            r_strict = subprocess.run(
                [sys.executable, str(script), str(p), "--strict"], capture_output=True, text=True
            )
            self.assertEqual(r_normal.returncode, 0)
            self.assertEqual(r_strict.returncode, 1)

    def test_14_trailing_link_chain_spam_is_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "a.md").write_text("a", encoding="utf-8")
            (root / "b.md").write_text("b", encoding="utf-8")
            doc = (
                "# 工单链接测试\n\n"
                "第一段说明了结果情况。[记录甲](a.md) · [记录乙](b.md)\n\n"
                "第二段说明了另一项结果。[记录甲](a.md)｜[记录乙](b.md)\n"
            )
            res = check_report.check_text(doc, base_dir=root)
            self.assertIn("trailing_links", {e["code"] for e in res["errors"]})

    def test_15_custom_forbid_terms_is_error(self) -> None:
        doc = "# 盲评检查\n\n松溪样本在第三题表现更好。\n"
        res = check_report.check_text(doc, forbid_terms=["松溪", "白榆"])
        self.assertIn("forbid_term", {e["code"] for e in res["errors"]})

    def test_16_reader_shorthand_warns_in_heading_and_summary(self) -> None:
        doc = "# Task 1 与 B1 对比总结\n\n首轮结果显示 C1 到 C3 全部命中。\n"
        res = check_report.check_text(doc)
        self.assertIn("internal_shorthand", {w["code"] for w in res["warnings"]})

    def test_17_technical_code_policy_lifts_backtick_cap(self) -> None:
        many_spans = " ".join(f"`param_{i}`" for i in range(45))
        doc = f"# 技术接口规范\n\n支持以下参数：{many_spans}。\n"
        res_min = check_report.check_text(doc, code_policy="minimal")
        res_tech = check_report.check_text(doc, code_policy="technical")
        self.assertIn("backtick_overload", {e["code"] for e in res_min["errors"]})
        self.assertEqual(res_tech["errors"], [])

    def test_18_cli_json_and_read_only_guarantee(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp) / "sample.md"
            original = "# 阶段进展报告\n\n本次验证覆盖 12 份样本，通过率达到 91.7%。\n"
            p.write_text(original, encoding="utf-8")
            script = pathlib.Path(__file__).with_name("check_report.py")
            proc = subprocess.run(
                [sys.executable, str(script), str(p), "--json"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertTrue(payload["passed"])
            self.assertEqual(payload["error_count"], 0)
            self.assertEqual(p.read_text(encoding="utf-8"), original)


    def test_19_standalone_images_not_counted_as_trailing_links(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            for idx in range(6):
                (root / f"img_{idx}.png").write_bytes(b"png")
            lines = ["# 图集说明\n"]
            for idx in range(6):
                lines.append(f"![实测界面截图 {idx}](./img_{idx}.png)\n")
                lines.append(f"第 {idx} 张截图展示了正常渲染效果。\n")
            res = check_report.check_text("\n".join(lines), base_dir=root)
            self.assertEqual(res["errors"], [])
            self.assertEqual(res["warnings"], [])

    def test_20_external_disclaimer_negation_not_false_positive(self) -> None:
        doc = "# 对外反馈索引\n\n本合集仅包含实测过程与改法建议，不含任何内部规划、内部评分及定档信息。\n"
        res = check_report.check_text(doc, audience="external")
        self.assertEqual(res["errors"], [])

    def test_21_long_heading_warns(self) -> None:
        doc = (
            "# 简短报告标题\n\n"
            "## 一、行业现状全景\n\n"
            "### 1.1 这个三级标题故意写得非常非常长且带有额外解释说明内容\n\n"
            "正文简洁说明。\n"
        )
        res = check_report.check_text(doc, max_heading_chars=16)
        self.assertEqual(res["errors"], [])
        self.assertIn("long_heading", {w["code"] for w in res["warnings"]})

    def test_22_weird_gate_jargon_and_raw_enums_warn(self) -> None:
        doc = (
            "# 靶点评估\n\n"
            "经确定性硬门禁与双时间截点检查，原始账本与核验账本显示迟到回填 1 条。\n\n"
            "建议: VALIDATE，复核: unreviewed_live_run，模式: assess。\n"
        )
        res = check_report.check_text(doc)
        self.assertEqual(res["errors"], [])
        codes = {w["code"] for w in res["warnings"]}
        self.assertIn("jargon", codes)
        self.assertIn("raw_enum", codes)

    def test_23_new_jargon_and_unoptimized_image_warns(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "big.png").write_bytes(b"x" * (210 * 1024))
            (root / "huge.webp").write_bytes(b"w" * (520 * 1024))
            doc = (
                "# 配图与用词检查\n\n"
                "先从共享母舰下钻查看双轨结果。\n\n"
                "![大图](./big.png)\n\n"
                "![超大图](./huge.webp)\n"
            )
            res = check_report.check_text(doc, base_dir=root)
            self.assertEqual(res["errors"], [])
            codes = {w["code"] for w in res["warnings"]}
            self.assertIn("jargon", codes)
            self.assertIn("unoptimized_image", codes)
            self.assertIn("oversized_image", codes)


if __name__ == "__main__":
    unittest.main()
