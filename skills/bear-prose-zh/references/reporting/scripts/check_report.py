#!/usr/bin/env python3
"""Read-only deterministic gate for clear, human-readable Chinese reports.

Pure Python 3.9+ stdlib, zero external dependencies, never mutates input files.
Supports internal, R&D (including zero-code plain Chinese), external/partner,
and 1-minute decision card modes.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys
import urllib.parse
from typing import Any

CJK = r"\u4e00-\u9fff"
CJK_CHAR_RE = re.compile(rf"[{CJK}]")
FENCE_RE = re.compile(r"^\s{0,3}(?:(?:[-+*]|\d+[.)])\s+)?(`{3,}|~{3,})(.*)$")
INLINE_CODE_RE = re.compile(r"(`+)(.+?)\1")
MD_LINK_RE = re.compile(r"(!?)\[([^\]\n]*)\]\(([^)\n]+)\)")
UNCLOSED_LINK_RE = re.compile(r"\[[^\]\n]{1,120}\]\([^)\n\[]+(?=$|\[)")
COLON_LINE_LINK_RE = re.compile(r"^(.+\.[A-Za-z0-9]{1,8}):(\d+(?:[-–]\d+)?)$")
URL_RE = re.compile(r"(?:https?|file|mailto|conversation|sidecar)://[^\s<>\u4e00-\u9fff，。；！？（）\"']+")
IDENTIFIER_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:[A-Za-z][A-Za-z0-9]*[_./][A-Za-z0-9_./-]+"
    r"|--[A-Za-z][A-Za-z0-9_-]*)(?![A-Za-z0-9_])"
)
SPACE_GAP_RE = re.compile(rf"[{CJK}][A-Za-z0-9]|[A-Za-z0-9][{CJK}]")
EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")
BR_TAG_RE = re.compile(r"<br\s*/?>", re.I)

META_LINE_RE = re.compile(rf"^([{CJK}A-Za-z0-9 ]{{2,14}})：(.*)$")
EXPLICIT_PLACEHOLDER_RE = re.compile(
    r"【待写|【待补充|【待填|\[TODO(?:\]|[:：\s])|`?<[^`\n>]{0,2}"
    r"(?:作品名称|评测方向|作者姓名|版本号|YYYY-MM-DD|待填|待补充|相对路径|原包|输入材料|"
    r"真实片段|本作品|对照组|实验组|模型与档位|一句话|替代|前\s*8\s*位|编号|来源)[^>\n]{0,36}>`?"
)
PRIVATE_ABS_PATH_RE = re.compile(
    r"(?:(?<![A-Za-z0-9_.:/-])(?:/Users/[A-Za-z0-9_.-]+/|/home/[A-Za-z0-9_.-]+/|/private/tmp/|/var/folders/)"
    r"|(?<![A-Za-z0-9_])[A-Za-z]:\\Users\\[A-Za-z0-9_.-]+\\)"
)
TRAILING_LINK_CHAIN_RE = re.compile(r"\[[^\]]+\]\([^)]+\)\s*[·｜|]\s*\[[^\]]+\]\([^)]+\)\s*$")
TRAILING_SINGLE_LINK_RE = re.compile(r"\[[^\]]+\]\([^)]+\)\s*$")
EXCERPT_SRC_RE = re.compile(r"摘自\s*\[[^\]]+\]\(([^)#]+)\)")

NOISY_CODE_SPAN_RE = re.compile(
    r"^(?:#?\d{3,6}|v?\d+\.\d+(?:\.\d+)?(?:\s*版本|\s*机审)?|"
    r"\d{4}-\d{2}-\d{2}|"
    r"[+-]?\d+(?:,\d{3})*(?:\.\d+)?(?:\s*(?:%|倍|x|秒|s|ms|分钟|小时|元|块|积分|KB|MB|GB|次|行|条|份|篇|题|项|Stars|Token))?|"
    r"\d+(?:\.\d+)?\s*/\s*\d+(?:\.\d+)?|"
    r"(?:Kimi|DeepSeek|Claude|GPT|Codex|Gemini|Qwen|Opus|Sonnet)[^`]{0,28}|"
    r"(?:[ABCD]\s*档|P[0-3]|推荐上架|暂缓待修|拒绝上架|学习改善|直接推荐|联合开发|产品集成|暂不投入))$",
    re.I,
)

EXTERNAL_LEAK_RE = re.compile(
    r"(?:对(?:我方|本团队|本公司|本方|本平台|本项目)的启发|采取\*{0,2}学习改善|学习改善\*{0,2}(?:策略|动作)|拆解合入|暂不投入|"
    r"融入(?:本系统|产品|平台)?内置|吸收(?:进|到)(?:本系统|产品|平台)?内置|"
    r"评委\s*1\s*分钟决策卡|人工签核栏|单点提名|客观参考分|内部参考分|内部评分|"
    r"\b\d+\s*/\s*100\b|(?:默认|定级|评奖|回调至?|落定)\s*[ABCD]\s*档|[ABCD]\s*档（含单点提名）)"
)
EXTERNAL_PRIVATE_LINK_RE = re.compile(r"^(?:\.\./|\.?/?evidence/|\.?/?task/)")

TYPO_MAP: dict[str, str] = {
    "阀值": "阈值",
    "布署": "部署",
    "做为": "作为",
    "回朔": "回溯",
    "反回": "返回",
    "即然": "既然",
    "既使": "即使",
    "以经": "已经",
    "在次": "再次",
    "报歉": "抱歉",
    "embeding": "embedding",
}

CASE_MAP: dict[str, str] = {
    "id": "ID",
    "url": "URL",
    "api": "API",
    "json": "JSON",
    "http": "HTTP",
    "ai": "AI",
    "llm": "LLM",
    "python": "Python",
    "nodejs": "Node.js",
    "github": "GitHub",
    "javascript": "JavaScript",
    "typescript": "TypeScript",
    "yaml": "YAML",
    "websocket": "WebSocket",
    "postgresql": "PostgreSQL",
}

JARGON_TERMS: list[str] = [
    # 汇报与管理套话
    "赋能",
    "抓手",
    "闭环",
    "沉淀",
    "拉通",
    "打通",
    "颗粒度",
    "组合拳",
    "护城河",
    "飞轮",
    "势能",
    "心智",
    "一站式",
    "链路",
    # 工程与内审俚语
    "落盘",
    "收口",
    "透传",
    "兜底",
    "坐实",
    "硬伤",
    "撞墙早退",
    "不造假绿灯",
    "目录卫生",
    "路径卫生",
    "零次读盘",
    "零读档",
    "硬否决",
    "双臂",
    "单边",
    "词元",
    "计费点",
    # AI 复合造词、翻译腔与零信息过渡句
    "鲁棒性",
    "异构黑盒",
    "解耦 Schema",
    "确定性短路",
    "三态解耦",
    "四态分离",
    "强制输出槽位",
    "防虚构归因",
    "双轨报错审计",
    "缺失态建模",
    "保真内化",
    "值得注意的",
    "综上所述",
    "本次平台动作明确为",
    "按拆解合入路径",
    "独立上架签核为",
    # 生造工程词（统一改为常规中文）
    "硬门禁",
    "门禁",
    "账本",
    "实体锚点",
    "证据锚点",
    "动态锚定",
    "截点",
    "双时间",
    "迟到回填",
    "版本漂移",
    "周期差分",
    "单调性",
    "蕴涵终审",
    "薄入口",
    "金丝雀",
    "下钻",
    "双轨",
    "专窗",
    "母舰",
    "分列桶",
]

RAW_ENUM_RE = re.compile(
    r"\b(?:unreviewed_live_run|interventional_investigational|direct_modulator|"
    r"text_mention_only|observational_non_drug|HUMAN_CANONICAL|ORTHOLOG_SURROGATE|"
    r"HARD_REJECT|INSUFFICIENT_EVIDENCE|CLAIM_IMPACT|LATE_INDEXING|VERSION_DRIFT|"
    r"SOURCE_OUTAGE|STATUS_UNVERIFIED_AT_AS_OF)\b"
    r"|(?:建议|门禁|状态|模式|截点|复核|D5)\s*[:：]\s*"
    r"(?:ADVANCE|VALIDATE|WATCH|REJECT|PASS|PARTIAL|HOLD|BLOCKED|assess|diligence|discover|monitor|RESEARCH|COMMERCIAL|latest)\b"
)

READER_SHORTHAND_RE = re.compile(
    r"(?<![A-Za-z0-9_.-])(?:Task\s*[1-9]|Arm\s*[AB]|B[12]|C[1-5]|L[0-3])(?![A-Za-z0-9_.-])"
    r"|\d\s*满\s*\d\s*偏|首轮止损|not_checked|OBJECTIVE_AUDIT|DETERMINISTIC_VERIFY"
)
VAGUE_REF_RE = re.compile(r"上述内容|其结果|该方案|此问题|相关(?:事项|内容|工作|人员|问题)")
HEADING_RE = re.compile(r"^(#{1,4})\s+(.+?)\s*$")
HEADING_PREFIX_RE = re.compile(
    r"^(?:第[一二三四五六七八九十百\d]+[章节步篇部分][：:、.\s]*|"
    r"[一二三四五六七八九十]+[、.．]\s*|"
    r"\d+[A-Za-z]?(?:\.\d+)*[、.．:：\s]+)"
)


def count_zh(text: str) -> int:
    return len(CJK_CHAR_RE.findall(text))


def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def mask_json(line: str) -> str:
    """Replace inline JSON objects/arrays with spaces so prose checks ignore them."""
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
            line = line[:start] + " " * length + line[start + length :]
        cursor = start + length
    return line


def strip_inline_code(line: str) -> str:
    return INLINE_CODE_RE.sub(" ", line)


def clean_for_prose_hints(line: str) -> str:
    """Strip Markdown syntax, URLs, inline code, JSON and identifiers for hint scans."""
    out = INLINE_CODE_RE.sub(" ", line)
    out = mask_json(out)
    out = MD_LINK_RE.sub(lambda m: m.group(2), out)
    out = re.sub(r"\[([^\]]+)\]\[[^\]]*\]", r"\1", out)
    out = URL_RE.sub(" ", out)
    out = IDENTIFIER_RE.sub(" ", out)
    out = re.sub(r"<[^>]+>", "", out)
    out = re.sub(r"(\*{1,3}|_{1,3})(?=\S)(.+?)(?<=\S)\1", r"\2", out)
    out = re.sub(r"~~(.+?)~~", r"\1", out)
    out = re.sub(r"^\s{0,3}(?:#{1,6}\s+|[-+*]\s+(?:\[[ xX]\]\s+)?|\d+\.\s+)", "", out)
    return out


def split_gfm_row(line: str) -> list[str]:
    """Split a GFM table row into cells, ignoring escaped pipes and pipes in code spans."""
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    cells: list[str] = []
    buf: list[str] = []
    in_code = False
    i = 0
    while i < len(s):
        ch = s[i]
        if ch == "\\" and i + 1 < len(s) and s[i + 1] == "|":
            buf.append("|")
            i += 2
            continue
        if ch == "`":
            in_code = not in_code
            buf.append(ch)
            i += 1
            continue
        if ch == "|" and not in_code:
            cells.append("".join(buf).strip())
            buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    cells.append("".join(buf).strip())
    return cells


def is_gfm_sep_row(cells: list[str]) -> bool:
    return len(cells) >= 2 and all(bool(re.match(r"^:?-{2,}:?$", c)) for c in cells)


def _find_frontmatter_end(lines: list[str]) -> int:
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() in ("---", "..."):
                if any(re.match(r"^[A-Za-z_][\w-]*\s*:", x) for x in lines[1:i]):
                    return i
                break
    return -1


def check_text(
    text: str,
    *,
    base_dir: pathlib.Path | None = None,
    file_label: str = "<memory>",
    audience: str = "internal",
    code_policy: str = "minimal",
    card: bool = False,
    max_cols: int = 5,
    max_para_chars: int = 260,
    max_heading_chars: int = 16,
    max_backticks: int | None = None,
    verify_quotes: bool = False,
    forbid_terms: list[str] | None = None,
) -> dict[str, Any]:
    """Run all deterministic report checks on text and return structured findings."""
    raw_text = text.lstrip("\ufeff")
    lines = raw_text.splitlines()
    front_end = _find_frontmatter_end(lines)

    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    def add_err(line_no: int, code: str, msg: str) -> None:
        errors.append({"line": line_no, "code": code, "message": msg})

    def add_warn(line_no: int, code: str, msg: str) -> None:
        warnings.append({"line": line_no, "code": code, "message": msg})

    eff_max_bt = max_backticks if max_backticks is not None else (10 if card else 35)
    eff_warn_bt = min(eff_max_bt, 5 if card else 18)
    custom_forbids = [t.strip() for t in (forbid_terms or []) if t.strip()]

    fence_char: str | None = None
    fence_len = 0
    in_html_comment = False
    in_appendix = False
    cur_heading = ""
    inline_code_total = 0

    noisy_code_hits: list[tuple[int, str]] = []
    jargon_hits: list[tuple[int, str]] = []
    raw_enum_hits: list[tuple[int, str]] = []
    shorthand_hits: list[tuple[int, str]] = []
    trailing_chain_lines: list[int] = []
    trailing_single_lines: list[int] = []
    external_nin_lines: list[int] = []

    # Paragraph & sentence accumulators (narrative prose before appendix)
    cur_para_lines: list[tuple[int, str]] = []
    long_paras: list[tuple[int, int]] = []
    narrative_sentences: list[int] = []

    # Table state
    table_expected_cols: int | None = None
    prev_line_table_cells: list[str] | None = None
    prev_line_no: int = 0

    def flush_para() -> None:
        nonlocal cur_para_lines
        if not cur_para_lines:
            return
        start_ln = cur_para_lines[0][0]
        joined = "".join(clean_for_prose_hints(ln) for _, ln in cur_para_lines)
        zh_cnt = count_zh(joined)
        if not in_appendix and zh_cnt > max_para_chars:
            long_paras.append((start_ln, zh_cnt))
        if not in_appendix:
            for sent in re.split(r"[。！？；]", joined):
                sc = count_zh(sent)
                if sc >= 2:
                    narrative_sentences.append(sc)
        cur_para_lines = []

    # Track non-code CJK count for card/report stats
    prose_zh_total = 0

    for idx, raw_line in enumerate(lines):
        ln_no = idx + 1
        if idx <= front_end:
            continue

        stripped = raw_line.strip()

        # Fence handling
        m_fence = FENCE_RE.match(raw_line)
        if m_fence:
            flush_para()
            table_expected_cols = None
            prev_line_table_cells = None
            ticks, tail = m_fence.groups()
            if fence_char is None:
                fence_char, fence_len = ticks[0], len(ticks)
                if code_policy == "zero":
                    add_err(ln_no, "zero_code", "纯中文零代码模式（--code-policy zero）禁止使用围栏代码块")
            elif ticks[0] == fence_char and len(ticks) >= fence_len and not tail.strip():
                fence_char, fence_len = None, 0
            continue

        if fence_char is not None:
            continue

        # HTML comment handling
        work_line = raw_line
        if in_html_comment:
            if "-->" not in work_line:
                continue
            work_line = work_line.split("-->", 1)[1]
            in_html_comment = False
        while "<!--" in work_line:
            left, rest = work_line.split("<!--", 1)
            if "-->" not in rest:
                work_line = left
                in_html_comment = True
                break
            work_line = left + rest.split("-->", 1)[1]

        w_stripped = work_line.strip()
        is_blockquote = bool(re.match(r"^\s*>", work_line))

        # Check appendix boundary & heading length
        if w_stripped.startswith("#"):
            flush_para()
            table_expected_cols = None
            prev_line_table_cells = None
            cur_heading = w_stripped
            if re.match(r"^#{1,2}\s*(?:附录|原始研究资产)", w_stripped):
                in_appendix = True
            if not is_blockquote:
                m_hd = HEADING_RE.match(w_stripped)
                if m_hd:
                    hd_body = clean_for_prose_hints(m_hd.group(2)).strip()
                    hd_core = HEADING_PREFIX_RE.sub("", hd_body).strip()
                    hd_zh = count_zh(hd_core)
                    if hd_zh > max_heading_chars:
                        add_warn(
                            ln_no,
                            "long_heading",
                            f"标题去序号后达 {hd_zh} 汉字（上限 {max_heading_chars} 汉字），建议精简为核心主题词：{hd_body[:36]}",
                        )

        # Zero-code hard checks (applies even on blockquotes)
        if code_policy == "zero":
            if "`" in work_line:
                add_err(ln_no, "zero_code", "纯中文零代码模式禁止使用反引号（`）行内代码")
            if "\\" in work_line:
                add_err(ln_no, "zero_code", "纯中文零代码模式禁止正文出现反斜杠（\\）")
            if BR_TAG_RE.search(work_line):
                add_err(ln_no, "raw_br", "正文或表格禁止使用原始 HTML <br> 标签")

        # Count inline code spans
        spans = [m.group(2) for m in INLINE_CODE_RE.finditer(work_line)]
        inline_code_total += len(spans)

        if code_policy == "minimal" and not is_blockquote:
            if w_stripped.startswith("# ") and spans:
                add_err(ln_no, "title_backtick", f"主标题禁止使用行内反引号：{w_stripped[:50]}")
            if ln_no <= 35 and META_LINE_RE.match(w_stripped) and spans:
                add_err(ln_no, "meta_backtick", f"顶部元信息禁止使用行内反引号：{w_stripped[:50]}")
            for sp in spans:
                if NOISY_CODE_SPAN_RE.match(sp.strip()):
                    noisy_code_hits.append((ln_no, sp.strip()))
        elif code_policy == "technical" and not is_blockquote:
            if w_stripped.startswith("# ") and spans:
                add_err(ln_no, "title_backtick", f"主标题禁止使用行内反引号：{w_stripped[:50]}")

        no_code = strip_inline_code(work_line)
        prose_zh_total += count_zh(no_code)

        # Placeholders (checked on both prose and blockquotes)
        m_ph = EXPLICIT_PLACEHOLDER_RE.search(work_line)
        if m_ph:
            add_err(ln_no, "placeholder", f"残留未替换模板占位符：{m_ph.group(0)[:40]}")
        elif ln_no <= 35 and not is_blockquote:
            m_meta = META_LINE_RE.match(w_stripped)
            if m_meta and m_meta.group(2).strip() in ("", "XXX", "待填", "待补充"):
                add_err(ln_no, "placeholder", f"顶部元信息字段未填写：{m_meta.group(1)}：")

        # Custom forbidden terms (checked everywhere outside fences)
        for fterm in custom_forbids:
            if fterm in work_line:
                add_err(ln_no, "forbid_term", f"命中自定义禁用词「{fterm}」")

        # Private absolute path leak check
        path_scan_text = no_code
        if audience != "external":
            # Allow explicit file:// links in internal/R&D reports; flag bare paths
            path_scan_text = re.sub(r"file://[^\s)\]>\"']+", " ", path_scan_text)
        m_abs = PRIVATE_ABS_PATH_RE.search(path_scan_text)
        if m_abs:
            add_err(ln_no, "private_path", f"泄露本机私有绝对路径：{m_abs.group(0)}")

        # External audience leak check (checked on both prose and blockquotes)
        if audience == "external":
            for m_leak in EXTERNAL_LEAK_RE.finditer(no_code):
                prefix = no_code[max(0, m_leak.start() - 16) : m_leak.start()]
                if re.search(r"(?:不含|不包含|不涉及|未含|未包含|不展示|已移除|已删除|去掉)(?:任何)?[^，。；\n]{0,10}$", prefix):
                    continue
                add_err(ln_no, "external_leak", f"对外版残留内部评分、档位或平台视角表述：「{m_leak.group(0)}」")
            if "file://" in work_line:
                add_err(ln_no, "external_leak", "对外版禁止包含 file:// 本地协议链接")

        # Links & images check (on no_code so inline code examples don't false-trigger)
        if UNCLOSED_LINK_RE.search(no_code):
            add_err(ln_no, "broken_link", "存在未闭合的 Markdown 链接语法")
        for m_lk in MD_LINK_RE.finditer(no_code):
            is_img = m_lk.group(1) == "!"
            raw_target = m_lk.group(3).strip()
            # Strip optional Markdown title
            target = raw_target.split()[0] if raw_target else ""
            if target.startswith("<") and target.endswith(">"):
                target = target[1:-1]
            if not target or target.startswith(("#", "http://", "https://", "mailto:", "conversation://", "sidecar://")):
                continue
            if target.startswith("file://"):
                continue
            if "<" in target or ">" in target:
                continue
            if COLON_LINE_LINK_RE.match(target):
                add_err(ln_no, "broken_link", f"链接包含行号后缀无法作为本地路径打开：{target}")
                continue
            if audience == "external" and not is_img and EXTERNAL_PRIVATE_LINK_RE.match(target):
                add_err(ln_no, "external_leak", f"对外版包含内部证据相对链接，请转为纯文本文件名：{target}")
                continue
            if base_dir is not None:
                target_no_anchor = urllib.parse.unquote(target.split("#", 1)[0])
                if target_no_anchor:
                    resolved = (base_dir / target_no_anchor).resolve()
                    if not resolved.exists():
                        kind = "图片" if is_img else "本地相对链接"
                        add_err(ln_no, "broken_link", f"{kind}目标不存在：{target}")
                    elif is_img and resolved.is_file():
                        size_bytes = resolved.stat().st_size
                        suffix = resolved.suffix.lower()
                        if suffix in (".png", ".jpg", ".jpeg") and size_bytes > 200 * 1024:
                            add_warn(
                                ln_no,
                                "unoptimized_image",
                                f"本地位图达 {size_bytes // 1024} KB（超过 200 KB），建议转为 WebP 并压至 200 KB 以内：{target}",
                            )
                        if size_bytes > 500 * 1024:
                            add_warn(
                                ln_no,
                                "oversized_image",
                                f"本地图片达 {size_bytes // 1024} KB（超过 500 KB），建议瘦身压缩：{target}",
                            )

        # GFM table structure checks
        if w_stripped.startswith("|") and w_stripped.endswith("|") and not is_blockquote:
            flush_para()
            cells = split_gfm_row(w_stripped)
            if is_gfm_sep_row(cells):
                table_expected_cols = len(cells)
                if table_expected_cols > max_cols:
                    add_err(ln_no, "table_cols", f"表格有 {table_expected_cols} 列，超过上限 {max_cols} 列")
                if prev_line_table_cells is not None and len(prev_line_table_cells) != table_expected_cols:
                    add_err(
                        prev_line_no,
                        "table_mismatch",
                        f"表头列数（{len(prev_line_table_cells)}）与分隔行列数（{table_expected_cols}）不一致",
                    )
            elif table_expected_cols is not None:
                if len(cells) != table_expected_cols:
                    add_err(
                        ln_no,
                        "table_mismatch",
                        f"表格行列数（{len(cells)}）与表头列数（{table_expected_cols}）不一致",
                    )
            prev_line_table_cells = cells
            prev_line_no = ln_no
        else:
            table_expected_cols = None
            prev_line_table_cells = None

        # Non-blockquote prose formatting & language checks
        if not is_blockquote:
            if "——" in no_code:
                add_err(ln_no, "em_dash", "正文出现中文破折号「——」，请改用逗号、冒号或拆句")
            if CJK_CHAR_RE.search(no_code) and any(c in no_code for c in "“”‘’"):
                add_err(ln_no, "curly_quote", "中文正文出现弯引号，请统一使用全角直角引号「」")
            if EMOJI_RE.search(no_code):
                add_err(ln_no, "emoji", "正文出现 Emoji 表情字符")
            if code_policy != "zero" and BR_TAG_RE.search(no_code):
                add_err(ln_no, "raw_br", "正文或表格出现原始 HTML <br> 标签")

            # Typos
            prose_for_hints = clean_for_prose_hints(work_line)
            for wrong, right in TYPO_MAP.items():
                if wrong in prose_for_hints:
                    add_err(ln_no, "typo", f"常见错别字「{wrong}」，应改为「{right}」")

            # Jargon (skip appendix)
            if not in_appendix:
                for term in JARGON_TERMS:
                    if term in prose_for_hints:
                        jargon_hits.append((ln_no, term))
                for m_en in RAW_ENUM_RE.finditer(prose_for_hints):
                    raw_enum_hits.append((ln_no, m_en.group(0)))

                # Reader-facing internal shorthand in headings, top summary, or external audience
                in_rubric_like = any(k in cur_heading for k in ("验收标准", "判据", "2.2"))
                if (w_stripped.startswith("#") or cur_heading == "" or audience == "external" or not in_rubric_like):
                    for m_sh in READER_SHORTHAND_RE.finditer(prose_for_hints):
                        shorthand_hits.append((ln_no, m_sh.group(0)))

                # External「您」check
                if audience == "external" and "您" in prose_for_hints:
                    external_nin_lines.append(ln_no)

                # Spacing, casing, vague reference hints
                gaps = SPACE_GAP_RE.findall(prose_for_hints)
                if gaps:
                    add_warn(ln_no, "spacing", "建议补充中英文或数字间空格：" + "、".join(gaps[:3]))
                for bad_c, good_c in CASE_MAP.items():
                    if re.search(rf"(?<![A-Za-z0-9_./-]){bad_c}(?![A-Za-z0-9_./-])", prose_for_hints):
                        add_warn(ln_no, "case", f"术语大小写建议写作「{good_c}」（专名与代码字面量除外）")
                if VAGUE_REF_RE.search(prose_for_hints):
                    add_warn(ln_no, "vague_ref", "检查指代对象是否清晰，建议写出具体对象名称")

            # Paragraph accumulation & trailing link-chain spam detection
            is_struct_line = (
                not w_stripped
                or w_stripped.startswith(("#", "|", "-", "*", "+", "---", "***", "摘自", "!["))
                or bool(re.match(r"^\d+\.\s+", w_stripped))
                or (ln_no <= 35 and bool(META_LINE_RE.match(w_stripped)))
            )
            if is_struct_line:
                flush_para()
            else:
                cur_para_lines.append((ln_no, work_line))
                if not in_appendix:
                    if TRAILING_LINK_CHAIN_RE.search(w_stripped):
                        trailing_chain_lines.append(ln_no)
                    elif TRAILING_SINGLE_LINK_RE.search(w_stripped):
                        trailing_single_lines.append(ln_no)
        else:
            flush_para()

    flush_para()

    # Post-scan aggregate checks
    if code_policy == "minimal":
        if inline_code_total > eff_max_bt:
            add_err(
                1,
                "backtick_overload",
                f"全篇行内反引号共 {inline_code_total} 处（超过上限 {eff_max_bt} 处），请将名称、模型和数字改为纯文本",
            )
        elif inline_code_total > eff_warn_bt:
            add_warn(
                1,
                "backtick_dense",
                f"全篇行内反引号共 {inline_code_total} 处（建议压至 {eff_warn_bt} 处以内以保持干净报告观感）",
            )

    if noisy_code_hits:
        sample = "、".join(f"L{ln} `{sp}`" for ln, sp in noisy_code_hits[:5])
        add_warn(
            noisy_code_hits[0][0],
            "noisy_backtick",
            f"存在 {len(noisy_code_hits)} 处不必要地用反引号包裹数字、模型名或档位词（示例：{sample}）",
        )

    if len(trailing_chain_lines) >= 2:
        add_err(
            trailing_chain_lines[0],
            "trailing_links",
            f"正文有 {len(trailing_chain_lines)} 个自然段在段尾挂连环链接（行 {trailing_chain_lines[:5]}），像审计工单，请收归句中或附录",
        )
    elif len(trailing_single_lines) + len(trailing_chain_lines) > 4:
        first_tl = (trailing_chain_lines + trailing_single_lines)[0]
        add_warn(
            first_tl,
            "trailing_links",
            f"正文有 {len(trailing_single_lines) + len(trailing_chain_lines)} 段以链接结尾，建议融入句中或下沉附录",
        )

    for p_ln, p_zh in long_paras:
        add_warn(
            p_ln,
            "long_paragraph",
            f"单段达 {p_zh} 汉字（超过 {max_para_chars} 汉字），建议拆短或改用列表突出重点",
        )

    if len(narrative_sentences) >= 12:
        avg_sent = sum(narrative_sentences) / len(narrative_sentences)
        if avg_sent < 18.0:
            add_warn(
                1,
                "telegraphic",
                f"正文叙述平均句长仅 {avg_sent:.1f} 汉字，偏碎短句电报体，建议合并有因果关系的句子",
            )

    if jargon_hits:
        sample = "、".join(f"L{ln}「{w}」" for ln, w in jargon_hits[:5])
        add_warn(
            jargon_hits[0][0],
            "jargon",
            f"发现 {len(jargon_hits)} 处黑话、空话或内审俚语（示例：{sample}），建议改为具体对象与动作",
        )

    if raw_enum_hits:
        sample = "、".join(f"L{ln}「{w}」" for ln, w in raw_enum_hits[:5])
        add_warn(
            raw_enum_hits[0][0],
            "raw_enum",
            f"发现 {len(raw_enum_hits)} 处面向读者裸写的英文内部状态或枚举值（示例：{sample}），建议改为常规中文名称",
        )

    if shorthand_hits:
        sample = "、".join(f"L{ln}「{w}」" for ln, w in shorthand_hits[:5])
        add_warn(
            shorthand_hits[0][0],
            "internal_shorthand",
            f"读者层正文或标题出现 {len(shorthand_hits)} 处内部代号（示例：{sample}），建议还原为真实对象或任务名",
        )

    if external_nin_lines:
        add_warn(
            external_nin_lines[0],
            "tone_nin",
            f"对外反馈出现敬称「您」（行 {external_nin_lines[:4]}），建议按平视同行口吻统一用「你」",
        )

    if card:
        if prose_zh_total > 800:
            add_err(1, "card_length", f"1 分钟决策卡超出 800 汉字上限（当前 {prose_zh_total} 汉字）")
        elif prose_zh_total < 120:
            add_err(1, "card_length", f"1 分钟决策卡过短（当前 {prose_zh_total} 汉字，低于 120 汉字下限）")

    # Optional verbatim quote verification
    verified_quotes = 0
    if verify_quotes:
        i = 0
        while i < len(lines):
            m_ex = EXCERPT_SRC_RE.search(lines[i])
            if m_ex:
                src_rel = urllib.parse.unquote(m_ex.group(1).strip())
                j = i + 1
                while j < len(lines) and not lines[j].strip().startswith("```") and j <= i + 3:
                    j += 1
                if j < len(lines) and lines[j].strip().startswith("```"):
                    k = j + 1
                    while k < len(lines) and not lines[k].strip().startswith("```"):
                        k += 1
                    snip_lines = [ln for ln in lines[j + 1 : k] if ln.strip()]
                    if base_dir is None:
                        add_err(i + 1, "quote_verify", f"无法核验原件摘录（缺少文件路径上下文）：{src_rel}")
                    else:
                        src_path = (base_dir / src_rel).resolve()
                        if not src_path.exists():
                            add_err(i + 1, "quote_verify", f"逐字摘录指向的原件不存在：{src_rel}")
                        elif not snip_lines:
                            add_err(i + 1, "quote_verify", "逐字摘录代码块为空")
                        else:
                            src_norm = norm_ws(src_path.read_text(encoding="utf-8", errors="replace"))
                            joined_snip = "\n".join(snip_lines)
                            full_norm = norm_ws(joined_snip)
                            segments = [
                                norm_ws(seg)
                                for seg in re.split(r"(?:\n\s*\.{3,}\s*\n|\[\.\.\.\])", joined_snip)
                                if norm_ws(seg)
                            ]
                            if full_norm in src_norm or (segments and all(seg in src_norm for seg in segments)):
                                verified_quotes += 1
                            else:
                                add_err(i + 1, "quote_verify", f"逐字摘录内容在原件 {src_rel} 中无法完整定位匹配")
                    i = k
            i += 1

    return {
        "file": file_label,
        "audience": audience,
        "code_policy": code_policy,
        "card": card,
        "passed": len(errors) == 0,
        "zh_chars": prose_zh_total,
        "inline_code_spans": inline_code_total,
        "verified_quotes": verified_quotes,
        "error_count": len(errors),
        "warn_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }


def check_file(path: pathlib.Path, **kwargs: Any) -> dict[str, Any]:
    return check_text(
        path.read_text(encoding="utf-8"),
        base_dir=path.parent,
        file_label=str(path),
        **kwargs,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", help="待检查的一个或多个 UTF-8 Markdown 报告文件")
    parser.add_argument(
        "--audience",
        choices=["internal", "rd", "external"],
        default="internal",
        help="目标读者模式：internal（内部决策）/ rd（研发协同）/ external（对外反馈与交付）",
    )
    parser.add_argument(
        "--code-policy",
        choices=["minimal", "zero", "technical"],
        default="minimal",
        help="反引号与代码密度策略：minimal（极简）/ zero（零代码纯中文）/ technical（技术规范）",
    )
    parser.add_argument("--card", action="store_true", help="启用 1 分钟决策卡模式（120～800 汉字、反引号 <= 10）")
    parser.add_argument("--max-cols", type=int, default=5, help="Markdown 表格最大列数（默认 5）")
    parser.add_argument("--max-para-chars", type=int, default=260, help="单段汉字预警上限（默认 260）")
    parser.add_argument("--max-heading-chars", type=int, default=16, help="各级标题去序号后汉字预警上限（默认 16）")
    parser.add_argument("--max-backticks", type=int, default=None, help="覆盖行内反引号硬上限")
    parser.add_argument("--verify-quotes", action="store_true", help="核验「摘自 [文件名](路径)」代码块与原件逐字一致")
    parser.add_argument("--forbid-terms", default="", help="逗号分隔的额外禁用词（命中计 ERROR）")
    parser.add_argument("--strict", action="store_true", help="存在 WARN 时也返回非零退出码")
    parser.add_argument("--json", action="store_true", dest="as_json", help="输出结构化 JSON 结果")
    args = parser.parse_args(argv)

    forbid_list = [t.strip() for t in re.split(r"[,，]", args.forbid_terms) if t.strip()]
    results: list[dict[str, Any]] = []
    try:
        for f in args.files:
            p = pathlib.Path(f)
            res = check_file(
                p,
                audience=args.audience,
                code_policy=args.code_policy,
                card=args.card,
                max_cols=args.max_cols,
                max_para_chars=args.max_para_chars,
                max_heading_chars=args.max_heading_chars,
                max_backticks=args.max_backticks,
                verify_quotes=args.verify_quotes,
                forbid_terms=forbid_list,
            )
            results.append(res)
    except (OSError, UnicodeError) as exc:
        parser.exit(2, f"无法读取文件：{exc}\n")

    total_errors = sum(r["error_count"] for r in results)
    total_warns = sum(r["warn_count"] for r in results)
    overall_passed = total_errors == 0 and (not args.strict or total_warns == 0)

    if args.as_json:
        print(
            json.dumps(
                {
                    "passed": overall_passed,
                    "error_count": total_errors,
                    "warn_count": total_warns,
                    "results": results,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        for r in results:
            print(
                f"== {r['file']} ==  "
                f"ERROR {r['error_count']}  WARN {r['warn_count']}  "
                f"汉字 {r['zh_chars']}  反引号 {r['inline_code_spans']}"
            )
            for item in r["errors"]:
                print(f"  L{item['line']} [ERROR] {item['code']}: {item['message']}")
            for item in r["warnings"]:
                print(f"  L{item['line']} [WARN]  {item['code']}: {item['message']}")
        print(f"合计 ERROR {total_errors}  WARN {total_warns}。脚本仅检查规则，不替代事实核对与通读。")

    return 0 if overall_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
