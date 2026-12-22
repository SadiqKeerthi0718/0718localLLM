"""Deterministic checks; absence of flags is not proof of factual correctness."""
from datetime import date
from decimal import Decimal, InvalidOperation
import re

CITATION = re.compile(r"\[([SW]\d+)\]")
NUMBER = re.compile(r"(?<![\w])[-+]?\d+(?:\.\d+)?%?(?![\w])")
EQUATION = re.compile(r"(?<![\w.])(-?\d+(?:\.\d+)?)\s*([+\-*/×÷])\s*(-?\d+(?:\.\d+)?)\s*=\s*(-?\d+(?:\.\d+)?)(?![\w]|\.\d)")
DATE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")


def audit(result):
    text = result.get("answer") or ""
    if not isinstance(text,str):
        return {"status":"unchecked","checks":[]}
    sources = {str(s.get("source_id",s.get("id"))):s.get("text",s.get("excerpt","")) for s in
               [*(result.get("evidence") or []),*(result.get("web_sources") or [])] if isinstance(s,dict)}
    checks=[]
    for match in EQUATION.finditer(text[:24000]):
        a,op,b,c=match.groups()
        try:
            a,b,c=map(Decimal,(a,b,c))
            actual={"+":lambda:a+b,"-":lambda:a-b,"*":lambda:a*b,"×":lambda:a*b,"/":lambda:a/b,"÷":lambda:a/b}[op]()
            if abs(actual-c)>max(Decimal("0.000001"),abs(actual)*Decimal("0.000001")):
                checks.append({"type":"arithmetic","status":"flagged","detail":"Equation does not balance: "+match.group()})
            else:checks.append({"type":"arithmetic","status":"matched","detail":match.group()})
        except (ArithmeticError,InvalidOperation):
            checks.append({"type":"arithmetic","status":"flagged","detail":"Undefined arithmetic: "+match.group()})
    for item in set(DATE.findall(text[:24000])):
        try:date.fromisoformat(item)
        except ValueError:checks.append({"type":"date","status":"flagged","detail":"Invalid calendar date: "+item})
    if sources:
        # Check explicit evidence numbers and references, leaving semantic entailment to claim verification.
        for sentence in re.split(r"(?<=[.!?])\s+|\n+",text[:24000]):
            ids=CITATION.findall(sentence)
            if not ids:continue
            unknown=[i for i in ids if i not in sources]
            if unknown:
                checks.append({"type":"citation","status":"flagged","detail":"Unknown evidence reference: "+", ".join(sorted(set(unknown)))})
                continue
            numbers=set(NUMBER.findall(CITATION.sub("",sentence)))
            evidence_numbers=set(NUMBER.findall(" ".join(str(sources[i]) for i in ids)))
            missing=numbers-evidence_numbers
            if missing:
                checks.append({"type":"numeric evidence","status":"flagged","detail":"Numbers not reproduced verbatim in cited excerpts: "+", ".join(sorted(missing))+"; check calculation or units."})
    checks=checks[:24]
    verdicts=(result.get("verification") or {}).get("verdict_counts",{})
    status="needs_attention" if any(c["status"]=="flagged" for c in checks) else "checks_only" if checks or verdicts else "unchecked"
    return dict(status=status,checks=checks,claim_verdicts=verdicts,basis="Arithmetic, date and citation surface checks; semantic claim verdicts are separate. No calibrated factual probability.")
