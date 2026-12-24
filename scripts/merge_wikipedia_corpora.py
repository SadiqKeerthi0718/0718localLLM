"""Stream and atomically merge ATLAS Wikipedia corpora into a provenance-aware FTS index."""
import argparse,json,os,sqlite3,time
from pathlib import Path

def atomic_json(path,data):
    tmp=path.with_suffix(path.suffix+'.tmp')
    tmp.write_text(json.dumps(data),encoding='utf8');os.replace(tmp,path)

def main():
    p=argparse.ArgumentParser();p.add_argument('--workspace',type=Path,default=Path('.aeg_workspace'));a=p.parse_args();folder=a.workspace.resolve()/'knowledge';folder.mkdir(parents=True,exist_ok=True)
    original=folder/'wikipedia.jsonl';candidate=folder/'wikipedia-category.staging.jsonl';dbpath=folder/'wikipedia-merged.sqlite3';staging=folder/'wikipedia-merged.sqlite3.staging';ck=folder/'wikipedia-merged.checkpoint.json'
    if not original.exists() or not candidate.exists():raise SystemExit('Both verified corpora are required.')
    sources=[('original',original),('category',candidate)];identities={label:[p.stat().st_dev,p.stat().st_ino,p.stat().st_size,p.stat().st_mtime_ns] for label,p in sources};state=json.loads(ck.read_text()) if ck.exists() else {'source':0,'offset':0,'counts':{},'rejected':{},'identities':identities,'complete':False}
    if state.get('identities') and state['identities'] != identities: raise SystemExit('Input corpus identity changed; refusing resume.')
    if state.get('complete') and dbpath.exists():print('Merged index already complete');return
    if state.get('source',0) and not staging.exists(): raise SystemExit('Checkpoint exists but staging database is missing.')
    if not staging.exists():
        db=sqlite3.connect(staging);db.execute('PRAGMA journal_mode=WAL');db.execute('CREATE TABLE articles(id INTEGER PRIMARY KEY,title TEXT UNIQUE NOT NULL,text TEXT NOT NULL,url TEXT,sources TEXT NOT NULL,categories TEXT NOT NULL)');db.execute('CREATE VIRTUAL TABLE articles_fts USING fts5(title,text,content=articles,content_rowid=id)');db.commit();db.close()
    db=sqlite3.connect(staging);offset=state.get('offset',0);start_source=state.get('source',0);counts=state.get('counts',{});rejected=state.get('rejected',{})
    try:
      for si in range(start_source,len(sources)):
        label,path=sources[si];position=offset if si==start_source else 0;processed=counts.get(label,0)
        with path.open('rb') as src:
          src.seek(position);batch=[]
          while True:
            line_start=src.tell();line=src.readline()
            if not line:break
            try:r=json.loads(line)
            except ValueError:rejected[label]=rejected.get(label,0)+1;continue
            title=r.get('title');text=r.get('text');
            if not isinstance(title,str) or not isinstance(text,str) or not title.strip() or not text.strip():rejected[label]=rejected.get(label,0)+1;continue
            if title.split(':',1)[0].lower() in {'template','category','wikipedia','portal','file','talk','user','help','draft','module'}:rejected[label]=rejected.get(label,0)+1;continue
            sources_json=json.dumps([label]);cats=json.dumps(r.get('categories',[]) if isinstance(r.get('categories'),list) else [])
            batch.append((title.strip(),text,r.get('url'),sources_json,cats));processed+=1
            if len(batch)>=1000:
                db.executemany('INSERT INTO articles(title,text,url,sources,categories) VALUES(?,?,?,?,?) ON CONFLICT(title) DO UPDATE SET sources=CASE WHEN EXISTS(SELECT 1 FROM json_each(articles.sources) WHERE value=?) THEN articles.sources ELSE json_insert(articles.sources,\'$[#]\',?) END, categories=CASE WHEN ?=\'\' OR EXISTS(SELECT 1 FROM json_each(articles.categories) WHERE value=?) THEN articles.categories ELSE json_insert(articles.categories,\'$[#]\',?) END',[(x[0],x[1],x[2],x[3],x[4],label,label, json.loads(x[4])[0] if json.loads(x[4]) else '',json.loads(x[4])[0] if json.loads(x[4]) else '',json.loads(x[4])[0] if json.loads(x[4]) else '') for x in batch]);db.commit();batch.clear()
            if processed%10000==0:atomic_json(ck,{'source':si,'offset':src.tell(),'counts':{**counts,label:processed},'rejected':rejected,'identities':identities,'complete':False,'updated':time.time()})
          if batch:
            db.executemany('INSERT INTO articles(title,text,url,sources,categories) VALUES(?,?,?,?,?) ON CONFLICT(title) DO UPDATE SET sources=CASE WHEN EXISTS(SELECT 1 FROM json_each(articles.sources) WHERE value=?) THEN articles.sources ELSE json_insert(articles.sources,\'$[#]\',?) END, categories=CASE WHEN ?=\'\' OR EXISTS(SELECT 1 FROM json_each(articles.categories) WHERE value=?) THEN articles.categories ELSE json_insert(articles.categories,\'$[#]\',?) END',[(x[0],x[1],x[2],x[3],x[4],label,label, json.loads(x[4])[0] if json.loads(x[4]) else '',json.loads(x[4])[0] if json.loads(x[4]) else '',json.loads(x[4])[0] if json.loads(x[4]) else '') for x in batch]);db.commit()
        counts[label]=processed;offset=0;atomic_json(ck,{'source':si+1,'offset':0,'counts':counts,'rejected':rejected,'identities':identities,'complete':False,'updated':time.time()})
      db.execute("INSERT INTO articles_fts(articles_fts) VALUES('rebuild')");db.commit();db.close();os.replace(staging,dbpath);atomic_json(ck,{'source':len(sources),'offset':0,'counts':counts,'rejected':rejected,'identities':identities,'complete':True,'updated':time.time()});print('Merged index published',counts,'rejected',rejected)
    finally:
      db.close()
if __name__=='__main__':main()
