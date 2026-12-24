import json,sqlite3
from scripts.merge_wikipedia_corpora import main

def test_merge_deduplicates_and_preserves_provenance(tmp_path,monkeypatch):
    k=tmp_path/'knowledge';k.mkdir()
    (k/'wikipedia.jsonl').write_text(json.dumps({'title':'Python','text':'original','url':'u'})+'\n'+json.dumps({'title':'Math','text':'numbers','url':'m'})+'\n')
    (k/'wikipedia-category.staging.jsonl').write_text(json.dumps({'title':'Python','text':'category','url':'u','categories':['Programming languages']})+'\n'+json.dumps({'title':'History','text':'past','url':'h','categories':['History']})+'\n')
    monkeypatch.setattr('sys.argv',['merge_wikipedia_corpora.py','--workspace',str(tmp_path)]);main()
    db=sqlite3.connect(k/'wikipedia-merged.sqlite3');rows=db.execute('select title,sources,categories from articles order by title').fetchall()
    assert [r[0] for r in rows]==['History','Math','Python']; assert rows[-1][1]=='["original","category"]'; assert 'Programming languages' in rows[-1][2]
