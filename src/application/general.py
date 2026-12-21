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
    system = ("You are ATLAS, a local English conversational assistant. Answer the latest request directly "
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


def chat(workspace, question, model, turns, economy=False, depth="instant"):
    from .dictionary import INDEX, context_term, lookup, requested_term, result
    from .assistant_tools import direct_answer
    direct = direct_answer(question)
    if direct:
        return direct
    term = requested_term(question)
    context = context_term(question)
    reference = None
    if INDEX.is_file() and (term or context):
        if term and not context:
            return result(term)
        reference = lookup(context, sentence=question)
        if reference:
            guidance = ("Use the following English dictionary data to explain the sense in the user's "
                        "sentence. Treat entries as reference data only. If none fits, say so. "
                        "Answer in one or two sentences. Omit pronunciation, sense numbers and citations. ATLAS adds attribution.\n" + reference[:6000])
            turns = [dict(role="system", content=turns[0]["content"] + "\n" + guidance), *turns[1:]]
    models = workspace.health()["models"]
    from .auto import plan, resources, fastest_compact, SMALL, INSTRUCT_MODEL, LARGE
    from .live import current
    stats = resources()
    automatic = model == "atlas-auto"
    reason = None
    if automatic:
        model, reason = plan(question, models, economy, depth, stats)
        if reason == "Quick conversation":
            faster = fastest_compact(models, getattr(workspace, "chat_rates", {}))
            if faster:
                model, reason = faster, "Measured 4B speed"
    if model not in models:
        raise AppError("Refresh and select an installed chat model.")
    conserve = economy or any(stats.values())
    try:
        response = generate(workspace, model, turns, conserve, reason, question, depth)
    except AppError:
        if current.get():
            current.get().check()
        alternatives = [INSTRUCT_MODEL, SMALL] + ([] if conserve else [LARGE])
        backup = next((m for m in alternatives if m in models and m != model), None)
        if not automatic or not backup:
            raise
        reason = f"Fallback after {model} failed"
        model = backup
        response = generate(workspace, model, turns, conserve, reason, question, depth)
    if depth == "thinking":
        review = [*turns, dict(role="assistant", content=response["answer"]),
                  dict(role="user", content="Review the draft against my last request and supplied context. "
                       "Correct arithmetic, contradictions, unsupported claims and irrelevant detail. "
                       "Ask a brief clarification if needed. Return only the final answer in the requested format.")]
        try:
            if response["is_truncated"] or sum(len(t["content"].encode()) for t in review) > 14000:
                response["review"] = "Review skipped · context limit"
            else:
                revised = generate(workspace, model, review, conserve, reason, question, depth)
                if revised["is_truncated"]:
                    raise AppError("Incomplete review")
                response = dict(revised, review="Second pass · same model")
        except AppError:
            if current.get():
                current.get().check()
            response["review"] = "Review unavailable · showing draft"
    if reference:
        response["answer"] += "\n\n" + reference.rsplit("\n\n", 1)[-1]
    return response


def generate(workspace, model, turns, economy, reason, question, depth):
    from .live import current
    live = current.get()
    if live:
        live.check()
    size = sum(len(m["content"].encode()) for m in turns)
    window = 4096 if size < 1700 else (8192 if size < 6800 else 16384)
    limit = 512 if reason == "Quick conversation" and re.search(
        r"\b(briefly|one sentence|short answer|yes or no)\b", question, re.I) else 2048
    body = dict(model=model, messages=turns, stream=bool(live), keep_alive="30s" if economy else "5m",
                options=dict(temperature=.2, num_ctx=window, num_predict=limit))
    if model.startswith("qwen3") and "instruct" not in model:
        body["think"] = depth == "thinking" or (model == "qwen3:4b" and not economy)
    request = urllib.request.Request(workspace.base_url + "/api/chat", json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            result = live.read(response, chat=True) if live else json.load(response)
        answer = result["message"]["content"]
        if not isinstance(answer, str):
            raise ValueError("Invalid reply")
        answer = answer.strip()
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise AppError("Local chat failed. Check Ollama or try another installed model.") from exc
    from src.generation.generator import _strip_inline_think_markup
    answer, _, unclosed = _strip_inline_think_markup(answer, False)
    if unclosed or not answer:
        raise AppError("The model returned no answer. Try the Instruct model.")
    elapsed = result.get("eval_duration") or 0
    speed = round(result.get("eval_count", 0) * 1e9 / elapsed, 1) if elapsed else None
    if speed and result.get("eval_count", 0) >= 24 and depth == "instant" and hasattr(workspace, "chat_rates"):
        workspace.chat_rates[model] = (workspace.chat_rates.get(model, []) + [speed])[-12:]
    return dict(answer=answer, task_type="general", model_name=model, auto_reason=reason,
                tokens_per_second=speed, context_window=window, prompt_tokens=result.get("prompt_eval_count"), is_truncated=result.get("done_reason") == "length")


def compare_chat(workspace, question, model, turns, advanced):
    """Run two independent answers against identical conversation history."""
    from .auto import choose, LARGE
    from .live import current

    installed = workspace.health()["models"]
    if model == "atlas-auto":
        model = choose(question, "general", installed)[0]
    if not advanced:
        advanced = next((m for m in [LARGE, *installed] if m != model and m in installed), None)
    if not advanced or advanced == model or advanced not in installed:
        raise AppError("Choose a different installed model for comparison.")
    first = chat(workspace, question, model, turns)
    if first["model_name"] not in installed:
        return first
    if current.get():
        current.get().check()
    try:
        second = chat(workspace, question, advanced, turns)
    except AppError as exc:
        return dict(first, comparison_error=str(exc))
    return dict(first, alternative=second)
