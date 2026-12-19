"""Held-out local reference PDFs. Targets are module and page, not answer grades."""
import importlib
import inspect
import json
from pathlib import Path
import tempfile
import pymupdf
from src.application.service import Workspace
from src.retrieval.reranker import CrossEncoderReranker

SPEC = """json dumps loads dump load JSONDecoder
re search match sub split findall
os getcwd listdir mkdir walk rename
os.path join exists basename dirname splitext
random choice choices sample randint shuffle
textwrap fill wrap indent dedent shorten
csv reader writer DictReader DictWriter Sniffer
glob glob iglob escape
calendar isleap leapdays weekday monthrange monthcalendar
bisect bisect_left bisect_right insort_left insort_right
copy copy deepcopy
time time sleep gmtime localtime strftime
collections Counter deque defaultdict namedtuple ChainMap
contextlib contextmanager closing suppress redirect_stdout ExitStack
heapq heappush heappop heapify nlargest nsmallest"""


EXTRA = """base64 b64encode b64decode urlsafe_b64encode urlsafe_b64decode
binascii hexlify unhexlify crc32
gzip compress decompress open
zlib compress decompress crc32
ipaddress ip_address ip_network ip_interface
urllib.parse urlparse urlsplit urljoin quote unquote
pickle dumps loads dump load
hashlib sha256 sha512 blake2b
struct pack unpack calcsize
tempfile TemporaryFile NamedTemporaryFile mkdtemp gettempdir"""


def run(app, spec=SPEC, output="reference_results"):
    ids, tasks = [], []
    for line in spec.splitlines():
        module, *names = line.split()
        lib = importlib.import_module(module)
        pdf = pymupdf.open()
        for i, name in enumerate(names, 1):
            doc = inspect.getdoc(getattr(lib, name)) or ""
            text = module + "." + name + "\n" + doc[:560]
            assert pdf.new_page().insert_textbox((45, 50, 550, 780), text, fontsize=11) >= 0
            tasks.append((f"What does {module}.{name} do?", module + ".pdf", i))
        ids.append(app.ingest(module + ".pdf", pdf.tobytes())["document"]["id"])
    retriever, _ = app._build_hybrid(ids)
    models = {"stock": CrossEncoderReranker(), "tuned": CrossEncoderReranker(
        model_name=str(Path(".aeg_workspace/reference-ranker").resolve()))}
    rows = []
    for q, filename, page in tasks:
        items = retriever.retrieve(q, final_top_k=10)
        results = {"hybrid": items}
        for name, model in models.items():
            results[name] = model.rerank(q, items, top_k=5)
        row = {"question": q, "file": filename, "page": page}
        for key, hits in results.items():
            row[key] = next((i for i, h in enumerate(hits[:5], 1)
                             if (h.metadata["filename"], h.metadata["page_number"]) == (filename, page)), None)
        rows.append(row)
    for name in results:
        print(name, len(rows), sum(r[name] == 1 for r in rows), sum(bool(r[name]) for r in rows))
    Path(f"evaluation/{output}.json").write_text(json.dumps(rows, indent=2))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        run(Workspace(Path(folder)))
    with tempfile.TemporaryDirectory() as folder:
        run(Workspace(Path(folder)), EXTRA, "fresh_reference_results")
