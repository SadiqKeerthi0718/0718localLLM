"""Build a replaceable SQLite FTS index from ATLAS's verified Wikipedia JSONL."""
import argparse, json, sqlite3
from pathlib import Path

def main():
    p=argparse.ArgumentParser();p.add_argument('--workspace',default='.aeg_workspace');a=p.parse_args()
    folder=Path(a.workspace)/'knowledge';source=folder/'wikipedia.jsonl';staging=folder/'wikipedia.sqlite3.staging';final=folder/'wikipedia.sqlite3'
    if not source.exists():raise SystemExit('Wikipedia JSONL corpus not found.')
    if staging.exists():staging.unlink()
    db=sqlite3.connect(staging);db.execute('PRAGMA journal_mode=OFF');db.execute('PRAGMA synchronous=OFF');db.execute('CREATE TABLE articles(id INTEGER PRIMARY KEY,title TEXT NOT NULL,text TEXT NOT NULL,url TEXT)');db.execute('CREATE VIRTUAL TABLE articles_fts USING fts5(title,text,content=articles,content_rowid=id)')
    batch=[]
    with source.open(encoding='utf-8') as src:
        for line in src:
            try:r=json.loads(line)
            except ValueError:continue
            if isinstance(r.get('title'),str) and isinstance(r.get('text'),str):batch.append((r['title'],r['text'],r.get('url')))
            if len(batch)>=1000:
                db.executemany('INSERT INTO articles(title,text,url) VALUES(?,?,?)',batch);batch.clear()
        if batch:db.executemany('INSERT INTO articles(title,text,url) VALUES(?,?,?)',batch)
    db.execute("INSERT INTO articles_fts(articles_fts) VALUES('rebuild')");db.commit();db.execute('CREATE INDEX idx_articles_title ON articles(title)');db.commit();db.close();staging.replace(final);print(f'Built {final}')
if __name__=='__main__':main()
