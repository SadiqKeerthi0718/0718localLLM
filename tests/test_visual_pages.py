import pymupdf
from src.ingestion.layout import enrich


def test_table_preserves_cell_relationships_and_skips_caption(monkeypatch):
    doc = pymupdf.open()
    page = doc.new_page(width=500, height=250)
    for x in (40, 200, 360):
        page.draw_line((x, 30), (x, 150))
    for y in (30, 70, 110, 150):
        page.draw_line((40, y), (360, y))
    for i, line in enumerate([("Group", "Seats"), ("Orion", "42"), ("Vega", "31")]):
        for j, value in enumerate(line):
            page.insert_text((50 + 160 * j, 56 + i * 40), value, fontsize=16)
    stats = dict(tables=0, issues=[], captions=[], attempts=0, skipped=0)
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **kw: None)
    text = enrich(page, "", True, stats)
    assert "Group: Orion | Seats: 42" in text and "Group: Vega | Seats: 31" in text
    assert stats["tables"] == 1 and not stats["attempts"]


def test_vision_failure_keeps_source_text(monkeypatch):
    doc = pymupdf.open()
    page = doc.new_page()
    page.draw_rect((10, 10, 200, 200))
    stats = dict(tables=0, issues=[], captions=[], attempts=0, skipped=0)

    def offline(*args, **kwargs):
        raise OSError("offline")

    monkeypatch.setattr("urllib.request.urlopen", offline)
    assert enrich(page, "Original", True, stats) == "Original"
    assert stats["issues"] == [1] and not stats["captions"]
