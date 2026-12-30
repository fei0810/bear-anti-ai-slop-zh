"""Run the writing suites, check references and optionally package committed Skill files."""
import argparse
from hashlib import sha256
from pathlib import Path
import re
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "bear-prose-zh"


def require(ok, message):
    if not ok:
        sys.exit(message)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def check():
    main = SKILL / "SKILL.md"
    body = main.read_text(encoding="utf-8")
    require(list(SKILL.rglob("SKILL.md")) == [main], "需要唯一的 SKILL.md 入口")
    require(body.startswith("---\nname: bear-prose-zh\n"), "请核对 Skill 名称")
    base = (ROOT / "prompts/通用基础版.txt").read_text(encoding="utf-8").strip()
    require(base and body.count(base) == 1, "请同步基础版和 Skill 中的共用写法")
    docs = [ROOT / "README.md", *(ROOT / "docs").glob("*.md"), *SKILL.rglob("*.md")]
    for doc in docs:
        text = re.sub(r"(?ms)^```[^\n]*\n.*?^```[^\n]*", "", doc.read_text(encoding="utf-8"))
        text = re.sub(r"`[^`\n]+`", "", text)
        for href in re.findall(r"\]\(([^)]+)\)", text):
            if href.startswith(("#", "https://", "http://")):
                continue
            target = (doc.parent / href.split("#")[0]).resolve()
            folder = SKILL if SKILL in doc.parents else ROOT
            require(target.is_relative_to(folder) and target.is_file(), f"{doc.name} 无效链接 {href}")
    for test in ("references/ste/scripts/test_lint_zh.py",
                 "references/reporting/scripts/test_check_report.py",
                 "scripts/test_check_writing.py"):
        subprocess.run([sys.executable, "-B", str(SKILL / test)], cwd=SKILL, check=True)
    print("入口、通用基础版、本地链接和三组测试通过。")


def package(path):
    require(not git("status", "--porcelain", "--untracked-files=all"),
            "请先核对并提交改动，在干净的工作区中打包。")
    commit = git("rev-parse", "HEAD").decode().strip()
    data = {}
    for raw in git("ls-tree", "-rz", commit, "--", "skills/bear-prose-zh", "LICENSE").split(b"\0"):
        if not raw:
            continue
        info, name = raw.decode().split("\t", 1)
        mode, kind, oid = info.split()
        rel = Path(name).relative_to("skills/bear-prose-zh") if name != "LICENSE" else Path(name)
        require(mode in ("100644", "100755") and kind == "blob", f"不打包链接或子模块 {name}")
        require(name == "LICENSE" or rel.suffix in (".py", ".md", ".yaml"), f"请核对文件 {name}")
        key = SKILL.name + "/" + rel.as_posix()
        require(key not in data, f"重复文件 {name}")
        data[key] = git("cat-file", "blob", oid)
        require((ROOT / name).read_bytes() == data[key], f"工作区与提交不一致 {name}")
    require(SKILL.name + "/SKILL.md" in data and SKILL.name + "/LICENSE" in data, "缺少入口或许可")
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "x") as archive:
        for name, content in sorted(data.items()):
            meta = zipfile.ZipInfo(name)
            meta.external_attr = 0o100644 << 16
            meta.create_system = 3
            archive.writestr(meta, content, compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(path) as archive:
        require(archive.namelist() == sorted(data) and all(archive.read(k) == v for k, v in data.items()),
                "压缩包读回不一致")
    print(commit, len(data), "files")
    print(sha256(path.read_bytes()).hexdigest(), path.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zip", type=Path, help="在新文件中生成本次提交的安装包")
    args = parser.parse_args()
    check()
    if args.zip:
        package(args.zip)
