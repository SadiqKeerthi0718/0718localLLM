import bz2, json
from scripts.category_wikipedia_pass_v2 import main

def test_category_pass_checkpoint_resume(tmp_path, monkeypatch):
    xml=b'''<mediawiki><page><title>Python</title><ns>0</ns><revision><text>[[Category:Programming languages]] Python text</text></revision></page><page><title>User:Ignore</title><ns>2</ns><revision><text>[[Category:Programming]]</text></revision></page></mediawiki>'''
    dump=tmp_path/'dump.bz2';dump.write_bytes(bz2.compress(xml));ws=tmp_path/'ws'
    monkeypatch.setattr('sys.argv',['category_wikipedia_pass_v2.py',str(dump),'--workspace',str(ws)])
    main();rows=(ws/'knowledge/wikipedia-category-v2.staging.jsonl').read_text().splitlines()
    assert len(rows)==1 and json.loads(rows[0])['selection_reason']=='category'
    state=json.loads((ws/'knowledge/wikipedia-category-v2.checkpoint.json').read_text())
    assert state['complete'] and state['output_offset']==(ws/'knowledge/wikipedia-category-v2.staging.jsonl').stat().st_size
