import subprocess
import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

import changelog

DAY = date(2026, 12, 31)
HISTORY = "# 更新日志\n\n## [2.1.0] - 2026-12-27\n\n- 已发布说明\n"


class ChangelogTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.log = self.root / "CHANGELOG.md"
        self.log.write_text(HISTORY, encoding="utf-8")
        self.set_version("2.1.0")
        self.fragments = self.root / "changelog.d"
        self.fragments.mkdir()
        self.fragment("README.md", "写作说明")
        self.git("init", "-q")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "123+fixture@users.noreply.github.com")
        self.commit("base")

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.root), *args])

    def commit(self, title):
        self.git("add", ".")
        self.git("commit", "-qm", title)
        return self.git("rev-parse", "HEAD").decode().strip()

    def set_version(self, version):
        (self.root / "pyproject.toml").write_text(
            f'[project]\nversion = "{version}"\n', encoding="utf-8"
        )

    def fragment(self, name, text):
        path = self.fragments / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_collect_and_release_validation_with_attribution(self):
        self.fragment("41.fix.md", "修复描述")
        self.commit("fix (#51)")
        self.fragment("42.feat.md", "author: alice, @bob\n新增功能")
        self.commit("feat")
        self.git("config", "user.email", "fixture@example.invalid")
        self.fragment("adjust.change.md", "调整描述")
        base = self.commit("change")
        changelog.validate_pr(self.root, base, False)
        self.set_version("2.1.1")
        self.assertEqual(changelog.collect(self.root, DAY), 3)
        result = self.log.read_text(encoding="utf-8")
        expected = (
            "## [2.1.1] - 2026-12-31\n\n"
            "### 新增\n\n- 新增功能 (#42) by @alice by @bob\n\n"
            "### 变更\n\n- 调整描述\n\n"
            "### 修复\n\n- 修复描述 (#51) by @fixture\n\n"
        )
        self.assertEqual(result, HISTORY.replace("## [2.1.0]", expected + "## [2.1.0]"))
        self.assertEqual([p.name for p in self.fragments.iterdir()], ["README.md"])
        self.assertEqual(changelog.collect(self.root, DAY), 0)
        changelog.validate_pr(self.root, base, True)
        with self.assertRaisesRegex(ValueError, "普通 PR"):
            changelog.validate_pr(self.root, base, False)
        self.log.write_text(result + "- 改了历史\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "不一致"):
            changelog.validate_pr(self.root, base, True)
        self.log.write_text(result, encoding="utf-8")
        remaining = self.fragment("43.change.md", "调整功能")
        with self.assertRaisesRegex(ValueError, "已有日志"):
            changelog.collect(self.root, DAY)
        self.assertEqual(self.log.read_text(encoding="utf-8"), result)
        self.assertTrue(remaining.exists())

    def test_ordinary_preserves_old_fragments_and_rejects_invalid_content(self):
        valid = self.fragment("41.fix.md", "修复描述")
        base = self.commit("fix")
        invalid = self.fragment("42.change.md", "第一行\n第二行")
        self.set_version("2.1.1")
        with self.assertRaises(ValueError):
            changelog.collect(self.root, DAY)
        self.assertEqual(self.log.read_text(encoding="utf-8"), HISTORY)
        self.assertTrue(valid.exists())
        self.assertTrue(invalid.exists())

        self.set_version("2.1.0")
        invalid.unlink()
        (self.root / "README.md").write_text("文档", encoding="utf-8")
        self.git("add", "README.md")
        changelog.validate_pr(self.root, base, False)  # 非源码改动不要求碎片
        source = self.root / "src/general_emulator_adapter/example.py"
        source.parent.mkdir(parents=True)
        source.write_text("# fixture", encoding="utf-8")
        self.git("add", str(source))
        with self.assertRaisesRegex(ValueError, "恰好新增一个"):
            changelog.validate_pr(self.root, base, False)
        changelog.validate_pr(self.root, base, False, skip_changelog=True)
        self.set_version("2.1.1")
        with self.assertRaisesRegex(ValueError, "不得修改版本号"):
            changelog.validate_pr(self.root, base, False, skip_changelog=True)
        self.set_version("2.1.0")

        new = self.fragment("42.change.md", "调整功能")
        changelog.validate_pr(self.root, base, False)
        extra = self.fragment("43.fix.md", "其他修复")
        with self.assertRaisesRegex(ValueError, "恰好新增一个"):
            changelog.validate_pr(self.root, base, False, skip_changelog=True)
        extra.unlink()
        new.unlink()
        valid.unlink()
        with self.assertRaisesRegex(ValueError, "已有碎片"):
            changelog.validate_pr(self.root, base, False, skip_changelog=True)

    def test_empty_release_only_bumps_version(self):
        base = self.git("rev-parse", "HEAD").decode().strip()
        with self.assertRaisesRegex(ValueError, "提升版本号"):
            changelog.validate_pr(self.root, base, True)
        self.set_version("2.1.1")
        self.assertEqual(changelog.collect(self.root, DAY), 0)
        changelog.validate_pr(self.root, base, True)
        self.log.write_text(HISTORY + "- 其他内容", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "不一致"):
            changelog.validate_pr(self.root, base, True)

        self.log.write_text(HISTORY, encoding="utf-8")
        source = self.root / "src/general_emulator_adapter/example.py"
        source.parent.mkdir(parents=True)
        source.write_text("# fixture", encoding="utf-8")
        self.git("add", str(source))
        with self.assertRaisesRegex(ValueError, "不得修改插件源码"):
            changelog.validate_pr(self.root, base, True)


if __name__ == "__main__":
    unittest.main()
