#!/usr/bin/env python3
"""Validate wheel/sdist metadata, typed marker and isolated installation."""

from __future__ import annotations

import argparse
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _run_checked(command: list[str]) -> subprocess.CompletedProcess[str]:
    completed = subprocess.run(command, capture_output=True, text=True)
    if completed.returncode != 0:
        rendered = " ".join(command)
        raise SystemExit(
            f"isolated runtime command failed ({completed.returncode}): {rendered}\n"
            f"stdout:\n{completed.stdout}\nstderr:\n{completed.stderr}"
        )
    return completed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory")
    args = parser.parse_args()
    directory = Path(args.directory)
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    wheels = sorted(directory.glob("*.whl"))
    sdists = sorted(directory.glob("*.tar.gz"))
    if len(wheels) != 1 or len(sdists) != 1:
        raise SystemExit(f"expected one wheel and one sdist: {wheels}, {sdists}")

    with zipfile.ZipFile(wheels[0]) as handle:
        names = set(handle.namelist())
        required_runtime = {
            "tsao_researcher/py.typed",
            "tsao_researcher/data/capabilities/capabilities.json",
            "tsao_researcher/data/capabilities/extensions.json",
            "tsao_researcher/data/capabilities/discovery-index.json",
            "tsao_researcher/data/routing/router-rules-v2.json",
            "tsao_researcher/data/schemas/claim.schema.json",
            "tsao_researcher/data/schemas/evidence-record.schema.json",
            "tsao_researcher/data/schemas/execution-receipt.schema.json",
            "tsao_researcher/data/schemas/reproducibility-capsule.schema.json",
        }
        missing_runtime = sorted(required_runtime - names)
        if missing_runtime:
            raise SystemExit(f"wheel missing installed runtime data: {missing_runtime}")
        metadata = next((name for name in names if name.endswith(".dist-info/METADATA")), None)
        if metadata is None:
            raise SystemExit("wheel METADATA is missing")
        metadata_text = handle.read(metadata).decode("utf-8")
        if f"Version: {version}" not in metadata_text:
            raise SystemExit("wheel version metadata mismatch")
        requirements = [
            line.split(":", 1)[1].strip().casefold()
            for line in metadata_text.splitlines()
            if line.startswith("Requires-Dist:")
        ]
        for dependency in ("pyyaml", "jsonschema"):
            if not any(requirement.startswith(dependency) for requirement in requirements):
                raise SystemExit(f"wheel metadata missing dependency: {dependency}")

    with tarfile.open(sdists[0], "r:gz") as handle:
        members = handle.getmembers()
        names = {member.name for member in members}
        for member in members:
            path = Path(member.name)
            if path.is_absolute() or ".." in path.parts or member.issym() or member.islnk():
                raise SystemExit(f"unsafe sdist member: {member.name}")
        required_suffixes = (
            "/tsao_researcher/py.typed",
            "/tsao_researcher/data/capabilities/capabilities.json",
            "/tsao_researcher/data/capabilities/extensions.json",
            "/tsao_researcher/data/capabilities/discovery-index.json",
            "/tsao_researcher/data/routing/router-rules-v2.json",
            "/tsao_researcher/data/schemas/claim.schema.json",
            "/tsao_researcher/data/schemas/evidence-record.schema.json",
            "/tsao_researcher/data/schemas/execution-receipt.schema.json",
            "/tsao_researcher/data/schemas/reproducibility-capsule.schema.json",
        )
        for suffix in required_suffixes:
            if not any(name.endswith(suffix) for name in names):
                raise SystemExit(f"sdist missing installed runtime data: {suffix}")

    with tempfile.TemporaryDirectory(prefix="tsr-wheel-") as temporary:
        environment = Path(temporary) / "venv"
        subprocess.run([sys.executable, "-m", "venv", str(environment)], check=True)
        python = environment / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
        subprocess.run(
            [
                str(python),
                "-m",
                "pip",
                "install",
                "--disable-pip-version-check",
                "--no-deps",
                str(wheels[0]),
            ],
            check=True,
        )
        result = _run_checked(
            [str(python), "-I", "-c", "import tsao_researcher; print(tsao_researcher.__version__)"]
        )
        if result.stdout.strip() != version:
            raise SystemExit("isolated wheel import version mismatch")
        for arguments in (
            ["-m", "tsao_researcher", "route", "Design a traceable multiscale polymer study"],
            ["-m", "tsao_researcher", "search", "polymer molecular dynamics", "--limit", "3"],
            ["-m", "tsao_researcher", "browse", "polymer molecular dynamics", "--limit", "3"],
            ["-m", "tsao_researcher", "catalog", "verify"],
        ):
            completed = _run_checked([str(python), "-I", *arguments])
            if not completed.stdout.strip().startswith(("{", "[")):
                raise SystemExit(f"installed runtime command produced invalid output: {arguments}")

    print(f"distribution PASS version={version} wheel={wheels[0].name} sdist={sdists[0].name}")


if __name__ == "__main__":
    main()
