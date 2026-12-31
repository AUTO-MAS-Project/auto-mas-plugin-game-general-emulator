"""Collect and check plugin release notes."""

import argparse
import json
import os
import re
import subprocess
import tomllib
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent.parent
CATEGORIES = {
    "breaking": "破坏性变更",
    "feat": "新增",
    "change": "变更",
    "remove": "移除",
    "fix": "修复",
    "security": "安全",
}
FRAGMENT_NAME = re.compile(
    r"(?P<id>[A-Za-z0-9][A-Za-z0-9._-]*)\.(?P<kind>"
    + "|".join(CATEGORIES)
    + r")\.md"
)
IGNORED = {"README.md", ".gitkeep"}
LOGIN = r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?"
NOREPLY = re.compile(rf"(?:[0-9]+\+)?({LOGIN})@users\.noreply\.github\.com")
NUMBER = r"(?:0|[1-9][0-9]*)"
VERSION = re.compile(rf"({NUMBER})\.({NUMBER})\.({NUMBER})(?:(\.dev|a|b|rc)({NUMBER}))?")


def git(root: Path, *args: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(root), *args])


def markdown(path: Path) -> bytes:
    # Match Git's canonical text even on checkouts with core.autocrlf=true.
    return path.read_bytes().replace(b"\r\n", b"\n")


def read_fragments(root: Path) -> dict[str, bytes]:
    fragments = {}
    for path in (root / "changelog.d").iterdir():
        if path.name in IGNORED:
            continue
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"无效碎片：{path.name}")
        fragments[path.name] = markdown(path)
    return fragments


def parse_fragments(fragments: dict[str, bytes]):
    identifiers = set()
    for name, content in sorted(fragments.items()):
        match = FRAGMENT_NAME.fullmatch(name)
        if not match:
            raise ValueError(f"无效碎片：{name}")
        identifier = match["id"]
        if identifier in identifiers:
            raise ValueError(f"同一编号存在多个碎片：{identifier}")
        identifiers.add(identifier)

        lines = content.decode("utf-8").strip().splitlines()
        authors = []
        if lines and lines[0].startswith("author:"):
            values = re.split(r"[,，、\s]+", lines.pop(0)[7:].strip())
            if any(not re.fullmatch(rf"@?{LOGIN}", value) for value in values):
                raise ValueError(f"{name}：无效 author 登录名")
            authors = list(dict.fromkeys(value.lstrip("@") for value in values))
        if (
            len(lines) != 1
            or not lines[0].strip()
            or len(lines[0].strip()) > 50
            or lines[0].strip().startswith(("#", "- ", "* "))
        ):
            raise ValueError(f"{name}：请写一句不超过 50 字的用户可见改动")
        yield name, match["kind"], lines[0].strip(), identifier, authors


def version_key(version: str) -> tuple[int, ...]:
    match = VERSION.fullmatch(version)
    if not match:
        raise ValueError(f"不支持的插件版本：{version}")
    major, minor, patch, pre, serial = match.groups()
    return (
        int(major),
        int(minor),
        int(patch),
        {".dev": -1, "a": 0, "b": 1, "rc": 2, None: 3}[pre],
        int(serial or 0),
    )


def read_version(content: bytes) -> str:
    version = tomllib.loads(content.decode("utf-8"))["project"]["version"]
    version_key(version)
    return version


def entry_suffix(root: Path, ref: str, name: str, identifier: str, authors: list[str]):
    origin = git(
        root,
        "log",
        "-1",
        "--no-renames",
        "--diff-filter=A",
        "--format=%ae%x00%s",
        ref,
        "--",
        f"changelog.d/{name}",
    ).decode("utf-8").strip()
    email, _, title = origin.partition("\0")
    if not authors and (login := NOREPLY.fullmatch(email)):
        authors = [login[1]]
    pr = re.search(r"\(#([0-9]+)\)$", title) or re.match(
        r"([0-9]+)(?:$|[-_.])", identifier
    )
    suffix = f" (#{pr[1]})" if pr else ""
    return suffix + "".join(f" by @{author}" for author in authors)


def render(root: Path, ref: str, history: bytes, version: str, day: date, fragments):
    text = history.decode("utf-8")
    if re.search(rf"^## \[{re.escape(version)}\](?:\s|$)", text, re.MULTILINE):
        raise ValueError(f"版本 {version} 已有日志，请先核对现有版本段及剩余碎片")
    first = re.search(r"^## \[", text, re.MULTILINE)
    if not first:
        raise ValueError("CHANGELOG.md 未找到历史版本标题")

    groups: dict[str, list[str]] = {kind: [] for kind in CATEGORIES}
    for name, kind, body, identifier, authors in parse_fragments(fragments):
        suffix = entry_suffix(root, ref, name, identifier, authors)
        groups[kind].append(f"- {body}{suffix}")
    sections = [f"## [{version}] - {day.isoformat()}"]
    for kind, title in CATEGORIES.items():
        if groups[kind]:
            sections.append(f"### {title}\n\n" + "\n".join(groups[kind]))
    section = "\n\n".join(sections) + "\n\n"
    return (text[: first.start()] + section + text[first.start() :]).encode("utf-8")


def collect(root: Path, day: date) -> int:
    fragments = read_fragments(root)
    if not fragments:
        return 0
    version = read_version((root / "pyproject.toml").read_bytes())
    path = root / "CHANGELOG.md"
    result = render(root, "HEAD", markdown(path), version, day, fragments)

    # Save the complete document before removing any consumed fragment.
    with TemporaryDirectory(dir=root) as directory:
        pending = Path(directory) / path.name
        pending.write_bytes(result)
        pending.replace(path)
    for name in fragments:
        (root / "changelog.d" / name).unlink()
    return len(fragments)


def validate_pr(
    root: Path, base: str, release: bool, skip_changelog: bool = False
) -> None:
    def before(path: str) -> bytes:
        return git(root, "show", f"{base}:{path}")

    paths = (
        git(root, "ls-tree", "-r", "-z", "--name-only", base, "--", "changelog.d/")
        .decode("utf-8")
        .split("\0")
    )
    base_fragments = {
        name: before(path).replace(b"\r\n", b"\n")
        for path in filter(None, paths)
        if (name := path.removeprefix("changelog.d/")) not in IGNORED
    }
    fragments = read_fragments(root)
    list(parse_fragments(fragments))
    old_version = read_version(before("pyproject.toml"))
    version = read_version((root / "pyproject.toml").read_bytes())
    current = markdown(root / "CHANGELOG.md")
    source_changed = bool(
        git(root, "diff", "--name-only", "--no-renames", base, "--", "src/general_emulator_adapter/")
    )
    history = before("CHANGELOG.md").replace(b"\r\n", b"\n")
    if not release:
        if version != old_version or current != history:
            raise ValueError("普通 PR 不得修改版本号或 CHANGELOG.md")
        if any(fragments.get(name) != data for name, data in base_fragments.items()):
            raise ValueError("普通 PR 不得修改或删除已有碎片")
        if source_changed:
            count = len(fragments.keys() - base_fragments.keys())
            if count > 1 or (count == 0 and not skip_changelog):
                raise ValueError(
                    "插件源码 PR 必须恰好新增一个碎片；无用户可见改动请打 skip-changelog"
                )
        return

    if source_changed:
        raise ValueError("release PR 不得修改插件源码，请先提交普通 PR")
    if version_key(version) <= version_key(old_version):
        raise ValueError("release PR 必须提升版本号")
    if fragments:
        raise ValueError("release PR 必须收录目标分支已有碎片，不新增或保留碎片")
    expected = history
    if base_fragments:
        heading = re.search(
            rf"^## \[{re.escape(version)}\] - (\d{{4}}-\d{{2}}-\d{{2}})$",
            current.decode("utf-8"),
            re.MULTILINE,
        )
        if not heading:
            raise ValueError("release PR 缺少新版本日期标题")
        expected = render(
            root, base, history, version, date.fromisoformat(heading[1]), base_fragments
        )
    if current != expected:
        raise ValueError("release PR 的日志与目标分支碎片收录结果不一致")


def check_event(root: Path) -> None:
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    pr = event["pull_request"]
    base = pr["base"]["sha"]
    if not re.fullmatch(r"[0-9a-f]{40}", base):
        raise ValueError("无效 PR 基线")
    labels = {label["name"] for label in pr["labels"]}
    release = "release" in labels
    validate_pr(root, base, release, skip_changelog="skip-changelog" in labels)
    print(f"{'release' if release else '普通'} PR 更新日志检查通过")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("check", "collect", "ci"))
    args = parser.parse_args()
    try:
        if args.command == "check":
            print(f"已检查 {len(list(parse_fragments(read_fragments(ROOT))))} 个碎片")
        elif args.command == "ci":
            check_event(ROOT)
        else:
            day = datetime.now(timezone(timedelta(hours=8))).date()
            print(f"已收录 {collect(ROOT, day)} 个碎片")
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
