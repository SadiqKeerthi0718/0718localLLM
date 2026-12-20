"""Local routing policy. Never change an explicitly selected model."""
import re

from .service import AppError, INSTRUCT_MODEL

SMALL = "qwen3:4b"
LARGE = "qwen3:8b"


def choose(question, task, models):
    if not models:
        raise AppError("Ollama is unavailable. Start it and refresh ATLAS.")
    complex_task = task in {"code", "edit", "compare", "exam"} or len(question) > 650 or re.search(
        r"\b(debug|implement|optimi[sz]e|algorithm|python|javascript|sql|code|programming|prove|derive|"
        r"compare|trade-?offs?|refactor|architecture|step by step|complexity)\b", question, re.I)
    if complex_task:
        order, reason = [LARGE, INSTRUCT_MODEL, SMALL], "Complex reasoning or code"
    elif task != "general" or re.search(r"\b(reason through|logic puzzle|solve|calculate|equation)\b", question, re.I):
        order, reason = [SMALL, INSTRUCT_MODEL, LARGE], "Study or reasoning"
    else:
        order, reason = [INSTRUCT_MODEL, SMALL, LARGE], "Quick conversation"
    if order[0] == LARGE and INSTRUCT_MODEL in models:
        import psutil
        if psutil.virtual_memory().available < 2 * 1024 ** 3:
            return INSTRUCT_MODEL, "Limited available memory"
    selected = next((name for name in order if name in models), models[0])
    return selected, reason if selected == order[0] else reason + " · installed fallback"


def routed_task(workspace, *args):
    args = list(args)
    models = workspace.health()["models"]
    args[3], reason = choose(args[0], args[7], models)
    if args[5] != "single" and args[7] not in {"code", "edit"}:
        args[6] = args[6] or (LARGE if LARGE in models else models[-1])
        args[3] = next((m for m in [INSTRUCT_MODEL, SMALL, *models] if m in models and m != args[6]), args[3])
        reason = "Document workflow"
    result = workspace.perform_task(*args)
    if result.get("model_routing", {}).get("policy") == "manual":
        result["model_routing"] = dict(selected_model=args[3], reason=reason, policy="atlas-auto")
    return dict(result, auto_reason=reason)


def preload(workspace, model):
    """Ask Ollama to load the selected model without a user prompt."""
    import json
    import urllib.request

    models = workspace.health()["models"]
    if model == "atlas-auto":
        model = choose("", "general", models)[0]
    if model not in models:
        raise AppError("Refresh the list of installed models.")
    data = json.dumps(dict(model=model, stream=False, keep_alive="5m", options={"num_ctx": 4096})).encode()
    req = urllib.request.Request(workspace.base_url + "/api/generate", data, {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as response:
            if not json.load(response).get("done"):
                raise AppError("Model loading did not finish.")
    except (OSError, ValueError) as exc:
        raise AppError("Could not preload the selected model.") from exc
    return {"model": model}
