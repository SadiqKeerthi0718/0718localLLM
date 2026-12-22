"""Bounded, content-free model observations and local response checks."""
from collections import defaultdict, deque
from statistics import median
import math
import re
import threading


class ModelObservations:
    def __init__(self):
        self.lock = threading.Lock()
        self.attempts = defaultdict(lambda: deque(maxlen=40))
        self.votes = {}

    def record(self, model, ok, speed=None):
        with self.lock:
            self.attempts[model].append((bool(ok), speed if isinstance(speed, (int, float))
                                         and math.isfinite(speed) and speed > 0 else None))

    def feedback(self, key, model, vote):
        if not isinstance(key, str) or not re.fullmatch(r"[a-f0-9]{32}", key):
            raise ValueError("Invalid reply ID.")
        if not isinstance(model, str) or not model or len(model) > 200 or type(vote) is not int or vote not in (-1, 0, 1):
            raise ValueError("Invalid model feedback.")
        with self.lock:
            self.votes.pop(key, None)
            if vote:
                self.votes[key] = (model, vote)
            while len(self.votes) > 500:
                self.votes.pop(next(iter(self.votes)))

    def snapshot(self):
        with self.lock:
            models = set(self.attempts) | {model for model, _ in self.votes.values()}
            result = {}
            for model in sorted(models):
                attempts = self.attempts.get(model, ())
                votes = [vote for name, vote in self.votes.values() if name == model]
                speeds = [speed for ok, speed in attempts if ok and speed]
                result[model] = dict(attempts=len(attempts), failures=sum(not ok for ok, _ in attempts),
                                     feedback=len(votes), helpful=sum(v > 0 for v in votes),
                                     median_tokens_per_second=round(median(speeds), 1) if speeds else None)
            return result


def prefer_healthy(preferred, candidates, observations):
    """Switch within a suitable model class only with repeated failure or feedback evidence."""
    primary = observations.get(preferred, {})
    attempts = primary.get("attempts", 0)
    votes = primary.get("feedback", 0)
    for candidate in candidates:
        if candidate == preferred:
            continue
        other = observations.get(candidate, {})
        count = other.get("attempts", 0)
        if attempts >= 4 and primary.get("failures", 0) / attempts >= .5 and count >= 3 and other.get("failures", 0) / count <= .25:
            return candidate, "Measured generation reliability"
        n = other.get("feedback", 0)
        if votes >= 5 and n >= 5 and other.get("helpful", 0) / n - primary.get("helpful", 0) / votes >= .3:
            return candidate, "Recent helpfulness feedback"
    return preferred, None


def response_flags(result):
    text = result.get("answer", "")
    flags = []
    if result.get("context_warning"):
        flags.append(result["context_warning"])
    if result.get("is_truncated"):
        flags.append("Response reached the generation limit")
    if len(re.findall(r"(?m)^\s*```", text)) % 2:
        flags.append("Unclosed code block")
    if result.get("verification_error"):
        flags.append("Claim verification was incomplete")
    if result.get("citation_warnings"):
        flags.append("Citation warnings require inspection")
    verdicts = (result.get("verification") or {}).get("verdict_counts", {})
    for verdict in ("contradicted", "not_enough_info", "conflicting_evidence", "token_budget_exceeded", "verification_error", "nli_disabled"):
        if verdicts.get(verdict):
            flags.append(f"{verdicts[verdict]} claims marked {verdict.replace('_', ' ')}")
    return flags


def assessment(result, review=None, reviewer=None):
    flags = response_flags(result)
    if result.get("model_name") == "Local calculator":
        return dict(status="calculated", flags=[], review="not_requested", reviewer=None,
                    basis="Calculated by the bounded local arithmetic engine")
    evidence = result.get("verification") or {}
    checked = review == "completed" or (evidence.get("claim_count", 0) > 0 and not flags)
    return dict(status="needs_attention" if flags else "reviewed" if checked else "unchecked",
                flags=flags, review=review or "not_requested", reviewer=reviewer,
                basis="Format, completion and available claim checks; model review is advisory")
