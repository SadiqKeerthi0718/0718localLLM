"""Checkpointed category-aware Wikipedia staging pass.

The existing verified JSONL is never modified. This creates a separate candidate
file with selection reasons and detected categories.
"""
import argparse,bz2,fcntl,json,os,re,time,xml.etree.ElementTree as ET
from pathlib import Path
from resume_wikipedia_filter import member,identity

NAMESPACE=re.compile(r"^(template|category|wikipedia|portal|file|talk|user|help|draft|module):",re.I)
CATEGORY=re.compile(r"\[\[Category:([^\]|]+)",re.I)
TOPICS=re.compile(r"(comput|programm|software|mathemat|physics|chemistry|biology|science|histor|medic|health|disease|biograph|scientist|engineer|technolog|artificial intelligence)",re.I)

def main():
 p=argparse.ArgumentParser();p.add_argument('dump',type=Path);p.add_argument('--workspace',type=Path,default=Path('.aeg_workspace'));p.add_argument('--max-bytes',type=int,default=12000);p.add_argument('--max-members',type=int);a=p.parse_args();d=a.dump.resolve(strict=True);folder=a.workspace.resolve()/'knowledge';folder.mkdir(parents=True,exist_ok=True);out=folder/'wikipedia-category.staging.jsonl';ck=folder/'wikipedia-category.checkpoint.json';lock=folder/'wikipedia-category.lock'
 with lock.open('a') as lf:
  fcntl.flock(lf,fcntl.LOCK_EX);srcid=identity(d);state=json.loads(ck.read_text()) if ck.exists() else None
  if state and state['source']!=srcid:raise SystemExit('Dump identity changed; staging preserved.')
  offset=state.get('offset',0) if state else 0;count=state.get('articles',0) if state else 0;members=0
  mode='ab' if out.exists() and offset else 'wb'
  with d.open('rb') as src, out.open(mode) as outf:
   src.seek(offset)
   while src.tell()<srcid[2]:
    raw=member(src);members+=1
    if not raw:continue
    try:root=ET.fromstring(raw if raw.rstrip().endswith(b'</mediawiki>') else b'<root>'+raw+b'</root>')
    except ET.ParseError:continue
    for page in root.iter():
     if not page.tag.endswith('page'):continue
     title=next((x.text for x in page.iter() if x.tag.endswith('title')), '') or '';text=next((x.text for x in page.iter() if x.tag.endswith('text')), '') or ''
     if NAMESPACE.match(title) or not text or re.search(r'^\s*#redirect\b',text,re.I):continue
     cats=[c.strip() for c in CATEGORY.findall(text) if c.strip()];matched=[c for c in cats if TOPICS.search(c)]
     reason='category' if matched else ('title' if TOPICS.search(title) else '')
     if not reason:continue
     row={'title':title,'text':text[:a.max_bytes],'url':'https://en.wikipedia.org/wiki/'+title.replace(' ','_'),'selection_reason':reason,'categories':matched[:12]}
     outf.write((json.dumps(row,ensure_ascii=False)+'\n').encode());count+=1
    if members%10==0:
     outf.flush();os.fsync(outf.fileno());ck.write_text(json.dumps({'source':srcid,'offset':src.tell(),'articles':count,'updated':time.time()}))
    if a.max_members and members>=a.max_members:break
   outf.flush();os.fsync(outf.fileno());ck.write_text(json.dumps({'source':srcid,'offset':src.tell(),'articles':count,'complete':src.tell()>=srcid[2],'updated':time.time()}))
 print(f'{count} staged articles at {out}')
if __name__=='__main__':main()
