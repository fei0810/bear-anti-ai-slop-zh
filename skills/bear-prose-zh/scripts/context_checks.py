"""Small context-sensitive checks. Never rewrite the user's file or mask the public scan."""

import ipaddress
import json
import re
from urllib.parse import unquote, urlsplit

from delivery_checks import confined, ordered_match

# A second reading of the text only affects the
# listed prose diagnostics. File, link, layout, code and authorization checks stay raw.
RATIO = re.compile(r"(?<![\d./])(\d{1,3})\s*/\s*100(?![\d./])")
SCORE = re.compile(
    r"(?:得分|打分|评分|分数|评委给分|内部参考分)[为是原：:（( \t*]*\d+(?:\.\d+)?\s*/\s*\d+(?!\d)"
)
SAMPLE_UNIT = re.compile(
    r"\s*(?:名|位|个|份|条|例|组)?(?:受访者|参与者|参加者|读者|用户|人次|居民|人|样本|病例|问卷|记录|用例|申请|任务)"
)
SPECIAL_TERM = re.compile(
    r"维生素\s*[Bb][12](?![A-Za-z0-9])|补体\s*C[1-5](?![A-Za-z0-9])|"
    r"(?<![A-Za-z0-9])L[0123]\s*(?:正则化|范数|缓存)|临床(?:试验)?\s*Arm\s*[AB]\b|(?:函数|序列|剂量|数列)(?:的)?单调性|双臂(?:随机|临床|对照)*(?:试验|研究)"
)
RETRIEVAL = re.compile(
    r"(?:检索|搜索|聚合)(?:请求|引擎|接口|服务|工具|网关|适配层)?"
    r"[^，。！？\n]{0,12}(?:HTTP\s*429\b|返回\s*429(?:\s|错误|[。，]|$)|请求超时|接口超时|调用超时)",
    re.IGNORECASE,
)
INLINE = re.compile(r"「([^「」\n]+)」")


def sample_view(line):
    """Only exempt counts with explicit people/items or sample context. Never exempt a score by proximity."""

    def review(m):
        left, right = line[: m.start()], line[m.end() :]
        if int(m[1]) > 100 or re.search(r"分数|评分|打分|得分|评委|给分|分值|总分", left[-18:]):
            return m[0]
        label = re.search(
            r"(?:样本|问卷|用例|受访者|病例|测试集)(?:中|的)?(?:命中|通过|检出|完成|回收)(?:数|率|为|了|[:：])?\s*$",
            left,
        )
        if SAMPLE_UNIT.match(right) or (label and re.match(r"\s*[（(]\s*\d+(?:\.\d+)?\s*%", right)):
            return m[0].replace("/", "∕")
        return m[0]

    return RATIO.sub(review, line)


def public_url(url):
    """Check only the written address. Never resolve a name or contact a host."""
    try:
        parts = urlsplit(url)
        name = (parts.hostname or "").lower().rstrip(".")
        if parts.scheme != "https" or not name or parts.username is not None or "\\" in parts.netloc:
            return False
        if parts.port is not None and parts.port == 0:
            return False
        if (
            name.endswith((".localhost", ".local", ".internal", ".lan", ".home", ".intranet", ".corp"))
            or "%" in name
        ):
            return False
        try:
            ip = ipaddress.ip_address(name)
        except ValueError:
            return "." in name and not re.fullmatch(r"[0-9.]+", name)
        return ip.is_global and not ip.is_multicast
    except ValueError:
        return False


def scan_public(text, policy, forbidden, base):
    # Scan the raw delivery, before masking metadata, quotes, comments or code.
    issues = []
    secret = re.compile(
        r"(?i)(?:\b(?:sk-|ghp_|github_pat_|xox[baprs]-)[\w-]{10,}"
        r"|-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----"
        r"|\b(?:api[_-]?key|access[_-]?token|authorization|password)"
        r"[\"']?\s*[:=]\s*[\"']?(?:Bearer\s+)?[A-Za-z0-9._+/-]{8,})"
    )
    for num, raw in enumerate(text.splitlines(), 1):
        line = unquote(raw)
        if policy.PRIVATE_ABS_PATH_RE.search(line) or "file://" in line.lower():
            issues.append((num, "private_path"))
        for link in re.findall(r"https?://[^\s<>\"'（），。；、！【】)]+", line, re.IGNORECASE):
            if not public_url(link):
                issues.append((num, "non_public_link"))
        classified = sample_view(line)
        if RATIO.search(classified) or SCORE.search(line):
            issues.append((num, "internal_detail"))
        for match in policy.EXTERNAL_LEAK_RE.finditer(classified):
            left = line[max(0, match.start() - 12) : match.start()]
            if not re.search(r"(?:不含|不包含|已删除|已移除|不展示)$", left) or not re.match(
                r"^\s*(?:[。！？]|$)", line[match.end() :]
            ):
                issues.append((num, "internal_detail"))
        if re.search(
            r"对(?:我们|本方)(?:的)?启发|内部(?:得分|排名|打分)|(?:评奖|内部|评委)(?:定为|评为)?\s*[ABCD]\s*档",
            line,
        ):
            issues.append((num, "internal_detail"))
        if any(s in line or s in raw for s in forbidden):
            issues.append((num, "forbid_term"))
        if secret.search(line):
            issues.append((num, "possible_credential"))
        for m in policy.MD_LINK_RE.finditer(raw):
            is_image, dest = m.group(1) == "!", m.group(3).strip()
            to = dest.split()[0].strip("<>") if dest else ""
            if to.startswith("#") or public_url(to):
                continue
            if is_image:
                local = confined(base, to.split("#", 1)[0])
                if local and local.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".svg"):
                    continue
            issues.append((num, "non_public_link"))
        for dest in re.findall(
            r'^\s*\[[^\]]+\]:\s*<?(\S+)|(?:href|src)\s*=\s*["\x27]([^"\x27]+)', raw, re.IGNORECASE
        ):
            if not (dest[0] or dest[1]).startswith("#") and not public_url(dest[0] or dest[1]):
                issues.append((num, "check_embedded_link"))
    return sorted(set(issues))


def verify_inline(text, manifest, source):
    """Check every simple 「...」 in a draft against an explicitly supplied private map."""
    rows = text.splitlines()
    targets, problems, spans, gaps = {}, [], {}, []
    for n, line in enumerate(rows, 1):
        matches = list(INLINE.finditer(line))
        if line.count("「") != len(matches) or line.count("」") != len(matches):
            problems.append((n, "quote_delimiters"))
        for index, match in enumerate(matches, 1):
            targets[n, index] = match
    stats = {"expected": len(targets), "verified": 0, "omissions": gaps}
    try:
        root = manifest.resolve(strict=True)
        items = json.loads(root.read_text(encoding="utf-8-sig"))
        if not isinstance(items, list) or not items:
            raise ValueError
    except (OSError, UnicodeError, ValueError, RuntimeError):
        return stats, [(0, "quote_map_invalid")], {}
    used = set()
    for item in items:
        if (
            not isinstance(item, dict)
            or set(item) != {"line", "index", "source"}
            or any(type(item[k]) is not int for k in ("line", "index"))
            or not isinstance(item["source"], str)
        ):
            problems.append((0, "quote_map_invalid"))
            continue
        key = (item["line"], item["index"])
        n = key[0]
        if key not in targets or key in used:
            problems.append((n, "quote_missing_or_duplicate"))
            continue
        used.add(key)
        path = confined(root.parent, item["source"])
        if not path or path == root or (source and path == source.resolve()):
            problems.append((n, "quote_source_outside_or_missing"))
            continue
        try:
            original = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError):
            problems.append((n, "quote_source_unreadable"))
            continue
        match = targets[key]
        status = ordered_match(match[1], original, exact=True)
        if status not in ("literal", "omitted"):
            problems.append((n, "quote_" + status))
            continue
        if status == "omitted":
            gaps.append(n)
        spans.setdefault(n, []).append(match.span(1))
        stats["verified"] += 1
    problems.extend((n, "quote_unmapped") for n, _ in sorted(targets.keys() - used))
    stats["unmapped"] = len(targets.keys() - used)
    return stats, problems, spans


def appendix_rows(text, policy):
    """Use heading depth to end an appendix. Ignore headings in code blocks and comments."""
    lines = text.splitlines()
    skip, fenced, appendix, fence, comment = set(), set(), 0, None, False
    for n, line in enumerate(lines, 1):
        s = line.strip()
        if fence:
            fenced.add(n)
            if re.fullmatch(re.escape(fence[0]) + "{" + str(len(fence)) + ",}", s):
                fence = None
            continue
        if not comment:
            marker = policy.FENCE_RE.match(line)
            if marker:
                fence = marker[1]
                fenced.add(n)
                continue
        if comment:
            if "-->" not in s:
                fenced.add(n)
                continue
            s = s.split("-->", 1)[1].strip()
            comment = False
        s = re.sub(r"<!--.*?-->", "", s)
        if "<!--" in s:
            comment = True
            s = s.split("<!--", 1)[0].strip()
        head = re.match(r"^(#{1,6})\s+(.+)", s)
        if head:
            depth = len(head[1])
            if appendix and depth <= appendix:
                appendix = 0
            title = policy.HEADING_PREFIX_RE.sub("", head[2]).strip()
            if depth <= 2 and not appendix and title.startswith(("附录", "原始研究资产")):
                appendix = depth
        if appendix:
            skip.add(n)
    return skip, fenced


def prose_view(text, spans):
    """Hide only proven quote contents from editorial suggestions, keeping line numbers."""
    rows = text.splitlines()
    for n, ranges in spans.items():
        for a, b in sorted(ranges, reverse=True):
            rows[n - 1] = rows[n - 1][:a] + "引文" + rows[n - 1][b:]
    return "\n".join(rows)


def contextualize(report, raw, prose, policy, scan, appendix, public):
    """Retain all native checks except narrowly identified context-dependent findings."""
    raw_lines = raw.splitlines()
    clean, reviewed = [], []
    for n, line in enumerate(prose.splitlines(), 1):
        if line != raw_lines[n - 1]:
            reviewed.append((n, "verified_quote_style"))
        if re.search(r"在次[日年月周]", line):
            reviewed.append((n, "calendar_expression"))
            line = re.sub(r"在次(?=[日年月周])", "于次", line)
        if SPECIAL_TERM.search(line):
            reviewed.append((n, "technical_term"))
            line = SPECIAL_TERM.sub("专业名词", line)
        clean.append(line)
    # Compare a second style-only view with the native result. Never replace the
    # native disclosure scan, severity or title/length checks with edited data.
    if reviewed or appendix:
        style = scan("\n".join(clean))
        errors = {"typo", "em_dash", "curly_quote", "emoji"}
        warnings = {"spacing", "case", "vague_ref", "jargon", "internal_shorthand", "raw_enum", "tone_nin"}
        report["errors"] = [r for r in report["errors"] if r["code"] not in errors]
        report["errors"].extend(r for r in style["errors"] if r["code"] in errors)
        if appendix:
            style = scan("\n".join("" if n in appendix else s for n, s in enumerate(clean, 1)))
            warnings.update(("telegraphic", "long_paragraph"))
        report["warnings"] = [r for r in report["warnings"] if r["code"] not in warnings]
        report["warnings"].extend(r for r in style["warnings"] if r["code"] in warnings)
    # A parenthesized section number is not part of the heading.
    for row in list(report["warnings"]):
        if row["code"] != "long_heading":
            continue
        n = row["line"]
        heading = policy.clean_for_prose_hints(raw_lines[n - 1]).strip()
        core = re.sub(r"^[（(][一二三四五六七八九十百0-9]+[）)]\s*", "", heading)
        if core != heading and policy.count_zh(core) <= 16:
            report["warnings"].remove(row)
            reviewed.append((n, "heading_number"))
    if public:
        counted = [sample_view(s) for s in raw_lines]
        if counted != raw_lines:
            reviewed.extend((n, "sample_count") for n, s in enumerate(counted, 1) if s != raw_lines[n - 1])
            # Only reconsider a numeric match. Keep every other original warning,
            # including other scoring, path and link errors on the same line.
            report["errors"] = [
                e
                for e in report["errors"]
                if not (
                    e["code"] == "external_leak"
                    and re.search(r"「\d+\s*/\s*100」$", e["message"])
                    and counted[e["line"] - 1] != raw_lines[e["line"] - 1]
                    and not RATIO.search(counted[e["line"] - 1])
                )
            ]
    return reviewed


def deduplicate(report, errors, hints):
    """Display a shared finding once, without suppressing stricter report gates."""

    def shared(row):
        n, code, msg = row
        key = {"reference": "vague_ref"}.get(code, code)
        for item in report["errors"] + report["warnings"]:
            if item["line"] != n or item["code"] != key:
                continue
            if key in ("spacing", "vague_ref"):
                return True
            names = re.findall("「([^」]+)」", msg)
            if key in ("typo", "case") and names and "「" + names[0] + "」" in item["message"]:
                return True
        return False

    errors[:] = [v for v in errors if not shared(v)]
    hints[:] = [v for v in hints if not shared(v)]
    report["error_count"] = len(report["errors"])
    report["warn_count"] = len(report["warnings"])
