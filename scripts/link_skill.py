"""Link the local working copy into selected clients. Never replace another installation."""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "bear-prose-zh"
TARGETS = ("agents", "codex", "claude")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("targets", nargs="+", choices=TARGETS, help="要配置的客户端目录")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verify", action="store_true", help="只读核对")
    mode.add_argument("--unlink", action="store_true", help="只移除指向本仓库的链接")
    args = parser.parse_args()
    if not (SKILL / "SKILL.md").is_file() or not (SKILL / "scripts/check_writing.py").is_file():
        parser.error("请在完整的项目中运行。")
    paths = [Path.home() / ("." + target) / "skills" / SKILL.name for target in args.targets]
    pending, errors = [], []
    for p in dict.fromkeys(paths):
        if p.is_symlink() and p.resolve() == SKILL:
            if args.unlink:
                pending.append(p)
        elif p.exists() or p.is_symlink():
            errors.append(f"已有其他文件、目录或链接，保持不动：{p}")
        elif args.verify:
            errors.append(f"未安装：{p}")
        elif not args.unlink:
            pending.append(p)
    if errors:
        sys.exit("\n".join(errors))
    for p in pending:
        if args.unlink:
            if p.is_symlink() and p.resolve() == SKILL:
                p.unlink()
        else:
            p.parent.mkdir(parents=True, exist_ok=True)
            if not (p.is_symlink() and p.resolve() == SKILL):
                p.symlink_to(SKILL, target_is_directory=True)
    for p in dict.fromkeys(paths):
        if args.unlink:
            if p.is_symlink() or p.exists():
                sys.exit(f"请复查：{p}")
            print(f"未链接  {p}")
        else:
            if not p.is_symlink() or not (p / "SKILL.md").samefile(SKILL / "SKILL.md"):
                sys.exit(f"请复查：{p}")
            print(f"{p} → {SKILL}")


if __name__ == "__main__":
    main()
