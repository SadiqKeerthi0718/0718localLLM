"""Exercise training, reload and inference without changing any real feedback or active models."""

import json
from pathlib import Path
import subprocess
import tempfile
from src.application.learning import Learning, example, WORKER, qualifies
from src.application.general import messages
from src.application.service import ROOT

if __name__ == "__main__":
    trainer = Learning(ROOT / ".aeg_workspace")
    examples = [
        example(
            dict(
                question=f"Write only the number that follows {i}.",
                answer=str(i + 1),
                split="train" if i < 8 else "test",
            )
        )
        for i in range(12)
    ]
    with tempfile.TemporaryDirectory() as d:
        call = [str(trainer.python), str(WORKER), "smoke", str(trainer.base), d]
        subprocess.run(
            call, input=json.dumps(examples), text=True, check=True, timeout=600
        )
        report = json.loads((Path(d) / "report.json").read_text())
        scores = report["scores"]
        print(
            "Synthetic test only. Base:",
            sum(r["base"] for r in scores),
            "candidate:",
            sum(r["candidate"] for r in scores),
            "out of",
            len(scores),
            "eligible:",
            qualifies(report),
        )
        assert (Path(d) / "adapters.safetensors").is_file()
        call[2] = "chat"
        response = subprocess.check_output(
            call,
            input=json.dumps(messages("Reply only with OK.", [])),
            text=True,
            timeout=150,
        )
        assert "ANSWER " in response
        print("Adapter reload and generation passed.")
