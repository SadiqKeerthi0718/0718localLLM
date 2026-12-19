"""Conversational Ollama requests with bounded, user-visible session history."""
from functools import lru_cache
import json
import re
import urllib.request
from .service import AppError, ROOT


@lru_cache(maxsize=1)
def lexicon():
    path = ROOT / ".aeg_workspace/lexicon/cmudict/data/cmudict.dict"
    words = {}
    if path.exists():
        for line in path.read_text().splitlines():
            word, _, phones = line.partition(" #")[0].partition(" ")
            words.setdefault(word.split("(")[0], []).append(phones)
    return words


def messages(question, history):
    if not isinstance(history, list) or len(history) > 6:
        raise ValueError("Invalid conversation history.")
    previous = []
    for pair in history:
        if not isinstance(pair, list) or len(pair) != 2 or not all(isinstance(v, str) and v.strip() for v in pair):
            raise ValueError("Invalid conversation turn.")
        previous.extend([dict(role="user", content=pair[0]), dict(role="assistant", content=pair[1])])
    if sum(len(m["content"]) for m in previous) > 5000:
        raise ValueError("Conversation history is too long.")
    system = ("You are AEG-RAG, a local English conversational assistant. Answer the latest request directly "
              "and concisely. Use recent context for follow-ups. Follow requested length and format. "
              "Avoid unrelated advice or recaps. Ask one short clarification if meaning is unclear. "
              "Explain unfamiliar words in context. Admit uncertainty. You have no PDF, web or tool access. "
              "For coding replies, use separate Markdown fences with language labels for code, bash for terminal commands "
            "without prompt symbols, and output for expected results. Never imply execution. "
            "For pronunciation give stressed syllables and IPA, distinguishing meanings or accents when needed.")
    if re.search(r"pronounc|pronunci|how .*say|sounds? like|\bipa\b", question, re.I):
        words = lexicon()
        hits = {w: words[w] for w in re.findall("[a-z'-]+", question.lower()) if w in words}
        system += " American English CMU pronunciation hints in ARPAbet for input words: " + str(list(hits.items())[-10:])
    return [dict(role="system", content=system), *previous, dict(role="user", content=question)]


def chat(workspace, question, model, turns):
    if model not in workspace.health()["models"]:
        raise AppError("Refresh and select an installed chat model.")
    body = dict(model=model, messages=turns, stream=False, options=dict(temperature=.2, num_ctx=8192, num_predict=2048))
    if model.startswith("qwen3") and "instruct" not in model:
        body["think"] = model == "qwen3:4b"
    request = urllib.request.Request(workspace.base_url + "/api/chat", json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            result = json.load(response)
        answer = result["message"]["content"].strip()
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise AppError("Local chat failed. Check Ollama or try another installed model.") from exc
    from src.generation.generator import _strip_inline_think_markup
    answer, _, unclosed = _strip_inline_think_markup(answer, False)
    if unclosed or not answer:
        raise AppError("The model returned no answer. Try the Instruct model.")
    return dict(answer=answer, task_type="general", model_name=model, is_truncated=result.get("done_reason") == "length")
