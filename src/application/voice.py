"""Offline English speech recognition with whisper.cpp."""
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import wave
from .service import ROOT, AppError


def transcribe(samples, hands_free=False):
    model = ROOT / ".aeg_workspace/ggml-base.en.bin"
    cli = shutil.which("whisper-cli") or "/opt/homebrew/bin/whisper-cli"
    if not model.is_file() or not Path(cli).is_file():
        raise AppError("Install whisper-cpp and the English voice model to use dictation.")
    if not 8000 <= len(samples) <= 1440000 or len(samples) % 2:
        raise AppError("Record between 0.25 and 45 seconds of speech.")
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / "audio.wav")
        with wave.open(path, "wb") as wav:
            wav.setparams((1, 2, 16000, 0, "NONE", ""))
            wav.writeframes(samples)
        try:
            command = [cli, "-m", str(model), "-f", path, "-l", "en", "-nt", "-np"]
            result = subprocess.run(command, capture_output=True, timeout=60, text=True, check=True)
            # Only retry ambiguous Atlas greetings. Never prime ordinary dictation.
            if hands_free and re.match(r"^\s*(?:he|hey|hi|hay)[^a-z]+atlas\b", result.stdout, re.I):
                result = subprocess.run(command + ["--prompt", "Hey Atlas, define a word. Hey Atlas, answer my question."],
                                        capture_output=True, timeout=60, text=True, check=True)
        except (OSError, subprocess.SubprocessError) as exc:
            raise AppError("Offline transcription failed. Try a shorter recording.") from exc
        text = " ".join(result.stdout.split())
        if not text or text.lower() in {"[blank_audio]", "[silence]"}:
            raise AppError("No speech detected. Please try again.")
        return {"text": text}
