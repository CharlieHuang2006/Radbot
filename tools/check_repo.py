#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Repository hygiene check for the public RadBot repo. Standard library only.

  python tools/check_repo.py            # structure, licences, leak scan
  python tools/check_repo.py --release  # also fail on unresolved <AUTHOR> placeholders

Exit code 0 = clean, 1 = problems found. Every problem is printed with its file.
"""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
RELEASE = "--release" in sys.argv

REQUIRED = [
    "README.md", "CITATION.cff", "REUSE.toml", "PROVENANCE.md", "requirements.txt",
    "LICENSES/MIT.txt", "LICENSES/CC-BY-4.0.txt", "LICENSES/Apache-2.0.txt",
    "LICENSES/CERN-OHL-P-2.0.txt",
    "hardware/cad/arm/arm_parts.scad", "hardware/cad/chassis/chassis_parts.scad",
    "firmware/sense/pdsgo_esp32/pdsgo_esp32.ino", "firmware/move/quad_n8r8/quad_n8r8.ino",
    "firmware/vision/main/main.c", "software/radmap/tests",
    "data/experiments/bg_indoor/bg_indoor.jsonl", "data/experiments/bg_indoor/README.md",
]
SKIP_DIRS = {".git", "__pycache__", "LICENSES"}
BINARY_EXT = {".png", ".jpg", ".jpeg", ".gif", ".pdf", ".stl"}
FORBIDDEN_EXT = {".bin", ".elf", ".map", ".gcode", ".key"}
MAX_BYTES = 5 * 1024 * 1024

PATTERNS = {
    "private IPv4": re.compile(r"\b(?:192\.168|10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}\b"),
    "MAC address": re.compile(r"\b(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}\b"),
    "private key block": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "64-hex secret": re.compile(r"(?<![0-9A-Fa-f])[0-9A-Fa-f]{64}(?![0-9A-Fa-f])"),
    "home path": re.compile(r"/Users/[A-Za-z0-9._-]+|/home/[A-Za-z0-9._-]+"),
    "email": re.compile(r"[A-Za-z0-9._%+-]+@(?!example\.)[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
}
# Reviewed, intentional matches: (path suffix, pattern name, matched text).
ALLOW = {
    ("firmware/sense/pdsgo_esp32/mod_udp_signed.h", "private IPv4", "192.168.1.10"),  # usage example text
    ("firmware/vision/dependencies.lock", "64-hex secret", None),  # component hashes, public
    ("tools/check_repo.py", None, None),
    ("PROVENANCE.md", "home path", None),
}


def allowed(rel, name, text):
    for path, n, t in ALLOW:
        if rel.endswith(path) and (n is None or n == name) and (t is None or t == text):
            return True
    return False


def main():
    problems, warnings = [], []
    for req in REQUIRED:
        if not (ROOT / req).exists():
            problems.append(f"missing required path: {req}")

    for p in sorted((ROOT / "LICENSES").glob("*.txt")):
        if "<AUTHOR>" in p.read_text(encoding="utf-8"):
            (problems if RELEASE else warnings).append(f"unresolved <AUTHOR> placeholder: LICENSES/{p.name}")

    for p in sorted(ROOT.rglob("*")):
        if not p.is_file() or SKIP_DIRS & set(p.relative_to(ROOT).parts):
            continue
        rel = p.relative_to(ROOT).as_posix()
        if p.suffix.lower() in FORBIDDEN_EXT:
            problems.append(f"build output or key file committed: {rel}")
        if p.stat().st_size > MAX_BYTES:
            problems.append(f"file larger than 5 MB: {rel}")
        if p.suffix.lower() in BINARY_EXT:
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            warnings.append(f"not UTF-8 text, skipped scan: {rel}")
            continue
        for name, rx in PATTERNS.items():
            for m in rx.finditer(text):
                if not allowed(rel, name, m.group(0)):
                    line = text.count("\n", 0, m.start()) + 1
                    problems.append(f"{name}: {rel}:{line}: {m.group(0)[:40]}")
        if "<AUTHOR>" in text and rel != "tools/check_repo.py":
            (problems if RELEASE else warnings).append(f"unresolved <AUTHOR> placeholder: {rel}")

    for w in warnings:
        print("WARN ", w)
    for e in problems:
        print("FAIL ", e)
    print(f"{len(problems)} problem(s), {len(warnings)} warning(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
