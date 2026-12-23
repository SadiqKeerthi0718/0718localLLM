"""Safer resumable category pass with atomic checkpoints and exact output offsets."""
import argparse,bz2,fcntl,json,os,re,time,xml.etree.ElementTree as ET,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
from resume_wikipedia_filter import member,identity

NAMESPACE=re.compile(r"^(template|category|wikipedia|portal|file|talk|user|help|draft|module):",re.I)
CATEGORY=re.compile(r"\[\[Category:([^\]|]+)",re.I)
TOPICS=re.compile(r"(comput|programm|software|mathemat|physics|chemistry|biology|science|histor|medic|health|disease|biograph|scientist|engineer|technolog|artificial intelligence)",re.I)

def atomic(path,payload):
    temp=path.with_suffix(path.suffix+'.tmp')
    with temp.open('w',encoding='utf-8') as f:json.dump(payload,f);f.flush();os.fsync(f.fileno())
    os.replace(temp,path)

def main():
    p=argparse.ArgumentParser();p.add_argument('dump',type=Path);p.add_argument('--workspace',type=Path,default=Path('.aeg_workspace'));p.add_argument('--max-members',type=int);a=p.parse_args();dump=a.dump.resolve(strict=True);folder=a.workspace.resolve()/'knowledge';folder.mkdir(parents=True,exist_ok=True);out=folder/'wikipedia-category-v2.staging.jsonl';ck=folder/'wikipedia-category-v2.checkpoint.json';lock=folder/'wikipedia-category-v2.lock'
    with lock.open('a') as lf:
      fcntl.flock(lf,fcntl.LOCK_EX);source=identity(dump);state=json.loads(ck.read_text()) if ck.exists() else None
      if state and state['source']!=source:raise SystemExit('Source identity changed.')
      if state and (not out.exists() or out.stat().st_size<state['output_offset']):raise SystemExit('Output is shorter than checkpoint.')
      offset=state.get('compressed_offset',0) if state else 0;output_offset=state.get('output_offset',0) if state else 0;count=state.get('articles',0) if state else 0
      with dump.open('rb') as src, out.open('r+b' if out.exists() else 'w+b') as dst:
        src.seek(offset);dst.truncate(output_offset);dst.seek(output_offset);members=0
        while src.tell()<source[2]:
          raw=member(src);members+=1
          try:root=ET.fromstring(raw if raw.rstrip().endswith(b'</mediawiki>') else b'<root>'+raw+b'</root>')
          except ET.ParseError as exc:raise RuntimeError(f'Malformed XML member at {src.tell()}: {exc}') from exc
          for page in root.iter():
            if not page.tag.endswith('page'):continue
            title=next((x.text for x in page.iter() if x.tag.endswith('title')), '') or '';ns=next((x.text for x in page.iter() if x.tag.endswith('ns')), '0') or '0';text=next((x.text for x in page.iter() if x.tag.endswith('text')), '') or ''
            if ns!='0' or NAMESPACE.match(title) or not text or re.search(r'^\s*#redirect\b',text,re.I):continue
            cats=[c.strip() for c in CATEGORY.findall(text) if c.strip()];matched=[c for c in cats if TOPICS.search(c)]
            reason='category' if matched else ('title' if TOPICS.search(title) else '')
            if not reason:continue
            row={'title':title,'text':text[:12000],'url':'https://en.wikipedia.org/wiki/'+title.replace(' ','_'),'selection_reason':reason,'categories':matched[:12]};dst.write((json.dumps(row,ensure_ascii=False)+'\n').encode());count+=1
          if members%10==0:
            dst.flush();os.fsync(dst.fileno());atomic(ck,{'source':source,'compressed_offset':src.tell(),'output_offset':dst.tell(),'articles':count,'complete':False,'updated':time.time()})
          if a.max_members and members>=a.max_members:break
        dst.flush();os.fsync(dst.fileno());atomic(ck,{'source':source,'compressed_offset':src.tell(),'output_offset':dst.tell(),'articles':count,'complete':src.tell()>=source[2],'updated':time.time()})
    print(f'{count} staged articles')
if __name__=='__main__':main()
