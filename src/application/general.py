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
              "and concisely. Use recent context for follow-ups. Earlier requests are complete unless the latest request explicitly continues them. Follow the latest requested length and format. "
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
    from .reliability import assessment, prefer_healthy, response_flags
    observations = getattr(workspace, "model_observations", None)
    stats = resources()
    automatic = model == "atlas-auto"
    adaptive = depth == "adaptive"
    reasoning = None
    if adaptive:
        from .intelligence import effort
        chosen, explanation = effort(question, turns[1:-1], economy or any(stats.values()))
        if chosen=="consensus" and not automatic:
            chosen,explanation="review","Manual model selected; bounded same-model review"
        reasoning = dict(effort=chosen, reason=explanation, consensus="not requested")
        if chosen == "clarify":
            return dict(answer="Could you share what you want me to explain, solve or fix?", task_type="general", model_name="ATLAS", reasoning=reasoning)
        depth = "instant" if chosen=="direct" else "thinking"
        if chosen != "direct":
            turns = [dict(role="system",content=turns[0]["content"]+"\nBreak the request into concise, checkable steps. State assumptions and verify the final result where possible."),*turns[1:]]
    reason = None
    if automatic:
        model, reason = plan(question, models, economy, depth, stats)
        if reason == "Quick conversation":
            faster = fastest_compact(models, getattr(workspace, "chat_rates", {}))
            if faster:
                model, reason = faster, "Measured 4B speed"
            elif hasattr(workspace, "loaded_models"):
                warm = {m["name"] for m in workspace.loaded_models()}
                resident = next((m for m in (model, INSTRUCT_MODEL, SMALL) if m in (INSTRUCT_MODEL, SMALL) and m in warm and m in models), None)
                if resident and resident != model:
                    model, reason = resident, "Warm compact model"
    if model not in models:
        raise AppError("Refresh and select an installed chat model.")
    conserve = economy or any(stats.values())
    compact = [name for name in (INSTRUCT_MODEL, SMALL) if name in models]
    if automatic and observations and model in compact:
        selected, explanation = prefer_healthy(model, compact, observations.snapshot())
        if explanation:
            model, reason = selected, explanation

    def check_repetition(reply):
        # The same short answer can be legitimate. Treat repetition as an advisory
        # indicator only, and do not flag explicit repetition or the same question.
        if re.search(r"\b(repeat|again|same answer|say that)\b", question, re.I):
            return reply
        answer = reply.get("answer", "").strip().casefold()
        for i in range(1, len(turns) - 1):
            if (turns[i]["role"] == "assistant" and turns[i-1]["role"] == "user"
                    and turns[i]["content"].strip().casefold() == answer
                    and turns[i-1]["content"].strip().casefold() != question.strip().casefold()):
                return dict(reply, context_warning="Matches an earlier response verbatim; check relevance")
        return reply

    def attempt(candidate, messages, explanation):
        try:
            reply = check_repetition(generate(workspace, candidate, messages, conserve, explanation, question, depth))
        except AppError:
            if current.get():
                current.get().check()
            if observations:
                observations.record(candidate, False)
            raise
        if observations:
            observations.record(candidate, not response_flags(reply), reply.get("tokens_per_second"))
        return reply

    alternatives = [name for name in compact + ([] if conserve else [LARGE])
                    if name in models and name != model]
    candidates = [model, *alternatives] if automatic else [model]
    attempted = []
    for candidate in candidates:
        attempted.append(candidate)
        try:
            response = attempt(candidate, turns, reason)
            model = candidate
            break
        except AppError:
            if candidate == candidates[-1]:
                raise
            reason = f"Fallback after {candidate} failed"
    from .fact_checks import audit
    initial_flags = response_flags(response)
    arithmetic_flags = audit(response)["status"] == "needs_attention"
    review_status, reviewer = None, None
    if adaptive and reasoning["effort"]=="consensus" and automatic and not conserve:
        from .intelligence import compare_answers
        alternate = next((m for m in (INSTRUCT_MODEL,SMALL,LARGE) if m in models and m!=model),None)
        if not alternate:
            reasoning["consensus"]="No different installed model available"
        if alternate:
            try:
                independently=attempt(alternate,turns,"Independent reasoning")
                reasoning["consensus"]=compare_answers(response["answer"],independently["answer"])
                reasoning["comparison_model"]=alternate
                reasoning["alternative_answer"]=independently["answer"][:6000]
                if reasoning["consensus"]=="exact agreement" and not arithmetic_flags:
                    review_status,reviewer="completed",alternate
                else:
                    # Preserve both responses; a later review cannot prove which is correct.
                    initial_flags.append("Independent model returned a different answer")
            except AppError:
                if current.get():current.get().check()
                reasoning["consensus"]="independent response unavailable"
    if (depth == "thinking" or initial_flags or arithmetic_flags) and review_status!="completed":
        review = [*turns, dict(role="assistant", content=response["answer"]),
                  dict(role="user", content="Review the draft for the latest request, quoted here: "
                       + json.dumps(question, ensure_ascii=False)
                       + "\nEarlier user requests are historical context only. Check that the draft actually answers "
                       "this quoted request. Correct arithmetic, contradictions, unsupported claims, incomplete code "
                       "and irrelevant detail. Distinguish uncertainty from facts. Return only the complete answer to "
                       "the quoted request, in its requested format." )]
        try:
            if sum(len(t["content"].encode()) for t in review) > 14000:
                review_status = "context_limit"
                response["review"] = "Review skipped · context limit"
            else:
                reviewer = model
                if automatic and not conserve:
                    reviewer = next((m for m in [LARGE, INSTRUCT_MODEL, SMALL]
                                     if m != model and m in models), model)
                revised = attempt(reviewer, review, reason)
                if response_flags(revised):
                    raise AppError("Incomplete review")
                response = dict(revised, review="Second pass · " + ("independent model" if reviewer != model else "same model"))
                review_status = "completed"
        except AppError:
            if current.get():
                current.get().check()
            review_status = "unavailable"
            response["review"] = "Review unavailable · showing draft"
    response["reliability"] = assessment(response, review_status, reviewer)
    if reasoning:
        if hasattr(workspace,"evaluation"):
            measured=workspace.evaluation.latest_model(response.get("model_name",model))
            if measured:reasoning["benchmark"]=measured
        response["reasoning"]=reasoning
        if reasoning["consensus"].startswith("different"):
            response["reliability"]["status"]="needs_attention"
            response["reliability"]["flags"].append("Independent model answers differ; inspect the comparison.")
    response["model_attempts"] = attempted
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
        body["think"] = depth == "thinking" and not economy
    request = urllib.request.Request(workspace.base_url + "/api/chat", json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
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
    if result.get("done") is False:
        raise AppError("Local chat failed. The model did not finish.")
    elapsed = result.get("eval_duration") or 0
    speed = round(result.get("eval_count", 0) * 1e9 / elapsed, 1) if elapsed else None
    if speed and result.get("eval_count", 0) >= 24 and depth == "instant" and hasattr(workspace, "chat_rates"):
        workspace.chat_rates[model] = (workspace.chat_rates.get(model, []) + [speed])[-12:]
    return dict(answer=answer, task_type="general", model_name=model, auto_reason=reason,
                tokens_per_second=speed, context_window=window, prompt_tokens=result.get("prompt_eval_count"),
                load_seconds=round((result.get("load_duration") or 0)/1e9, 2),
                prefill_seconds=round((result.get("prompt_eval_duration") or 0)/1e9, 2),
                is_truncated=result.get("done_reason") == "length")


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
