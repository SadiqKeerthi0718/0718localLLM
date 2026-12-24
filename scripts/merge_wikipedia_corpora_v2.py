"""Durable, provenance-aware Wikipedia merge with transactional resume state."""
import argparse,json,os,sqlite3,time
from pathlib import Path

NS={'template','category','wikipedia','portal','file','talk','user','help','draft','module'}

def ident(path):
    s=path.stat();return {'dev':s.st_dev,'ino':s.st_ino,'size':s.st_size,'mtime_ns':s.st_mtime_ns}

def main():
    p=argparse.ArgumentParser();p.add_argument('--workspace',type=Path,default=Path('.aeg_workspace'));a=p.parse_args();folder=a.workspace.resolve()/'knowledge';folder.mkdir(parents=True,exist_ok=True)
    sources=[('original',folder/'wikipedia.jsonl'),('category',folder/'wikipedia-category.staging.jsonl')]
    if any(not path.exists() for _,path in sources):raise SystemExit('Both source corpora are required.')
    identities={label:ident(path) for label,path in sources}; staging=folder/'wikipedia-merged-v2.sqlite3.staging'; final=folder/'wikipedia-merged-v2.sqlite3'
    if final.exists():
        with sqlite3.connect(final) as existing:
            recorded=dict(existing.execute('SELECT key,value FROM metadata').fetchall()).get('identities')
        if recorded and json.loads(recorded)!=identities: raise SystemExit('Published V2 source identity changed; rebuild required.')
    db=sqlite3.connect(staging);db.execute('PRAGMA journal_mode=WAL');db.execute('CREATE TABLE IF NOT EXISTS metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL)');db.execute('CREATE TABLE IF NOT EXISTS articles(id INTEGER PRIMARY KEY,title TEXT UNIQUE NOT NULL,text TEXT NOT NULL,url TEXT,sources TEXT NOT NULL,categories TEXT NOT NULL)');db.execute('CREATE VIRTUAL TABLE IF NOT EXISTS articles_fts USING fts5(title,text,content=articles,content_rowid=id)');db.commit()
    meta=dict(db.execute('SELECT key,value FROM metadata').fetchall())
    if not meta.get('identities'):
        db.execute("INSERT OR REPLACE INTO metadata(key,value) VALUES('identities',?)",(json.dumps(identities,sort_keys=True),));db.commit();meta['identities']=json.dumps(identities,sort_keys=True)
    if meta.get('identities') and json.loads(meta['identities'])!=identities:raise SystemExit('Source identity changed since staging began.')
    if meta.get('complete')=='1': print('V2 index already complete');db.close();return
    db.execute("INSERT OR REPLACE INTO metadata(key,value) VALUES('identities',?)",(json.dumps(identities,sort_keys=True),));db.commit()
    start=int(meta.get('source','0')); offset=int(meta.get('offset','0'));counts=json.loads(meta.get('counts','{}'));rejected=json.loads(meta.get('rejected','{}'))
    upsert="""INSERT INTO articles(title,text,url,sources,categories) VALUES(?,?,?,?,?) ON CONFLICT(title) DO UPDATE SET
    sources=(SELECT json_group_array(value) FROM (SELECT value FROM json_each(articles.sources) UNION SELECT value FROM json_each(excluded.sources))),
    categories=(SELECT json_group_array(value) FROM (SELECT value FROM json_each(articles.categories) UNION SELECT value FROM json_each(excluded.categories)))"""
    try:
      for si in range(start,len(sources)):
        label,path=sources[si];pos=offset if si==start else 0;processed=counts.get(label,0)
        with path.open('rb') as src:
          src.seek(pos)
          while True:
            line_start=src.tell();line=src.readline()
            if not line:break
            try:row=json.loads(line)
            except ValueError:rejected[label]=rejected.get(label,0)+1;continue
            title=row.get('title');text=row.get('text')
            if not isinstance(title,str) or not isinstance(text,str) or not title.strip() or not text.strip() or title.split(':',1)[0].lower() in NS:
                rejected[label]=rejected.get(label,0)+1;continue
            cats=sorted({str(x) for x in row.get('categories',[]) if isinstance(x,str) and x.strip()})
            db.execute('BEGIN');db.execute(upsert,(title.strip(),text,row.get('url'),json.dumps([label]),json.dumps(cats)));processed+=1
            if processed%1000==0:
                db.execute("INSERT OR REPLACE INTO metadata(key,value) VALUES('source',?),('offset',?),('counts',?),('rejected',?),('updated',?)",(str(si),str(src.tell()),json.dumps({**counts,label:processed}),json.dumps(rejected),str(time.time())))
            db.commit()
        counts[label]=processed;offset=0;db.execute('BEGIN');db.execute("INSERT OR REPLACE INTO metadata(key,value) VALUES('source',?),('offset',?),('counts',?),('rejected',?),('updated',?)",(str(si+1),'0',json.dumps(counts),json.dumps(rejected),str(time.time())));db.commit()
      db.execute('CREATE INDEX IF NOT EXISTS idx_articles_title_nocase ON articles(title COLLATE NOCASE)');db.execute("INSERT INTO articles_fts(articles_fts) VALUES('rebuild')");db.execute("INSERT OR REPLACE INTO metadata(key,value) VALUES('count',?),('complete','1'),('updated',?)",(str(db.execute('SELECT count(*) FROM articles').fetchone()[0]),str(time.time())));db.commit()
      db.execute('PRAGMA wal_checkpoint(TRUNCATE)');db.commit();db.close();os.replace(staging,final);print('Published V2',counts,rejected)
    finally:
      try:db.close()
      except Exception:pass

if __name__=='__main__':main()
