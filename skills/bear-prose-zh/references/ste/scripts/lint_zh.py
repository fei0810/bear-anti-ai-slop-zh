#!/usr/bin/env python3
"""Read-only Chinese prose checks for Markdown and plain text, using only stdlib.

ERROR covers likely typos. HINT covers choices that require context.
This tool does not compare revisions or verify meaning, facts, or completeness.
"""
import argparse
import json
import re
from pathlib import Path

TYPO = {
    "阀值": "阈值", "布署": "部署", "做为": "作为", "回朔": "回溯",
    "反回": "返回", "embeding": "embedding",
}
CASE = {
    "id": "ID", "url": "URL", "api": "API", "json": "JSON", "http": "HTTP",
    "ai": "AI", "llm": "LLM", "python": "Python", "nodejs": "Node.js",
    "github": "GitHub", "javascript": "JavaScript", "typescript": "TypeScript",
    "yaml": "YAML", "websocket": "WebSocket", "postgresql": "PostgreSQL",
}
JARGON = ["赋能", "抓手", "闭环", "沉淀", "对齐", "拉通", "打通", "透传",
          "落盘", "收口", "势能", "心智", "赛道", "洞察", "一站式", "链路", "兜底"]
CJK = r"\u4e00-\u9fff"
FENCE = re.compile(r"^\s{0,3}(?:(?:[-+*]|\d+[.)])\s+)?(`{3,}|~{3,})(.*)$")
INLINE_CODE = re.compile(r"(`+)(.+?)\1")
LINK = re.compile(r"!?\[([^\]\n]*)\]\((?:[^()\n]|\([^()\n]*\))*\)")
URL = re.compile(r"(?:https?://|mailto:)[^\s<>\u4e00-\u9fff，。；！？（）]+")
IDENTIFIER = re.compile(
    r"(?<![A-Za-z0-9_])(?:[A-Za-z][A-Za-z0-9]*[_./][A-Za-z0-9_./-]+"
    r"|--[A-Za-z][A-Za-z0-9_-]*)(?![A-Za-z0-9_])"
)
SPACE_GAP = re.compile(rf"[{CJK}][A-Za-z0-9]|[A-Za-z0-9][{CJK}]")


def mask_json(line):
    """Ignore valid inline JSON objects/arrays, including nested values."""
    decoder = json.JSONDecoder()
    cursor = 0
    while cursor < len(line):
        hit = re.search(r"[\[{]", line[cursor:])
        if not hit:
            break
        start = cursor + hit.start()
        try:
            value, length = decoder.raw_decode(line[start:])
        except ValueError:
            cursor = start + 1
            continue
        if isinstance(value, (dict, list)):
            line = line[:start] + " " * length + line[start + length:]
        cursor = start + length
    return line


def prose_line(line):
    line = INLINE_CODE.sub(" ", line)
    line = mask_json(line)
    line = LINK.sub(lambda m: m.group(1), line)
    line = re.sub(r"\[([^\]]+)\]\[[^\]]*\]", r"\1", line)
    line = URL.sub(" ", line)
    line = IDENTIFIER.sub(" ", line)
    line = re.sub(r"<[^>]+>", "", line)
    line = re.sub(r"(\*{1,3}|_{1,3})(?=\S)(.+?)(?<=\S)\1", r"\2", line)
    line = re.sub(r"~~(.+?)~~", r"\1", line)
    line = re.sub(r"^\s{0,3}(?:#{1,6}\s+|[-+*]\s+(?:\[[ xX]\]\s+)?)", "", line)
    return line


def prose_lines(text):
    lines = text.lstrip("\ufeff").splitlines()
    front_end = -1
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() in ("---", "..."):
                if any(re.match(r"[A-Za-z_][\w-]*\s*:", x) for x in lines[1:i]):
                    front_end = i
                break
    fence_char, fence_length, comment = None, 0, False
    for index, raw in enumerate(lines):
        if index <= front_end or re.match(r"^\s*>", raw):
            continue
        marker = FENCE.match(raw)
        if marker:
            ticks, tail = marker.groups()
            if fence_char is None:
                fence_char, fence_length = ticks[0], len(ticks)
            elif ticks[0] == fence_char and len(ticks) >= fence_length and not tail.strip():
                fence_char, fence_length = None, 0
            continue
        if fence_char or raw.startswith(("    ", "\t")):
            continue
        if comment:
            if "-->" not in raw:
                continue
            raw = raw.split("-->", 1)[1]
            comment = False
        while "<!--" in raw:
            left, rest = raw.split("<!--", 1)
            if "-->" not in rest:
                raw, comment = left, True
                break
            raw = left + rest.split("-->", 1)[1]
        if re.match(r"^\s*\[[^\]]+\]:\s*\S", raw):
            continue
        yield index + 1, prose_line(raw)


def check_text(text, mode="document"):
    errors, hints = [], []
    for number, line in prose_lines(text):
        if not line.strip():
            continue
        for bad, good in TYPO.items():
            if bad in line:
                errors.append((number, "typo", f"核对「{bad}」，通常应为「{good}」。"))
        for bad, good in CASE.items():
            if re.search(rf"(?<![A-Za-z0-9_./-]){bad}(?![A-Za-z0-9_./-])", line):
                hints.append((number, "case", f"正文术语通常写作「{good}」，专名与字面量保持原样。"))
        gaps = SPACE_GAP.findall(line)
        if gaps:
            hints.append((number, "spacing", "检查中英文或数字间距：" + "、".join(gaps[:3])))
        for word in JARGON:
            if word in line:
                hints.append((number, "wording", f"确认「{word}」有具体或专业含义，否则写明对象与动作。"))
        if re.search(r"上述内容|其结果|该方案|此问题|相关(?:事项|内容|工作|人员|问题)", line):
            hints.append((number, "reference", "检查指代对象是否能从上下文直接确定。"))
        if mode == "procedure" and re.search(r"然后|，并|，接着|随后，", line):
            hints.append((number, "sequence", "检查是否为需要按顺序执行的独立动作。"))
        for sentence in re.split(r"[。！？；|]", line):
            count = len(re.findall(rf"[{CJK}]", sentence))
            if count > 70:
                hints.append((number, "length", f"该句含 {count} 个汉字，检查层次；必要的条件和因果不拆散。"))
    return errors, hints


def check_file(path, mode="document"):
    return check_text(Path(path).read_text(encoding="utf-8"), mode)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", help="Markdown 或 UTF-8 纯文本文件")
    parser.add_argument("--mode", choices=["document", "procedure"], default="document")
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()
    results = []
    try:
        for filename in args.files:
            errors, hints = check_file(filename, args.mode)
            results.append({"file": filename, "errors": errors, "hints": hints})
    except (OSError, UnicodeError) as exc:
        parser.exit(2, f"无法读取文本文件：{exc}\n")
    total_e = sum(len(r["errors"]) for r in results)
    total_h = sum(len(r["hints"]) for r in results)
    if args.as_json:
        print(json.dumps({"results": results, "errors": total_e, "hints": total_h}, ensure_ascii=False, indent=2))
    else:
        for result in results:
            print(f"== {result['file']} ==  ERROR {len(result['errors'])}  HINT {len(result['hints'])}")
            for level, key in [("ERROR", "errors"), ("HINT", "hints")]:
                for line, code, message in result[key]:
                    print(f"  L{line} [{level}] {code}: {message}")
        print(f"合计 ERROR {total_e}  HINT {total_h}。脚本不判定事实与改写质量。")
    return 1 if total_e else 0


if __name__ == "__main__":
    raise SystemExit(main())
