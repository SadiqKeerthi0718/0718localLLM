"""Import a filtered Wikimedia/Kaikki-style JSONL collection into ATLAS.

Each record must contain ``title`` and ``text``. Optional ``url`` is retained.
"""
import argparse, json
from pathlib import Path

def main():
    p=argparse.ArgumentParser();p.add_argument("source");p.add_argument("--workspace",default=".aeg_workspace");a=p.parse_args()
    out=Path(a.workspace)/"knowledge"/"wikipedia.jsonl";out.parent.mkdir(parents=True,exist_ok=True)
    count=0
    with Path(a.source).open(encoding="utf-8") as src, out.open("w",encoding="utf-8") as dst:
        for line in src:
            try: row=json.loads(line)
            except ValueError: continue
            title=row.get("title") or row.get("name");text=row.get("text") or row.get("contents") or row.get("extract")
            if isinstance(title,str) and isinstance(text,str) and text.strip():
                dst.write(json.dumps({"title":title.strip(),"text":text.strip(),"url":row.get("url")},ensure_ascii=False)+"\n");count+=1
    print(f"Imported {count} articles into {out}")
if __name__=="__main__":main()
