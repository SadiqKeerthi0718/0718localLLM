"""Create the separate MLX environment and install a pinned Qwen Instruct snapshot."""

import hashlib
from pathlib import Path
import subprocess
import venv

BASE = Path(__file__).resolve().parents[1] / ".aeg_workspace/learning"
REVISION = "50d427756c6b1b2fe0c0a10f67fbda1fc8e82c1b"
DIGEST = "2a73c6c248601ab904e035548abd8e6abb65ea27dcb5f342fb0a8910eb44173f"
FILES = (
    "added_tokens.json",
    "chat_template.jinja",
    "config.json",
    "generation_config.json",
    "merges.txt",
    "model.safetensors.index.json",
    "special_tokens_map.json",
    "tokenizer.json",
    "tokenizer_config.json",
    "vocab.json",
    "model.safetensors",
)


def digest(path):
    with path.open("rb") as fp:
        return hashlib.file_digest(fp, "sha256").hexdigest()


if __name__ == "__main__":
    folder = BASE / "base"
    folder.mkdir(parents=True, exist_ok=True)
    if not (BASE / "env/bin/python").exists():
        venv.create(BASE / "env", with_pip=True)
    subprocess.run(
        [
            str(BASE / "env/bin/python"),
            "-m",
            "pip",
            "install",
            "mlx-lm==0.32.2",
            "mlx==0.33.0",
            "transformers==5.27.1",
        ],
        check=True,
    )
    for name in FILES:
        dest = folder / name
        if dest.exists() and (name != "model.safetensors" or digest(dest) == DIGEST):
            continue
        url = f"https://huggingface.co/mlx-community/Qwen3-4B-Instruct-2507-4bit/resolve/{REVISION}/{name}?download=true"
        temp = folder / (name + ".part")
        subprocess.run(
            ["curl", "-fLsS", "--retry", "3", url, "-o", str(temp)], check=True
        )
        if name == "model.safetensors" and digest(temp) != DIGEST:
            raise ValueError("Unexpected model checksum.")
        temp.replace(dest)
