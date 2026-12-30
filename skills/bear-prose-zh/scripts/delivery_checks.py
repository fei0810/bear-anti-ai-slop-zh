"""Checks for the integrated entry point. Only the evidence reader opens a text source."""

import re
from pathlib import Path
from urllib.parse import unquote


def nested_prose(text):
    """Recognize a nested item after a parent without reclassifying indented code."""
    in_list = False
    fence = None
    rows = text.splitlines()
    for n, raw in enumerate(rows):
        trimmed = raw.lstrip()
        if fence:
            if trimmed.startswith(fence) and not trimmed.strip(fence[0]).strip():
                fence = None
            continue
        opening = re.match(r"^(?:(?:[-+*]|\d+[.)])\s+)?(```+|~~~+)", trimmed)
        if opening:
            fence = opening[1]
            continue
        bullet = re.match(r"(?:[-+*]|\d+[.)])\s+", trimmed)
        if raw and raw[0] not in " \t":
            in_list = bool(bullet)
        if in_list and not trimmed:
            in_list = False
        continuation = bool(re.match(r"[\u4e00-\u9fff]", trimmed)) and len(raw) - len(trimmed) == 4
        if in_list and (bullet or continuation) and raw.startswith(("    ", "\t")):
            rows[n] = trimmed
    return "\n".join(rows)


def confined(base, target):
    """Only accept existing ordinary files under the working evidence directory."""
    rel = Path(unquote(target))
    if rel.is_absolute():
        return None
    try:
        source = (base / rel).resolve(strict=True)
        source.relative_to(base.resolve(strict=True))
        return source if source.is_file() else None
    except (OSError, ValueError, RuntimeError):
        return None


def ordered_match(excerpt, source, exact=False):
    """An ellipsis may omit text, but may not reverse or reuse source spans."""
    normalize = (lambda t: t) if exact else (lambda t: re.sub(r"\s+", " ", t).strip())
    content = normalize(source)
    if excerpt.strip() and normalize(excerpt) in content:
        return "literal"
    parts = re.split(r"(?:^|\n)\s*\.{3}\s*(?=\n|$)|\[\.\.\.\]|……", excerpt)
    parts = [normalize(part) for part in parts if part.strip()]
    if len(parts) < 2:
        return "mismatch"
    end = 0
    for i, part in enumerate(parts):
        pos = content.find(part, end)
        if pos < 0:
            return "mismatch"
        if i and re.search(
            r"未|没|不|仅|除非|才可|不得|可能|尚待|如果|须|必须|禁止|不能|计划|预计|争取|暂缓|取决于|[0-9%％]",
            content[end:pos],
        ):
            return "omits_condition"
        end = pos + len(part)
    return "omitted"


def excerpts(text, base, policy, verify, allowed=()):
    """Fenced excerpts require explicit file approval as well as directory containment."""
    errors = []
    lines = text.splitlines()
    expected = verified = unrecognized = 0
    omissions = []
    fence = None
    for i, line in enumerate(lines):
        marker = re.match(r"^\s*(`{3,}|~{3,})(.*)$", line)
        if fence:
            if (
                marker
                and marker[1][0] == fence[0]
                and len(marker[1]) >= len(fence)
                and not marker[2].strip()
            ):
                fence = None
            continue
        if marker:
            fence = marker[1]
            continue
        # Public source links are references, not commands to open a local file.
        local = re.sub(r"摘自\s*\[[^\]]+\]\(https?://[^)]+\)", "", line, flags=re.IGNORECASE)
        claims = re.findall(r"摘自\s*\[", local)
        if not claims:
            continue
        expected += len(claims)
        src = policy.EXCERPT_SRC_RE.fullmatch(line.strip())
        if len(claims) != 1 or not src:
            unrecognized += len(claims)
            errors.append((i + 1, "quote_format"))
            continue
        j = i + 1
        while j < len(lines) and not lines[j].strip():
            j += 1
        start = re.match(r"^\s*(`{3,}|~{3,})[^`~]*$", lines[j]) if j < len(lines) else None
        if not start or j > i + 3:
            unrecognized += 1
            errors.append((i + 1, "quote_fence_missing"))
            continue
        close = re.compile(re.escape(start[1][0]) + "{" + str(len(start[1])) + ",}")
        end = next((k for k in range(j + 1, len(lines)) if close.fullmatch(lines[k].strip())), None)
        if end is None:
            unrecognized += 1
            errors.append((i + 1, "quote_unclosed"))
            continue
        if not verify:
            errors.append((i + 1, "摘录未核，确认获准原件后使用 --verify-quotes 和 --quote-source"))
            continue
        path = confined(base, src.group(1).strip())
        if path is None:
            errors.append((i + 1, "quote_source_outside_or_missing"))
            continue
        if path not in allowed:
            errors.append((i + 1, "quote_source_not_approved"))
            continue
        try:
            original = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError):
            errors.append((i + 1, "quote_unreadable"))
            continue
        status = ordered_match("\n".join(lines[j + 1 : end]), original)
        if status == "omitted":
            omissions.append(i + 1)
        if status in ("literal", "omitted"):
            verified += 1
        else:
            errors.append(
                (i + 1, "quote_omits_condition" if status == "omits_condition" else "quote_verify")
            )
    if verify and not verified:
        errors.append((0, "没有核实任何围栏摘录，请核对原件和引用格式。"))
    return {
        "expected": expected,
        "verified": verified,
        "unrecognized": unrecognized,
        "omissions": omissions,
    }, errors


def document_structure(text, policy, base, appendix, fenced, card=False, feedback=False):
    """Apply objective limits to ordinary Markdown, leaving meaning to the reader."""
    lines = text.splitlines()
    errors, tables = [], []
    paragraph = []

    def flush():
        if paragraph:
            body = "".join(policy.clean_for_prose_hints(s) for _, s in paragraph)
            if policy.count_zh(body) > 260:
                errors.append((paragraph[0][0], "long_paragraph"))
            paragraph.clear()

    chains, table_lines = [], set()
    for i, line in enumerate(lines):
        if i + 1 in fenced:
            continue
        if "|" not in line or not i or "|" not in lines[i - 1] or line.strip().startswith(">"):
            continue
        sep = policy.split_gfm_row(line)
        if not policy.is_gfm_sep_row(sep):
            continue
        width = len(sep)
        table_lines.update((i, i + 1))
        if width > 5 or len(policy.split_gfm_row(lines[i - 1])) > 5:
            errors.append((i, "table_columns"))
        if len(policy.split_gfm_row(lines[i - 1])) != width:
            errors.append((i, "table_mismatch"))
        n = 0
        for j in range(i + 1, len(lines)):
            if "|" not in lines[j] or j + 1 in fenced or lines[j].strip().startswith(("#", ">")):
                break
            n += 1
            table_lines.add(j + 1)
            if len(policy.split_gfm_row(lines[j])) != width:
                errors.append((j + 1, "table_mismatch"))
        tables.append(n)
    for i, line in enumerate(lines):
        s = line.strip()
        if i + 1 in fenced:
            flush()
            continue
        for image in policy.MD_LINK_RE.finditer(line):
            if image[1] == "!" and image[3].strip():
                link = image[3].split()[0].strip("<>").split("#", 1)[0]
                path = confined(base, link)
                if (
                    path
                    and path.suffix.lower() in (".webp", ".png", ".jpg", ".jpeg")
                    and path.stat().st_size >= 200 * 1024
                ):
                    errors.append((i + 1, "image_size_200kb"))
        if not s or i + 1 in appendix or i + 1 in table_lines or s.startswith(("#", ">", "|", "![")):
            flush()
        else:
            if re.match(r"^([-+*]|\d+[.)])\s", s):
                flush()
            paragraph.append((i + 1, s))
            if policy.TRAILING_LINK_CHAIN_RE.search(s):
                chains.append(i + 1)
    flush()
    if len(chains) >= 2:
        errors.append((chains[0], "trailing_links"))
    visible = "\n".join(
        s for n, s in enumerate(lines, 1) if n not in fenced and not s.strip().startswith(">")
    )
    if card:
        if len(tables) != 1 or tables[0] not in (5, 6):
            errors.append((0, "card_table_5_or_6_rows"))
        if len(re.findall(r"(?m)^\s*[-+*]\s+\[ \]\s+\S", visible)) < 2:
            errors.append((0, "card_two_choices"))
        if not any(
            m[1] != "!" and m[3].strip() and not m[3].strip().startswith("#")
            for m in policy.MD_LINK_RE.finditer(visible)
        ):
            errors.append((0, "card_report_link"))
        if not re.search("内部|签核专用|不对外", visible[:100]):
            errors.append((0, "card_audience"))
    if feedback:
        body = visible
        body = re.sub(r"^(?:#{1,2}[ \t]+[^\n]*(?:\n+|$))+", "", body.strip()).strip()
        items = list(re.finditer(r"(?m)^[ \t]*(\d+)\.[ \t]+\S", body))
        if len(items) not in (2, 3, 4) or [int(m[1]) for m in items] != list(range(1, len(items) + 1)):
            errors.append((0, "feedback_priorities"))
        if tables or re.search(r"(?m)^\s*#{3,}\s", visible):
            errors.append((0, "feedback_layout"))
        if items:
            opening = body[: items[0].start()].strip()
            last = re.split(r"\n\s*\n", body[items[-1].start() :].strip(), maxsplit=1)
            closing = last[1].strip() if len(last) > 1 else ""
            if any(
                policy.count_zh(policy.clean_for_prose_hints(p)) < 60 or re.search(r"\n\s*\n", p)
                for p in (opening, closing)
            ):
                errors.append((0, "feedback_opening_or_closing"))
        else:
            errors.append((0, "feedback_opening_or_closing"))
    return errors
