"""Build the offline review dashboard from a local quality evaluation run."""
import argparse
import json
import hashlib
from pathlib import Path
import random


def build(folder):
    suite = json.loads((folder / "manifest.json").read_text())["suite"]
    cases = {case["id"]: case for case in suite["cases"]}
    results = {r["result_id"]: r for r in map(json.loads, (folder / "results.jsonl").read_text().splitlines())}
    reviews = json.loads((folder / "human_review.json").read_text())
    random.Random(711).shuffle(reviews)
    items = [dict(review=r, answer=results[r["result_id"]]["generation"]["answer"], case=cases[r["case_id"]])
             for r in reviews]
    template = Path(__file__).resolve().parents[1] / "evaluation/review_template.html"
    key = hashlib.sha256((folder / "results.jsonl").read_bytes()).hexdigest()
    page = template.read_text().replace("__RUN_KEY__", key).replace("__REVIEW_ITEMS__", json.dumps(items).replace("<", r"\u003c"))
    (folder / "Independent-review.html").write_text(page)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    build(parser.parse_args().folder)
