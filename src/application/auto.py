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
    if args[5] == "single":
        compact = [m for m in (INSTRUCT_MODEL, SMALL) if m in models]
        if compact and args[3] == LARGE and any(resources().values()):
            args[3], reason = compact[0], "Resource pressure"
        observations = getattr(workspace, "model_observations", None)
        if observations and args[3] in compact:
            from .reliability import prefer_healthy
            selected, explanation = prefer_healthy(args[3], compact, observations.snapshot())
            if explanation:
                args[3], reason = selected, explanation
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


def resources():
    import psutil
    memory = psutil.virtual_memory()
    try:
        battery = psutil.sensors_battery()
    except (AttributeError, OSError, NotImplementedError):
        battery = None
    return dict(thermal=thermal_pressure(), low_ram=memory.available < 2 * 1024**3,
                low_battery=bool(battery and not battery.power_plugged and battery.percent <= 25))


def plan(question, models, economy, depth, stats):
    """Only consider installed text models. Never override a manual selection."""
    compact = [m for m in (INSTRUCT_MODEL, SMALL) if m in models]
    if compact and (economy or any(stats.values())):
        if stats.get('thermal'):
            return compact[0], 'Thermal throttling'
        return compact[0], ('Limited available memory' if stats['low_ram'] else 'Power saving')
    if depth == 'thinking' and LARGE in models:
        return LARGE, 'Detailed review'
    if re.search(r'\b(grammar|proofread|spelling|rewrite|punctuation)\b', question, re.I) and INSTRUCT_MODEL in models:
        return INSTRUCT_MODEL, 'Language editing'
    if re.search(r'\b(integrate|differentiate|calculus|theorem|matrix|recursion|compiler)\b', question, re.I) and LARGE in models:
        return LARGE, 'Advanced reasoning'
    return choose(question, 'general', models)


def thermal_pressure():
    """Use macOS throttling signals if available, without waking a shell."""
    import subprocess
    import sys
    if sys.platform != "darwin":
        return False
    try:
        report = subprocess.run(["/usr/bin/pmset", "-g", "therm"], capture_output=True,
                                text=True, timeout=.35).stdout
    except (OSError, subprocess.TimeoutExpired):
        return False
    return any(int(n) < 100 for n in re.findall(r"CPU_Speed_Limit\s*=\s*(\d+)", report))


def fastest_compact(models, samples):
    """Compare measured throughput only after three useful samples per candidate."""
    from statistics import median
    if not all(m in models and len(samples.get(m, ())) >= 3 for m in (INSTRUCT_MODEL, SMALL)):
        return None
    if median(samples[SMALL]) > 1.15 * median(samples[INSTRUCT_MODEL]):
        return SMALL
    return INSTRUCT_MODEL
