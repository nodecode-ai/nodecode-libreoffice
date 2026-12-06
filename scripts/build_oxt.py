#!/usr/bin/env python3
"""Build a deterministic LibreOffice .oxt extension package and validate all assets."""

from __future__ import annotations

import pathlib
import py_compile
import sys
import xml.etree.ElementTree as ET
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / "dist" / "nodecode-cyber-v1-0.1.0.oxt"

PACKAGE_FILES = [
    "META-INF/manifest.xml",
    "description.xml",
    "ProtocolHandler.xcu",
    "Addons.xcu",
    "nodecode_addon.py",
    "assets/nodecode.png",
    "pkg-desc/pkg-description.en",
    "registration/license.txt",
    "LICENSE",
    "pythonpath/nodecode_lo/__init__.py",
    "pythonpath/nodecode_lo/config.py",
    "pythonpath/nodecode_lo/prompts.py",
    "pythonpath/nodecode_lo/client.py",
]

FIXED_ZIP_TIME = (2026, 12, 6, 0, 0, 0)


def validate_sources(root: pathlib.Path = ROOT) -> None:
    for rel in PACKAGE_FILES:
        path = root / rel
        if not path.is_file():
            raise FileNotFoundError(f"Missing required extension file: {rel}")
        if rel.endswith((".xml", ".xcu")):
            ET.parse(path)
        elif rel.endswith(".py"):
            py_compile.compile(str(path), doraise=True)
        elif rel.endswith(".png"):
            head = path.read_bytes()[:8]
            if head != b"\x89PNG\r\n\x1a\n":
                raise ValueError(f"Invalid PNG header in {rel}")


def build_oxt(out_path: pathlib.Path = DEFAULT_OUT, root: pathlib.Path = ROOT) -> pathlib.Path:
    validate_sources(root)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for rel in sorted(PACKAGE_FILES):
            src = root / rel
            info = zipfile.ZipInfo(rel, date_time=FIXED_ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, src.read_bytes())
    return out_path


def main() -> int:
    target = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUT
    built = build_oxt(target)
    print(f"Built {built} ({built.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
