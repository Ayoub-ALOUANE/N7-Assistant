"""Check the local environment required by the Document AI module.

Usage (from ``document_ai/``):

    python scripts/check_environment.py
    python scripts/check_environment.py --json
    python scripts/check_environment.py --strict

The script only inspects package metadata and module availability: it never
imports heavy AI libraries, so it is fast and safe to run at any time.
"""
from __future__ import annotations

import argparse
import importlib.metadata
import importlib.util
import json
import platform
import sys
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Dependency:
    package: str
    module: str


REQUIRED_DEPENDENCIES: tuple[Dependency, ...] = (
    Dependency("fastapi", "fastapi"),
    Dependency("uvicorn", "uvicorn"),
    Dependency("pydantic", "pydantic"),
    Dependency("pydantic-settings", "pydantic_settings"),
    Dependency("python-multipart", "multipart"),
    Dependency("numpy", "numpy"),
    Dependency("opencv-contrib-python", "cv2"),
    Dependency("Pillow", "PIL"),
    Dependency("PyMuPDF", "pymupdf"),
    Dependency("torch", "torch"),
    Dependency("torchvision", "torchvision"),
    Dependency("paddlepaddle", "paddle"),
    Dependency("paddleocr", "paddleocr"),
    Dependency("scikit-learn", "sklearn"),
)

DEV_DEPENDENCIES: tuple[Dependency, ...] = (
    Dependency("pytest", "pytest"),
    Dependency("httpx", "httpx"),
)

MIN_PYTHON = (3, 11)
VALIDATED_PYTHON_MAX = (3, 12)


def check_python(version: tuple[int, int, int] | None = None) -> dict:
    current = version or (sys.version_info.major, sys.version_info.minor, sys.version_info.micro)
    major_minor = current[:2]
    if major_minor < MIN_PYTHON:
        status = "ERROR"
        message = "Python 3.11 or newer is required."
    elif major_minor <= VALIDATED_PYTHON_MAX:
        status = "OK"
        message = "Python version is supported."
    else:
        status = "WARN"
        message = (
            "Python 3.13+ was not validated for PaddlePaddle/PaddleOCR. "
            "Use Python 3.11 (or 3.12) in a dedicated virtual environment."
        )
    return {
        "version": ".".join(str(part) for part in current),
        "executable": sys.executable,
        "status": status,
        "message": message,
    }


def check_dependency(dependency: Dependency) -> dict:
    available = importlib.util.find_spec(dependency.module) is not None
    version = None
    try:
        version = importlib.metadata.version(dependency.package)
    except importlib.metadata.PackageNotFoundError:
        pass
    return {
        "package": dependency.package,
        "module": dependency.module,
        "installed": available,
        "version": version,
    }


def build_report() -> dict:
    required = [check_dependency(item) for item in REQUIRED_DEPENDENCIES]
    dev = [check_dependency(item) for item in DEV_DEPENDENCIES]
    missing_required = [item["package"] for item in required if not item["installed"]]
    missing_dev = [item["package"] for item in dev if not item["installed"]]
    python = check_python()
    ready = python["status"] == "OK" and not missing_required
    return {
        "python": python,
        "platform": {
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
        },
        "dependencies": required,
        "dev_dependencies": dev,
        "summary": {
            "missing_required": missing_required,
            "missing_dev": missing_dev,
            "ready": ready,
        },
    }


def print_human(report: dict) -> None:
    python = report["python"]
    print(f"Python {python['version']} [{python['status']}] - {python['message']}")
    print(f"Executable: {python['executable']}")
    print(f"Platform: {report['platform']['system']} {report['platform']['release']} ({report['platform']['machine']})")
    print("\nDependencies:")
    for item in report["dependencies"] + report["dev_dependencies"]:
        state = "OK" if item["installed"] else "MISSING"
        version = item["version"] or "-"
        print(f"  [{state:7}] {item['package']:<24} {version}")
    summary = report["summary"]
    if summary["missing_required"]:
        print("\nMissing required: " + ", ".join(summary["missing_required"]))
    if summary["missing_dev"]:
        print("Missing dev: " + ", ".join(summary["missing_dev"]))
    print("\nReady: " + ("yes" if summary["ready"] else "no"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Print the report as JSON.")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit with code 1 unless Python and all required dependencies are ready.",
    )
    args = parser.parse_args()
    report = build_report()
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print_human(report)
    if args.strict and not report["summary"]["ready"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
