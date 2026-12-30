"""Read one UTF-8 file or stdin and run the bundled writing checks."""

import argparse
import importlib.util
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "references"


def checker(section, name):
    path = ROOT / section / "scripts" / (name + ".py")
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", help="稿件路径或 -（标准输入）")
    parser.add_argument("--base-dir", type=Path, help="标准输入的相对链接与获准证据所在目录")
    parser.add_argument("--mode", choices=("document", "procedure"), default="document")
    parser.add_argument("--report", action="store_true", help="同时执行报告检查")
    parser.add_argument("--public", action="store_true", help="对公开文章、讲稿、消息等另查披露范围")
    parser.add_argument("--feedback", action="store_true", help="单独检查完整的对外反馈章节")
    parser.add_argument("--audience", choices=("internal", "rd", "external"))
    parser.add_argument("--code-policy", choices=("minimal", "zero", "technical"))
    parser.add_argument("--card", action="store_true")
    parser.add_argument("--strict", action="store_true", help="报告有 WARN 也返回非零")
    parser.add_argument("--verify-quotes", action="store_true", help="核对带来源的围栏摘录")
    parser.add_argument("--quote-map", type=Path, help="已核准的私下行内引文清单，用于「」原话")
    parser.add_argument(
        "--quote-source", action="append", default=[], help="获准读取的围栏原件相对路径，可多次指定"
    )
    parser.add_argument("--forbid-terms", help="额外禁用词，用逗号分隔")
    args = parser.parse_args()
    if not args.report and any(
        (
            args.audience,
            args.code_policy,
            args.card,
            args.strict,
            args.verify_quotes,
            args.feedback,
            args.forbid_terms is not None and not args.public,
        )
    ):
        parser.error("报告选项需同时指定 --report，防止漏检。")
    if args.card and args.audience not in (None, "internal"):
        parser.error("签核卡仅供内部签核，请与其他版本分开检查。")
    if args.public and args.report and args.audience != "external":
        parser.error("对外报告要指定 --report --audience external，文章和讲稿可单独用 --public。")
    if args.feedback and args.audience != "external":
        parser.error("--feedback 只用于 --report --audience external 的完整反馈章节。")
    if args.quote_source and not args.verify_quotes:
        parser.error("--quote-source 只与 --verify-quotes 一起使用。")
    if args.verify_quotes and args.audience == "external":
        parser.error("对外稿不从正文读取本地原件。请用另行核准的 --quote-map 或人工核对。")
    source = None if args.source == "-" else Path(args.source)
    if args.base_dir is not None and (source is not None or not args.base_dir.is_dir()):
        parser.error("--base-dir 仅用于标准输入，请指定实际稿件目录。")
    text = (
        sys.stdin.buffer.read().decode("utf-8-sig")
        if source is None
        else source.read_text(encoding="utf-8-sig")
    )
    if not text.strip():
        parser.error("稿件为空，无法检查。")
    import context_checks as ctx
    import delivery_checks as extra

    inline, problems, spans = (
        ctx.verify_inline(text, args.quote_map, source) if args.quote_map else ({}, [], {})
    )
    prose = ctx.prose_view(text, spans)
    errors, hints = checker("ste", "lint_zh").check_text(extra.nested_prose(prose), mode=args.mode)
    base = source.parent if source else (args.base_dir or Path.cwd())
    public = args.public or args.audience == "external"
    forbidden = [t.strip() for t in re.split("[,，]", args.forbid_terms or "") if t.strip()]
    checks = ["原意、归属、数字和承诺", "文体、读者与可读性"]
    results = {
        "STE": {"errors": errors, "hints": hints},
        "blocking": [],
        "text_checks_only": True,
        "manual_required": checks,
    }
    blocks = results["blocking"]
    if args.quote_map:
        results["inline_quotes"] = dict(inline, issues=problems)
        blocks.extend(code for _, code in problems)
        checks.append("对照行内引语的说话人和上下文，逐处确认省略没有改变原意")
    if hints:
        checks.append("逐条判断 STE 提示，核准专业用词及原话")
    if public or args.report:
        policy = checker("reporting", "check_report")
    if public:
        issues = ctx.scan_public(text, policy, forbidden, base)
        results["public_scan"] = issues
        if issues:
            blocks.append("对外内容含需核实的敏感信息或链接")
        checks.append("脱敏、截图与附件、链接能否公开访问、各方授权")
    if args.report:
        audience = args.audience or "internal"
        policy_name = args.code_policy or (
            "zero" if audience == "rd" and not args.verify_quotes else "minimal"
        )

        # The original scanner does not constrain source reads. The integration
        # instead verifies explicitly requested excerpts within the source folder.
        def scan(body):
            return policy.check_text(
                body,
                base_dir=base,
                file_label=args.source,
                audience=audience,
                code_policy=policy_name,
                card=args.card,
                verify_quotes=False,
                forbid_terms=forbidden,
            )

        report = scan(text)
        appendix, fenced = ctx.appendix_rows(text, policy)
        changes = ctx.contextualize(report, text, prose, policy, scan, appendix, public)
        if changes:
            results["context_review"] = changes
            checks.append("根据原件确认单独识别的比例、术语、日期或引语")
        ctx.deduplicate(report, errors, hints)
        results["report"] = report
        if args.verify_quotes and policy_name == "zero":
            blocks.append("纯文本不能使用围栏。保留原话，另行核对原件，不要更改受众或删掉原话。")
        allowed = {extra.confined(base, name) for name in args.quote_source}
        if source:
            allowed.discard(source.resolve())
        counts, issues = extra.excerpts(
            text, base, policy, args.verify_quotes and policy_name != "zero", allowed
        )
        if counts["expected"] or args.verify_quotes:
            results["fenced_quotes"] = counts
            checks.append("逐处还原省略内容，核对归属、否定、数值、条件和语境")
        if audience != "rd":
            issues.extend(
                (n, "retrieval_error")
                for n, line in enumerate(text.splitlines(), 1)
                if ctx.RETRIEVAL.search(line)
            )
        if not public and forbidden:
            issues.extend(
                (n, "forbid_term")
                for n, line in enumerate(text.splitlines(), 1)
                if any(t in line for t in forbidden)
                and not any(x["line"] == n and x["code"] == "forbid_term" for x in report["errors"])
            )
        report["verified_quotes"] = counts["verified"]
        report["expected_quotes"] = counts["expected"]
        if report["errors"]:
            blocks.append("report ERROR")
        for warning in report["warnings"]:
            if args.strict or warning["code"] in ("long_heading", "long_paragraph"):
                blocks.append(warning["code"])
        if report["warnings"]:
            checks.append("核实报告警告")
        seen = {r["code"] for r in report["errors"] + report["warnings"]}
        issues.extend(
            (n, k)
            for n, k in extra.document_structure(
                text, policy, base, appendix, fenced, args.card, args.feedback
            )
            if k not in seen or k not in ("trailing_links", "long_paragraph", "table_mismatch")
        )
        results["additional_checks"] = issues
        blocks.extend(code for _, code in issues)
        checks.append("开头的判断、关键依据和待定事项，内文引语与省略语境，图表与最终版式")
        if args.card:
            checks.append("指标、三条发现、对比表口径、签核含义与完整报告链接")
        if public and not args.feedback:
            checks.append("若包含完整对外反馈，另取该章加 --feedback 核对结构")
        if args.feedback:
            checks.append(
                "肯定有实测依据，建议按优先级排序，每条 1 至 2 句说清现象、影响和做法，末段有可观察变化且不代为承诺"
            )
        # Raw findings may contain path or identifier excerpts. Keep only their locations in public mode.
        if public:
            report["file"] = "<public>"
            for row in report["warnings"] + report["errors"]:
                row.pop("message", None)
                explanation = {
                    "curly_quote": "正文使用直角引号，原话另查。",
                    "long_heading": "标题去掉序号后最多 16 个汉字。",
                    "long_paragraph": "正文段落最多 260 个汉字。",
                    "typo": "核对这一行的用字，保留逐字原话。",
                    "internal_shorthand": "查明是专业名称还是内部代号。",
                    "table_mismatch": "核对这一行与表头的列数。",
                    "table_cols": "独立可读的表格最多 5 列。",
                }.get(row["code"])
                if explanation:
                    row["message"] = explanation
        report["native_passed"] = report.pop("passed")
    if errors:
        blocks.append("STE ERROR")
    if public:
        results["STE"] = {"errors": [row[:2] for row in errors], "hints": [row[:2] for row in hints]}
    if args.report:
        report["passed"] = not blocks
    results["blocking"] = list(dict.fromkeys(blocks))
    results["automated_passed"] = not blocks
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return int(bool(blocks))


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    try:
        sys.exit(main())
    except (OSError, UnicodeError):
        print("无法读取稿件、规范或原件，未完成检查。", file=sys.stderr)
        sys.exit(2)
