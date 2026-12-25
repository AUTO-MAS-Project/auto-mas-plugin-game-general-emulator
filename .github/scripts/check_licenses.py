"""核对当前项目已构建的 wheel 和源码包中的许可证，不导入插件。"""

import sys
import tarfile
import tomllib
from email.parser import BytesHeaderParser
from pathlib import Path
from zipfile import ZipFile

from packaging.licenses import canonicalize_license_expression
from packaging.utils import canonicalize_name
from packaging.version import Version


def check_licenses(root: Path, dist: Path, *required: str) -> None:
    """对照项目声明和原文检查两个发行文件。"""
    project = tomllib.loads((root / "pyproject.toml").read_text("utf-8"))["project"]
    name = project["name"]
    expression = project.get("license")
    if not isinstance(expression, str) or not expression.strip():
        sys.exit(f"{name}: project.license 必须声明 SPDX 表达式")
    expected = canonicalize_license_expression(expression)
    files = {}
    for pattern in project.get("license-files", []):
        matches = [p for p in root.glob(pattern) if p.is_file()]
        if not matches:
            sys.exit(f"{name}: license-files 未匹配文件 {pattern}")
        for path in matches:
            if not path.resolve().is_relative_to(root.resolve()):
                sys.exit(f"{name}: 许可证文件越出项目目录 {path}")
            content = path.read_text("utf-8")
            if not content.strip():
                sys.exit(f"{name}: 许可证文件为空 {path}")
            files[path.relative_to(root).as_posix()] = content
    missing = {"LICENSE", *required} - files.keys()
    if missing:
        sys.exit(f"{name}: license-files 缺少 {sorted(missing)}")

    def verify(artifact, metadata, read):
        info = BytesHeaderParser().parsebytes(read(metadata))
        if (info["Name"], info["Version"]) != (name, project["version"]):
            sys.exit(f"{artifact}: 发行名或版本与项目声明不一致")
        if Version(info["Metadata-Version"]) < Version("2.4"):
            sys.exit(f"{artifact}: Metadata-Version 低于 2.4")
        if "License" in info or any(
            item.startswith("License ::") for item in info.get_all("Classifier", [])
        ):
            sys.exit(f"{artifact}: 存在旧 License 字段或分类器")
        if info.get_all("License-Expression") != [expected]:
            sys.exit(f"{artifact}: License-Expression 应为 {expected}")
        declared = set(info.get_all("License-File", []))
        if declared != files.keys():
            sys.exit(f"{artifact}: License-File 清单差异 {declared ^ files.keys()}")
        directory = metadata.rsplit("/", 1)[0]
        if artifact.suffix == ".whl":
            directory += "/licenses"
        for relative, original in files.items():
            path = f"{directory}/{relative}"
            try:
                actual = read(path).decode("utf-8").replace("\r\n", "\n")
            except KeyError:
                sys.exit(f"{artifact}: 缺少 {path}")
            if actual != original:
                sys.exit(f"{artifact}: {path} 与原文不一致")

    slug = canonicalize_name(name).replace("-", "_")
    prefix = f"{slug}-{project['version']}"
    wheels = list(dist.glob(f"{prefix}-*.whl"))
    if len(wheels) != 1:
        sys.exit(f"{prefix}: 预期一个 wheel，找到 {len(wheels)} 个")
    [wheel] = wheels
    with ZipFile(wheel) as archive:
        [metadata] = [
            p for p in archive.namelist() if p.endswith(".dist-info/METADATA")
        ]
        verify(wheel, metadata, archive.read)
    sdist = dist / f"{prefix}.tar.gz"
    with tarfile.open(sdist) as archive:
        verify(sdist, f"{prefix}/PKG-INFO", lambda p: archive.extractfile(p).read())


if __name__ == "__main__":
    check_licenses(Path(sys.argv[1]), Path(sys.argv[2]), *sys.argv[3:])
