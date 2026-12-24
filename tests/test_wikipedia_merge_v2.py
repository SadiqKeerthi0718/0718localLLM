import json,sqlite3
from scripts.merge_wikipedia_corpora_v2 import main

def write_sources(tmp, original, category):
    k=tmp/'knowledge';k.mkdir();(k/'wikipedia.jsonl').write_text(''.join(json.dumps(x)+'\n' for x in original));(k/'wikipedia-category.staging.jsonl').write_text(''.join(json.dumps(x)+'\n' for x in category));return k

def test_v2_union_resume_and_metadata(tmp_path,monkeypatch):
    k=write_sources(tmp_path,[{'title':'Python','text':'a'},{'title':'Math','text':'b'}],[{'title':'Python','text':'c','categories':['Programming','Languages']},{'title':'History','text':'d','categories':['History','Europe']},{'title':'Template:x','text':'bad'}])
    monkeypatch.setattr('sys.argv',['merge_wikipedia_corpora_v2.py','--workspace',str(tmp_path)]);main()
    db=sqlite3.connect(k/'wikipedia-merged-v2.sqlite3');rows=db.execute('select title,sources,categories from articles order by title').fetchall();meta=dict(db.execute('select key,value from metadata'))
    assert [r[0] for r in rows]==['History','Math','Python'];assert json.loads(rows[-1][1])==['category','original'];assert set(json.loads(rows[-1][2]))=={'Programming','Languages'};assert meta['complete']=='1';assert json.loads(meta['rejected'])['category']==1
    main()

def test_v2_rejects_changed_source(tmp_path,monkeypatch):
    k=write_sources(tmp_path,[{'title':'One','text':'a'}],[{'title':'Two','text':'b'}]);monkeypatch.setattr('sys.argv',['merge_wikipedia_corpora_v2.py','--workspace',str(tmp_path)]);main();(k/'wikipedia.jsonl').write_text('{"title":"changed","text":"x"}\n')
    try:main()
    except SystemExit as exc:assert 'identity' in str(exc)
    else:raise AssertionError('changed source was accepted')
