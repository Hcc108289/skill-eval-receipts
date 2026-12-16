"""Small, zero-build-dependency wheel backend for this checkout.

Supports building and installing this project from source or its local wheel.
Does not provide a source distribution, editable install, or publishing.
"""
from __future__ import annotations

import argparse
import ast
import base64
import csv
import hashlib
import io
from pathlib import Path
import re
import tomllib
from zipfile import ZIP_STORED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parent
MODULES = ("__init__", "__main__", "batch", "core", "decision", "files")
TAG = "py3-none-any"


def _project():
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    project = config["project"]
    if project["dependencies"] != [] or config["build-system"]["requires"] != []:
        raise ValueError("this package declares no build or runtime dependencies")
    if project["scripts"] != {"skill-eval-receipts": "skill_eval_receipts.__main__:main"}:
        raise ValueError("unexpected console entry point")
    name = project["name"]
    version = project["version"]
    if name != "skill-eval-receipts" or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:rc[1-9][0-9]*)?", version):
        raise ValueError("invalid project name or version")
    # Avoid an import from the source tree at build time. Keep the console and
    # wheel versions tied while leaving the evidence engine version unchanged.
    package = ast.parse((ROOT / "skill_eval_receipts/__init__.py").read_bytes())
    declared = [ast.literal_eval(node.value) for node in package.body
                if isinstance(node, ast.Assign) and any(
                    isinstance(t, ast.Name) and t.id == "__version__" for t in node.targets)]
    if declared != [version]:
        raise ValueError("package and distribution versions differ")
    return project, name.replace("-", "_") + "-" + version


def _metadata(project):
    def line(field, value):
        if not isinstance(value, str) or "\n" in value or "\r" in value:
            raise ValueError("invalid metadata field: " + field)
        return f"{field}: {value}\n"

    metadata = "Metadata-Version: 2.1\n" + "".join(
        line(field, project[key]) for field, key in (
            ("Name", "name"), ("Version", "version"),
            ("Summary", "description"), ("Requires-Python", "requires-python")))
    return {
        "METADATA": (metadata + "\n").encode("utf-8"),
        "WHEEL": f"Wheel-Version: 1.0\nGenerator: wheel_build\nRoot-Is-Purelib: true\nTag: {TAG}\n".encode("ascii"),
        "entry_points.txt": b"[console_scripts]\nskill-eval-receipts = skill_eval_receipts.__main__:main\n",
    }


def prepare_metadata_for_build_wheel(metadata_directory, config_settings=None):
    if config_settings:
        raise ValueError("custom build settings are not supported")
    project, stem = _project()
    dst = Path(metadata_directory) / (stem + ".dist-info")
    dst.mkdir()
    for name, content in _metadata(project).items():
        (dst / name).write_bytes(content)
    return dst.name


def build_wheel(wheel_directory, config_settings=None, metadata_directory=None):
    if config_settings:
        raise ValueError("custom build settings are not supported")
    project, stem = _project()
    info = stem + ".dist-info"
    meta = _metadata(project)
    if metadata_directory is not None:
        previous = Path(metadata_directory)
        if previous.name != info:
            previous /= info
        for name, data in meta.items():
            if (previous / name).read_bytes() != data:
                raise ValueError("prepared metadata does not match its wheel")
    modules = {}
    for module in MODULES:
        name = f"skill_eval_receipts/{module}.py"
        member = ROOT / name
        if member.parent.is_symlink() or member.is_symlink() or not member.is_file():
            raise ValueError(f"expected a regular source file: {name}")
        modules[name] = member.read_bytes()
    files = {**modules, **{f"{info}/{name}": data for name, data in meta.items()}}
    record = io.StringIO(newline="")
    csv_rows = csv.writer(record, lineterminator="\n")
    for name, data in files.items():
        digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode("ascii")
        csv_rows.writerow((name, "sha256=" + digest, str(len(data))))
    record_name = info + "/RECORD"
    csv_rows.writerow((record_name, "", ""))
    files[record_name] = record.getvalue().encode("utf-8")
    filename = f"{stem}-{TAG}.whl"
    # Stable file order, metadata, permissions and stored ZIP streams. Never read
    # optional attributes from local filesystem timestamps, umask or Git state.
    image = io.BytesIO()
    with ZipFile(image, "w", compression=ZIP_STORED) as wheel:
        for name, data in files.items():
            entry = ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            wheel.writestr(entry, data)
    with (Path(wheel_directory) / filename).open("xb") as dst:
        dst.write(image.getbuffer())
    return filename


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build this project as an offline, reproducible wheel.")
    parser.add_argument("output_directory", type=Path, help="existing destination; refuse to overwrite a wheel")
    args = parser.parse_args(argv)
    print(build_wheel(args.output_directory))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
