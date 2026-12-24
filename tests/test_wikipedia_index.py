import json, sqlite3
from src.application.wikipedia import LocalKnowledge

def test_fts_retrieval_prioritizes_exact_title(tmp_path):
    folder=tmp_path/'knowledge';folder.mkdir();path=folder/'wikipedia.jsonl'
    rows=[{'title':'Python (programming language)','text':'Python is a programming language.','url':'u1'}, {'title':'Computer programming','text':'Programming uses algorithms.','url':'u2'}, {'title':'Wikipedia:Programming archive','text':'archive','url':'u3'}]
    path.write_text(''.join(json.dumps(r)+'\n' for r in rows))
    db=sqlite3.connect(folder/'wikipedia.sqlite3');db.execute('CREATE TABLE articles(id INTEGER PRIMARY KEY,title TEXT,text TEXT,url TEXT)');db.execute('CREATE VIRTUAL TABLE articles_fts USING fts5(title,text,content=articles,content_rowid=id)');db.executemany('INSERT INTO articles(title,text,url) VALUES(?,?,?)',[(r['title'],r['text'],r['url']) for r in rows]);db.execute("INSERT INTO articles_fts(articles_fts) VALUES('rebuild')");db.commit();db.close()
    result=LocalKnowledge(tmp_path).search('computer programming',2)
    assert result[0]['title']=='Computer programming'
    assert all(not r['title'].startswith('Wikipedia:') for r in result)

def test_fallback_search_works_without_sqlite(tmp_path):
    folder=tmp_path/'knowledge';folder.mkdir();(folder/'wikipedia.jsonl').write_text(json.dumps({'title':'Mathematics','text':'Study of numbers','url':'u'})+'\n')
    assert LocalKnowledge(tmp_path).search('numbers')[0]['title']=='Mathematics'

def test_source_identity_allows_remount_but_rejects_content_change():
    same={'dev':1,'ino':2,'size':3,'mtime_ns':4}; remount={'dev':9,'ino':2,'size':3,'mtime_ns':4}; changed={'dev':9,'ino':2,'size':4,'mtime_ns':4}
    assert LocalKnowledge._same_source_identity(same,remount)
    assert not LocalKnowledge._same_source_identity(same,changed)
