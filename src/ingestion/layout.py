"""Local OCR for image pages and spatial ordering for native PDF text."""
from pathlib import Path
import subprocess
import logging
from functools import lru_cache
import tempfile


@lru_cache(maxsize=1)
def _helper():
    bundled = Path(__file__).with_name("recognize")
    if bundled.is_file():
        return None, str(bundled)
    folder = tempfile.TemporaryDirectory()
    executable = str(Path(folder.name) / "recognize")
    subprocess.run(["/usr/bin/swiftc", str(Path(__file__).with_name("recognize.swift")), "-o", executable],
                   timeout=120, check=True, capture_output=True)
    return folder, executable


def page_text(page):
    try:
        return _extract(page)
    except (OSError, subprocess.SubprocessError) as exc:
        logging.warning("Local OCR unavailable on page %s: %s", page.number + 1, exc)
        return page.get_text("text", sort=True) or ""


def _extract(page):
    text = page.get_text("text", sort=True) or ""
    if len(text.strip()) >= 5 or not page.get_images():
        return text
    with tempfile.TemporaryDirectory() as folder:
        image = Path(folder) / "page.png"
        import pymupdf as fitz
        scale = min(2.5, 2600 / max(page.rect.width, page.rect.height, 1))
        page.get_pixmap(matrix=fitz.Matrix(scale, scale)).save(str(image))
        result = subprocess.run(
            [_helper()[1], str(image)],
            capture_output=True, text=True, timeout=90, check=True)
        return result.stdout.strip() or text


def enrich(page, text, vision, stats):
    """Recover ruled tables and optionally describe illustrated pages locally."""
    before = stats["tables"]
    drawings = page.get_drawings()
    if len(drawings) >= 3:
        try:
            tables = page.find_tables(strategy="lines").tables
            for table in tables:
                rows = [[page.get_textbox(cell).strip().replace("\n", " ") if cell else ""
                         for cell in row.cells] for row in table.rows]
                if len(rows) < 2 or len(rows[0]) < 2:
                    continue
                for row in rows[1:]:
                    text += "\nTable row | " + " | ".join(
                        f"{header or i}: {cell or ''}" for i, (header, cell) in enumerate(zip(rows[0], row), 1)
                        if header or cell)
                stats["tables"] += 1
        except Exception:
            logging.exception("Skipping table extraction on page %d", page.number + 1)
            stats["issues"].append(page.number + 1)
    if stats["tables"] > before or not vision or not (page.get_images() or drawings):
        return text
    if stats["attempts"] >= 6:
        stats["skipped"] += 1
        return text
    stats["attempts"] += 1
    try:
        import base64
        import json
        import urllib.request
        import pymupdf
        scale = min(2, 1200 / max(1, page.rect.width, page.rect.height))
        image = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale)).tobytes("png")
        body = dict(model="moondream:latest", stream=False, keep_alive="2m",
                    prompt="Describe the visible picture or diagram, its labels and connections. Avoid speculation.",
                    images=[base64.b64encode(image).decode()], options=dict(temperature=0, num_predict=120))
        request = urllib.request.Request("http://127.0.0.1:11434/api/generate", json.dumps(body).encode(),
                                         {"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=60) as response:
            caption = json.load(response)["response"].strip()
        if not caption:
            raise ValueError("No caption")
        stats["captions"].append(page.number + 1)
        return text + "\n[Unverified AI image description] " + caption
    except Exception:
        logging.exception("Caption unavailable for page %d", page.number + 1)
        stats["issues"].append(page.number + 1)
        return text
