"""Bounded local workflows: route, run a specialist, and report checks."""
import ast
import re

from .service import AppError
from .live import current

ROLES = {
    "math": "Mathematics Agent",
    "coding": "Coding Agent",
    "document": "Document Analysis Agent",
    "research": "Research Agent",
    "planning": "Planning Agent",
    "verification": "Verification Agent",
}

GUIDANCE = {
    "math": "Solve the current problem using explicit equations and concise, checkable intermediate steps. State assumptions and check the result. Do not claim symbolic execution without a tool result.",
    "coding": "Produce a practical solution with separate code and test or usage examples. Check edge cases and distinguish expected output from execution.",
    "research": "Use supplied local information only. Identify what is known, uncertain and what would need outside research. Give a useful research plan with questions and evidence needed. Never fabricate sources.",
    "planning": "Break the current goal into ordered actionable steps with dependencies, constraints and completion criteria. Ask for essential missing details.",
    "verification": "Check the current claim or proposed answer against the supplied information. Identify contradictions, assumptions and uncertainty with checkable reasons.",
}


def validate(role, ids):
    if not isinstance(role, str) or role not in {"auto", *ROLES}:
        raise ValueError("Select an available ATLAS agent.")
    if not isinstance(ids, list) or len(ids) > 20 or not all(
        isinstance(doc, str) and re.fullmatch("[a-f0-9]{64}", doc) for doc in ids
    ):
        raise ValueError("Select valid indexed documents.")
    return list(dict.fromkeys(ids))


def choose_role(question, role, ids):
    if role != "auto":
        return role
    from .symbolic import requested
    if requested(question) or re.search(r"\b(solve|equation|math|derivative|integral|calculate|probability|theorem)\b", question, re.I):
        return "math"
    if ids and re.search(r"\b(pdf|document|source|paper|chapter|evidence|summari[sz]e|according)\b", question, re.I):
        return "document"
    if re.search(r"\b(code|program|python|javascript|debug|algorithm|function|sql|test suite)\b", question, re.I):
        return "coding"
    if re.search(r"\b(verify|fact.check|validate|contradiction|check this)\b", question, re.I):
        return "verification"
    if re.search(r"\b(research|investigate|find sources|literature)\b", question, re.I):
        return "research"
    return "planning"


def run(workspace, question, model, turns, role, ids, economy=False, bank="", context=None):
    from . import auto, general, symbolic
    from .assistant_tools import add_context, direct_answer, semantic_notes
    from .reliability import assessment

    role = choose_role(question, role, ids)
    trace = [dict(agent="Coordinator", status="completed", detail=f"Selected {ROLES[role]}")]
    stream = current.get()

    def progress(message):
        if stream:
            stream.check()
            stream.preview = message

    progress(ROLES[role] + " is preparing the response…")
    direct = direct_answer(question) if role == "math" else None
    math_request = symbolic.requested(question) if role == "math" else None
    if direct or math_request:
        result = direct or symbolic.answer(math_request)
        trace.append(dict(agent=ROLES[role], status="completed",
                          detail="Local arithmetic" if direct else "Restricted symbolic calculation"))
        trace.append(dict(agent="Verification Agent", status="completed" if not result.get("reliability", {}).get("flags") else "needs attention",
                          detail="Local engine result and applicable symbolic checks"))
    elif role == "document" or (role == "research" and ids):
        if not ids:
            result = dict(answer="Select one or more indexed PDFs for this document task.", model_name="ATLAS Agents", task_type="general")
            trace.append(dict(agent=ROLES[role], status="needs input", detail="No PDFs selected"))
        else:
            selected = model
            if model == "atlas-auto":
                models = workspace.health()["models"]
                selected = auto.plan(question, models, economy, "thinking", auto.resources())[0]
            progress("Retrieving PDF evidence and checking claims…")
            result = workspace.ask(question, ids, True, selected, "adaptive", task="qa")
            trace.append(dict(agent=ROLES[role], status="completed", detail="Grounded answer from selected PDFs"))
            trace.append(dict(agent="Verification Agent", status="completed" if result.get("verification") and not result.get("verification_error") else "unavailable",
                              detail="Claim and citation checks; inspect the underlying evidence"))
    else:
        if bank:
            turn_context = dict(context or {})
            turn_context["memory"] = semantic_notes(workspace, question, bank, turn_context.get("memory", ""))
            turns = add_context(turns, turn_context)
        guided = [dict(role="system", content=turns[0]["content"] + "\nSpecialist task: " + GUIDANCE[role]), *turns[1:]]
        result = general.chat(workspace, question, model, guided, economy, depth="thinking")
        trace.append(dict(agent=ROLES[role], status="completed", detail="Local specialist response"))
        check = result.get("reliability", {})
        trace.append(dict(agent="Verification Agent", status="completed" if check.get("review") == "completed" else "unavailable",
                          detail="Advisory review using " + (check.get("reviewer") or "available model")))
        if role == "coding":
            snippets = re.findall(r"```python\s*\n(.*?)```", result["answer"], re.S | re.I)
            flags = []
            for snippet in snippets:
                try:
                    ast.parse(snippet)
                except SyntaxError as exc:
                    flags.append("Python syntax check: " + (exc.msg or "invalid syntax"))
            if snippets:
                trace.append(dict(agent="Coding Agent", status="needs attention" if flags else "completed",
                                  detail="Python syntax only; code was not executed"))
            if flags:
                check = dict(check or assessment(result), status="needs_attention",
                             flags=[*check.get("flags", []), *flags])
                result["reliability"] = check
    if stream:
        stream.check()
    result["agent_workflow"] = dict(role=role, steps=trace)
    return result
