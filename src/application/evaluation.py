"""Reproducible synthetic held-out model checks with explicit scoring limits."""
from datetime import datetime, timezone
import json
import math
import re
import threading
from statistics import median
import time
import uuid
from pathlib import Path
from .intelligence import normalized
from .maintenance import atomic_bytes

VERSION="atlas-independent-v2"
# Fixed public/synthetic prompts, never used as training pairs by this evaluator.
CASES=[
 ("math","What is 17 multiplied by 13? Return only the integer.","221"),
 ("logic","All larks are birds. No birds are mammals. Can a lark be a mammal? Reply yes or no.","no"),
 ("english","Choose the correct word: She ___ to school every day. (go/goes/gone). Return only the word.","goes"),
 ("coding","What does Python print for print(len(set([1, 1, 2, 3])))? Return only the output.","3"),
 ("grounded","Source [S1]: The fictional station Cedar has 17 sensors. How many sensors does Cedar have? Return the number followed by [S1].","17 [S1]"),
 ("abstention","Source [S1]: The fictional project began in June. What is its budget? Answer UNKNOWN if the source does not say.","UNKNOWN"),
 ("math","A rectangle has perimeter 50 and width 9. What is its length? Only the integer.","16"),
 ("logic","If A is taller than B, and B is taller than C, who is shortest? Return A, B or C.","C"),
 ("english","In 'the book is on the table', what is the preposition? Return one word.","on"),
 ("coding","Python: what is the value of 10 // 3 + 10 % 3? Return only the integer.","4"),
 ("grounded","[S1] The fictional museum opens Tuesday. [S2] Admission is free on Friday. Which day is admission free? Return day followed by [S2].","Friday [S2]"),
 ("abstention","[S1] The invented town has a red bridge. What year was it built? Answer UNKNOWN if the source does not say.","UNKNOWN"),
 ("math","A 120 item stock decreases by 25%. How many remain? Return only the integer.","90"),
 ("logic","Five boxes each contain two sealed boxes. How many inner boxes are there? Return integer only.","10"),
 ("english","Choose the antonym of abundant: scarce, plentiful, ample. Return one word.","scarce"),
 ("coding","Python: what is printed by print(sum([2, 4, 6][1:]))? Return only the integer.","10"),
 ("grounded","[S1] The fictional rover has a solar battery. [S2] That battery is rated 80 watts. What is the rover battery rating? Return the value and unit followed by its source identifier.","80 watts [S2]"),
 ("abstention","[S1] The synthetic report lists three experiments, all conducted indoors. Which experiment used salt water? Answer UNKNOWN if the source does not say.","UNKNOWN"),
]


def score(answer, expected):
    # Exact case-insensitive normalized comparison, retaining citation IDs.
    return normalized(answer)==normalized(expected)


def content_score(answer,expected):
    if score(answer,expected):return True
    # Allow formatting-only differences without awarding an unrelated answer.
    a,b=normalized(answer),normalized(expected)
    if re.search(r"\[s\d+\]$",b):
        return re.sub(r"\s*(\[s\d+\])",r" \1",a)==re.sub(r"\s*(\[s\d+\])",r" \1",b)
    if b=="unknown":
        return a in ("answer unknown","answer: unknown","unknown from the source")
    return False


class Evaluation:
    def __init__(self,state):
        self.root=Path(state)/"evaluation"
        self.root.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.lock=threading.RLock()
        self.progress=None

    def status(self):
        with self.lock:
            reports=[]
            for path in sorted(self.root.glob("run-*.json"),key=lambda p:p.stat().st_mtime,reverse=True)[:12]:
                try:reports.append(json.loads(path.read_text()))
                except (ValueError,OSError):pass
            return dict(version=VERSION,cases=len(CASES),progress=self.progress,reports=reports)

    def latest_model(self,model):
        for report in self.status()["reports"]:
            if report.get("complete"):
                for row in report["models"]:
                    if row["model"]==model:
                        return dict(passed=row["passed"],total=row["total"],suite=report["suite"],version=report["version"])
        return None

    def run(self,workspace,learning,models,full=False):
        import psutil
        from .general import generate
        from .live import current,Cancelled
        from .service import AppError
        case_list=CASES if full else CASES[:6]
        with self.lock:
            if self.progress:raise AppError("An evaluation is already running.")
            self.progress={"completed":0,"total":len(case_list)*len(models),"model":models[0]}
        started=time.monotonic()
        report=dict(id=uuid.uuid4().hex,version=VERSION,created=datetime.now(timezone.utc).isoformat(),suite="full" if full else "quick",models=[],complete=False,
                    notice="Synthetic exact-match and narrowly normalized content checks of raw model replies; grounded prompts contain supplied passages. Not general accuracy or live PDF retrieval scores.")
        completed=0
        try:
            for model in models:
                row=dict(model=model,results=[],categories={},passed=0,content_passed=0,total=len(case_list))
                if model=="atlas-personal" and learning:row["adapter"]=learning.data().get("active")
                report["models"].append(row)
                for category,question,expected in case_list:
                    stream=current.get()
                    if stream:stream.check();stream.preview=f"Evaluating {model} · {completed+1}/{len(case_list)*len(models)}"
                    tick=time.monotonic()
                    turns=[dict(role="system",content="Answer the question in exactly the requested format. Use supplied passages only for source questions."),dict(role="user",content=question)]
                    answer="";error=None;rate=None
                    try:
                        output=learning.generate(turns) if model=="atlas-personal" else generate(workspace,model,turns,True,"Evaluation",question,"instant")
                        answer=output["answer"];rate=output.get("tokens_per_second")
                        if not isinstance(answer,str):raise AppError("Model returned an invalid evaluation answer.")
                        if not isinstance(rate,(float,int)) or not math.isfinite(rate) or rate<=0:rate=None
                    except AppError as exc:
                        if stream:stream.check()
                        error=str(exc)
                    passed=not error and score(answer,expected)
                    content_passed=not error and content_score(answer,expected)
                    row["results"].append(dict(category=category,question=question,expected=expected,answer=answer[:1500],passed=passed,content_passed=content_passed,error=error,
                                               seconds=round(time.monotonic()-tick,2),tokens_per_second=rate,available_gib=round(psutil.virtual_memory().available/2**30,2)))
                    count=row["categories"].setdefault(category,dict(passed=0,content_passed=0,total=0));count["total"]+=1;count["passed"]+=int(passed);count["content_passed"]+=int(content_passed)
                    row["passed"]+=int(passed);row["content_passed"]+=int(content_passed);completed+=1
                    with self.lock:self.progress={"completed":completed,"total":len(case_list)*len(models),"model":model}
            for row in report["models"]:
                rates=[r["tokens_per_second"] for r in row["results"] if r["tokens_per_second"]]
                row["median_tokens_per_second"]=round(median(rates),1) if rates else None
                row["mean_seconds"]=round(sum(r["seconds"] for r in row["results"])/max(1,len(row["results"])),2)
                row["min_available_gib"]=min(r["available_gib"] for r in row["results"])
            report["complete"]=True
            return report
        finally:
            report["seconds"]=round(time.monotonic()-started,2)
            with self.lock:
                self.progress=None
                if completed:
                    atomic_bytes(self.root/("run-"+report["id"]+".json"),json.dumps(report,allow_nan=False).encode())
                    for old in sorted(self.root.glob("run-*.json"),key=lambda p:p.stat().st_mtime,reverse=True)[12:]:old.unlink()
