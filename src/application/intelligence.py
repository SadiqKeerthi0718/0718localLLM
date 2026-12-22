"""Bounded adaptive reasoning policy and independent-answer comparison."""
import re
import unicodedata

COMPLEX = re.compile(r"\b(prove|derive|debug|implement|compare|evaluate|analy[sz]e|verify|calculate|design|tradeoffs?|why|multi.step|algorithm|equation|reasoning|contradiction|explain how)\b", re.I)
AMBIGUOUS = re.compile(r"^(?:please\s+)?(?:fix it|solve (?:it|this)|explain (?:it|this)|do (?:it|this)|help me|what about it)[?.!]*$", re.I)


def effort(question, history, constrained=False):
    if AMBIGUOUS.fullmatch(question.strip()) and not history:
        return "clarify", "The request lacks a subject or earlier context."
    if len(question) > 320 or len(COMPLEX.findall(question)) >= 2 or re.search(r"\b(prove|derive|debug|verify|compare|algorithm)\b",question,re.I):
        return ("review", "Complex request; compact review under resource pressure") if constrained else ("consensus", "Complex request; independent answer comparison")
    if COMPLEX.search(question) or len(question)>120:
        return "review", "Question benefits from a bounded second pass"
    return "direct", "Short, straightforward request"


def normalized(text):
    return re.sub(r"\s+"," ",unicodedata.normalize("NFKC",text).casefold()).strip(" .!?\n")


def compare_answers(first, second):
    return "exact agreement" if normalized(first)==normalized(second) else "different answers — factual agreement not established"
