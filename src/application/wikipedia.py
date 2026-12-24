"""Small local Wikipedia-style knowledge index for offline retrieval."""
from __future__ import annotations
import json, re
import sqlite3
from pathlib import Path
from collections import Counter

WORD = re.compile(r"[\w']+", re.UNICODE)
STOP = {"the","what","who","was","were","is","are","of","a","an","in","to","for","and","how","does","do","can","this","that"}

class LocalKnowledge:
    def __init__(self, state):
        self.path = Path(state) / "knowledge" / "wikipedia.jsonl"
        self.path.parent.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _snippet(text, terms, width=2400):
        text = str(text)
        lower = text.lower()
        positions = [lower.find(term) for term in terms if lower.find(term) >= 0]
        start = max(0, (min(positions) if positions else 0) - 500)
        return text[start:start + width]

    def status(self):
        checkpoint = self.path.parent / "wikipedia-filtration.checkpoint.json"
        pages = 0
        try:
            pages = int(json.loads(checkpoint.read_text()).get("articles", 0))
        except (OSError, ValueError, TypeError):
            pass
        active = self._database()
        try:
            with sqlite3.connect(active) as db:
                active_pages = int(db.execute('SELECT count(*) FROM articles').fetchone()[0])
            pages = active_pages
        except sqlite3.Error:
            pass
        dump = self.path.parent / "enwiki-latest-pages-articles-multistream.xml.bz2"
        total = 27131096080
        size = dump.stat().st_size if dump.exists() else 0
        return {"installed": self.path.exists(), "pages": pages, "path": str(self.path), "index": str(active),
                "download": {"active": size < total and size > 0, "bytes": size, "total": total,
                              "complete": size >= total}}

    def search(self, query, limit=5):
        db_path = self._database()
        if db_path.exists():
            terms = [term for term in WORD.findall(query.lower()) if len(term) > 1]
            if terms:
                match = ' OR '.join('"'+term.replace('"','')+'"' for term in terms)
                try:
                    with sqlite3.connect(db_path) as db:
                        phrase = query.strip().lower().replace("'", "''")
                        exact = db.execute("SELECT title,text,url FROM articles WHERE title = ? COLLATE NOCASE LIMIT 1", (query.strip(),)).fetchone()
                        if exact:
                            rows = [exact]
                        else:
                            fts_match = ' AND '.join('"'+term.replace('"','')+'"' for term in terms if term not in STOP) or match
                            rows = db.execute("SELECT a.title,a.text,a.url FROM articles_fts JOIN articles a ON a.id=articles_fts.rowid WHERE articles_fts MATCH ? AND a.title NOT LIKE 'Template:%' AND a.title NOT LIKE 'Category:%' AND a.title NOT LIKE 'Wikipedia:%' AND a.title NOT LIKE 'Portal:%' AND a.title NOT LIKE 'File:%' ORDER BY CASE WHEN lower(a.title) LIKE '%'||?||'%' THEN -100 ELSE 0 END, bm25(articles_fts,5.0,1.0) LIMIT ?", (fts_match, phrase, limit)).fetchall()
                    return [{"title":title,"text":self._snippet(text, terms),"url":url} for title,text,url in rows]
                except sqlite3.Error:
                    pass
        terms = Counter(WORD.findall(query.lower()))
        hits = []
        if not terms or not self.path.exists(): return hits
        with self.path.open(encoding="utf-8") as f:
            for line in f:
                try: row = json.loads(line)
                except (ValueError, TypeError): continue
                title, text = str(row.get("title", "")), str(row.get("text", ""))
                hay = (title + " " + text).lower()
                score = sum(hay.count(term) * weight for term, weight in terms.items())
                if score: hits.append((score, {"title": title, "text": text[:2400], "url": row.get("url")}))
        hits.sort(key=lambda item: item[0], reverse=True)
        return [{**item, "text": self._snippet(item["text"], terms)} for _, item in hits[:limit]]

    def answer(self, workspace, question, model):
        from .general import generate
        hits = self.search(question)
        if not hits: return {"answer": "I could not find a relevant article in the offline Wikipedia collection.", "model_name": "Offline Wikipedia", "sources": []}
        context = "\n\n".join(f"[W{i}] {h['title']}\n{h['text']}" for i, h in enumerate(hits, 1))
        turns = [{"role":"system","content":"Answer only from the supplied offline Wikipedia excerpts. Cite claims with [W1], [W2]. If the excerpts do not support the answer, say that clearly."},{"role":"user","content":question+"\n\nOffline excerpts:\n"+context}]
        result = generate(workspace, model, turns, True, "Wikipedia", question, "instant")
        result["model_name"] = "Offline Wikipedia · " + model
        result["sources"] = [{"label":f"[W{i}]", "title":h["title"], "url":h.get("url")} for i,h in enumerate(hits,1)]
        return result
    def _database(self):
        v2 = self.path.with_name('wikipedia-merged-v2.sqlite3')
        if v2.exists():
            try:
                with sqlite3.connect(v2) as db:
                    meta = dict(db.execute('SELECT key,value FROM metadata').fetchall())
                sources = {'original': self.path, 'category': self.path.parent / 'wikipedia-category.staging.jsonl'}
                current = {label: {'dev': p.stat().st_dev, 'ino': p.stat().st_ino, 'size': p.stat().st_size, 'mtime_ns': p.stat().st_mtime_ns} for label,p in sources.items()}
                recorded = json.loads(meta.get('identities','{}'))
                if meta.get('complete') == '1' and all(self._same_source_identity(recorded.get(label, {}), current[label]) for label in current):
                    return v2
            except (OSError, sqlite3.Error, ValueError, TypeError):
                pass
        merged = self.path.with_name('wikipedia-merged.sqlite3')
        checkpoint = self.path.parent / 'wikipedia-merged.checkpoint.json'
        try:
            if merged.exists() and json.loads(checkpoint.read_text()).get('complete'):
                return merged
        except (OSError, ValueError, TypeError):
            pass
        return self.path.with_suffix('.sqlite3')

    @staticmethod
    def _same_source_identity(recorded, current):
        if recorded == current:
            return True
        # macOS can remount the same volume with a new st_dev after sleep/reboot.
        keys = ('ino', 'size', 'mtime_ns')
        return all(recorded.get(key) == current.get(key) for key in keys)

