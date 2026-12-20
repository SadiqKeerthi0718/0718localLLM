"""English Wiktionary lookup from the local Kaikki index."""
import json
from functools import lru_cache
import re
import sqlite3
from .service import ROOT

INDEX = ROOT / ".aeg_workspace/english.sqlite3"


def normalize(text):
    return " ".join(text.replace("’", "'").casefold().split())


def requested_term(question):
    text = " ".join(question.replace("’", "'").split()).rstrip("?.! ")
    text = re.sub(r"^(?:(?:can|could|would) you |please |tell me )+", "", text, flags=re.I)
    for pattern in (
        r"(?:(?:what are|give me) )?(?:synonyms? (?:for|of)|words? similar to) (.+)",
        r"(?:define|look up|/dict|(?:what(?: is|'s) )?(?:the )?(?:meaning|definition) of)[: ]+(.+)",
        r"what (?:does|do) (.+?) mean(?: in english)?",
        r"(.+?) (?:meaning|definition)(?: in english)?",
    ):
        match = re.fullmatch(pattern, text, re.I)
        if match:
            term = re.sub(r"^the (?:word|phrase|idiom|expression) ", "", match[1], flags=re.I)
            term = re.sub(r" in english$", "", term, flags=re.I)
            if normalize(term) in {"you", "this", "it", "that", "they"} and text.lower().startswith("what "):
                return None
            if re.match(r"(?:an? |the )?(?:function|class|method|variable) ", term, re.I):
                return None
            return term.strip(" \"'“”‘’")
    return None


@lru_cache(maxsize=128)
def _rows(path, version, term):
    """Cache immutable entries until a replacement index is installed."""
    from contextlib import closing
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        return db.execute("SELECT word,pos,data FROM entries WHERE key=? ORDER BY word=? DESC, rowid",
                          (normalize(term), term)).fetchall()


def lookup(term, extra=None, *, sentence=""):
    from urllib.parse import quote
    from .service import AppError

    if not INDEX.is_file():
        raise AppError("The English dictionary is unavailable. Build the local index first.")
    try:
        rows = _rows(INDEX, INDEX.stat().st_mtime_ns, term)
    except (OSError, sqlite3.Error) as exc:
        raise AppError("Cannot read the English dictionary. Rebuild the local index.") from exc
    if not rows:
        return None
    groups = {}
    pronunciations = []
    for word, pos, data in rows:
        ipa, senses = json.loads(data)
        pronunciations.extend(ipa)
        for gloss, example, tags in senses:
            labels = [t for t in tags if t in ("idiomatic", "slang", "informal", "archaic", "obsolete", "rare", "vulgar")]
            label = "(" + ", ".join(labels) + ") " if labels else ""
            groups.setdefault((word, pos), {}).setdefault(label + gloss, example)
    # Show different parts of speech before additional meanings of the same kind.
    choices = []
    for key, senses in groups.items():
        for i, (gloss, example) in enumerate(senses.items()):
            choices.append((i, key, gloss, example))
    if sentence:
        ignored = set(normalize(term).split()) | {"what", "does", "mean", "this", "that", "with", "from",
                                                 "sentence", "into", "here", "when", "were", "there", "they"}
        clues = set(re.findall(r"[a-z]{4,}", normalize(sentence))) - ignored

        def relevance(item):
            words = set(re.findall(r"[a-z]{4,}", normalize(item[2] + " " + item[3])))
            return -len(words & clues), item[0]

        choices.sort(key=relevance)
    else:
        choices.sort(key=lambda item: item[0])
    header = rows[0][0] + "  " + " · ".join(list(dict.fromkeys(pronunciations))[:3])
    lines = [header.strip()]
    names = {"adj": "adjective", "adv": "adverb", "prep": "preposition", "name": "proper noun",
             "conj": "conjunction", "intj": "interjection", "pron": "pronoun"}
    for i, (_, (word, pos), gloss, example) in enumerate(choices, 1):
        tag = names.get(pos, pos)
        if word != rows[0][0]:
            tag = word + ", " + tag
        if i > 6 and extra is None:
            break
        destination = lines if i <= 6 else extra
        destination.append(f"{i}. {tag} — {gloss}" + (f"\n   Example — {example}" if example else ""))
    url = "https://en.wiktionary.org/wiki/" + quote(rows[0][0].replace(" ", "_"), safe="") + "#English"
    lines.append("Wiktionary contributors via Kaikki · CC BY-SA 4.0\n" + url)
    return "\n\n".join(lines)


def result(term):
    extra = []
    answer = lookup(term, extra)
    if not answer:
        answer = f'No exact English entry for “{term}”. Try the base form, check the spelling or share a sentence in General chat.'
        choices = suggestions(term)
        if choices:
            answer += "\n\nDid you mean " + ", ".join(choices) + "?"
    return dict(answer=answer, related=related(term), extra_senses=extra, task_type="general", model_name="English dictionary", is_truncated=False)


def context_term(question):
    match = re.search(r"\bwhat (?:does|do) (.+?) mean (?:in|here|when|if|for|on|by)\b", normalize(question))
    if match and not re.search(r" mean in english[?!. ]*$", normalize(question)):
        return match[1].strip(" \"'“”‘’")
    return None


def related(term):
    from contextlib import closing
    path = ROOT / ".aeg_workspace/wordnet.sqlite3"
    if not path.is_file():
        return []
    key = normalize(term)
    groups = []
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)) as db:
        for pos, words in db.execute("SELECT pos,words FROM terms WHERE key=?", (key,)):
            others = [w for w in words.split(", ") if normalize(w) != key]
            if others:
                groups.append(pos + " — " + ", ".join(others[:7]))
    return list(dict.fromkeys(groups))[:5]


def suggestions(term):
    from contextlib import closing
    from rapidfuzz import process
    from rapidfuzz.distance import DamerauLevenshtein
    key = normalize(term)
    if not 3 <= len(key) <= 55:
        return []
    candidates = {}
    for path in (ROOT / ".aeg_workspace/wordnet.sqlite3", INDEX):
        if not path.is_file():
            continue
        with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as db:
            if path == INDEX:
                rows = db.execute("SELECT DISTINCT key FROM entries WHERE key >= ? AND key < ? LIMIT 18000",
                                  (key[:2],key[:2]+chr(0x10ffff)))
            else:
                rows = db.execute("SELECT DISTINCT key FROM terms WHERE length(key) BETWEEN ? AND ?",(len(key)-2,len(key)+2))
            for word, in rows:
                candidates[word] = None
    return [w for w, _, _ in process.extract(key,list(candidates),scorer=DamerauLevenshtein.distance,
                                             score_cutoff=1 if len(key)<6 else 2,limit=5)]
