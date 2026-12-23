"""Stream a Wikimedia XML dump into ATLAS's compact JSONL knowledge format."""
import argparse, bz2, json, re, xml.etree.ElementTree as ET
from pathlib import Path

PATTERNS = re.compile(r"(computer|computing|software|programming|mathematics|mathematical|physics|chemistry|biology|science|history|medicine|medical|disease|health|biography|people|scientist|engineer|technology|artificial intelligence)", re.I)

def main():
    p=argparse.ArgumentParser();p.add_argument("dump");p.add_argument("--workspace",default=".aeg_workspace");p.add_argument("--max-bytes",type=int,default=12000);a=p.parse_args()
    out=Path(a.workspace)/"knowledge"/"wikipedia.jsonl";out.parent.mkdir(parents=True,exist_ok=True);count=0
    with bz2.open(a.dump,"rb") as stream, out.open("w",encoding="utf-8") as dst:
        for event, elem in ET.iterparse(stream, events=("end",)):
            if elem.tag.endswith("page"):
                title=next((x.text for x in elem.iter() if x.tag.endswith("title")),"") or ""
                text=next((x.text for x in elem.iter() if x.tag.endswith("text")),"") or ""
                if PATTERNS.search(title) and len(text)>80:
                    dst.write(json.dumps({"title":title,"text":text[:a.max_bytes],"url":"https://en.wikipedia.org/wiki/"+title.replace(" ","_")},ensure_ascii=False)+"\n");count+=1
                elem.clear()
    print(f"Indexed {count} filtered articles into {out}")
if __name__=="__main__":main()
