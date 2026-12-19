"""Independent synthetic PDF fixtures for retrieval and optional local generation."""
import tempfile
from pathlib import Path
import sys
import pymupdf as fitz
from src.application.service import Workspace, INSTRUCT_MODEL

CASES = [
    ("The observatory stores lens kits in cabinet Indigo.", "Where are the lens kits kept?", "Indigo"),
    ("The river survey departs at 07:35 on Tuesday.", "When does the river survey depart?", "07:35"),
    ("The archive issues amber badges to visiting artists.", "Which badge do visiting artists get?", "amber"),
    ("The greenhouse needs 38 litres of water per day.", "How much water does the greenhouse require daily?", "38"),
    ("Cedar station accepts parcels only on Fridays.", "Which day can Cedar station receive parcels?", "Fridays"),
    ("The pottery workshop has moved to room K17.", "Where is the pottery workshop now?", "K17"),
    ("The last shuttle to Pine Ridge leaves from bay six.", "Which bay serves Pine Ridge?", "six"),
    ("The geology club borrows microscopes from Dr Patel.", "Who lends microscopes to the geology club?", "Patel"),
]


def main():
    with tempfile.TemporaryDirectory() as folder:
        app = Workspace(Path(folder))
        doc = fitz.open()
        for idx, (sentence, _, _) in enumerate(CASES):
            page = doc.new_page()
            if idx:
                page.insert_text((48, 90), sentence, fontsize=14)
            else:
                source = fitz.open()
                source.new_page().insert_text((48, 90), sentence, fontsize=14)
                page.insert_image(page.rect, stream=source[0].get_pixmap().tobytes())
        ids = [app.ingest("pilot.pdf", doc.tobytes())["document"]["id"]]
        for mode in ("hybrid", "adaptive"):
            ranks = []
            for number, (_, question, expected) in enumerate(CASES, 1):
                evidence, _ = app._retrieve(question, ids, mode)
                ranks.append(next((i for i, item in enumerate(evidence, 1)
                                   if item.metadata["page_number"] == number and expected in item.text), None))
            print(mode, ranks, "hits@5", sum(bool(r) for r in ranks), flush=True)
        if "--generate" in sys.argv:
            for question in (CASES[0][1], "What is the entrance fee for the observatory?"):
                result = app.ask(question, ids, True, INSTRUCT_MODEL, "hybrid")
                print(result.get("answer"), result["retrieval_performance"], flush=True)


if __name__ == "__main__":
    main()
