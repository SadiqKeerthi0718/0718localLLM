"""Lightweight readiness checks without loading model weights or importing ML runtimes."""
from importlib import metadata
import platform
import sys

COMPONENTS = {
    "PDF and retrieval": ("numpy", "PyMuPDF", "tiktoken", "faiss-cpu", "rank-bm25"),
    "Model runtime": ("torch", "transformers", "sentence-transformers", "sentencepiece"),
    "Configuration and telemetry": ("pydantic", "PyYAML", "psutil", "loguru", "python-dotenv"),
}


def installation_status():
    groups = {}
    missing = []
    for group, names in COMPONENTS.items():
        packages = []
        for name in names:
            try:
                version = metadata.version(name)
            except metadata.PackageNotFoundError:
                version = None
                missing.append(name)
            packages.append({"name": name, "version": version})
        groups[group] = packages
    return {
        "dependencies_installed": not missing,
        "groups": groups,
        "missing": missing,
        "python": platform.python_version(),
        "platform": sys.platform,
        "machine": platform.machine(),
        "scope": "Package metadata only; does not test installed model weights or inference.",
    }


def main():
    result = installation_status()
    print(f"Python {result['python']} · {result['platform']} {result['machine']}")
    if result["missing"]:
        print("Missing packages: " + ", ".join(result["missing"]))
        print("Install from the project root using: python -m pip install -r requirements.txt")
        return 1
    print("Package metadata checks passed. Local model weights and inference still require validation.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
