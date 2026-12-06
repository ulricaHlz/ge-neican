"""Transparent two-axis editorial scoring; factual verification is separate."""


IMMEDIATE_WEIGHTS = {
    "material_change": 25,
    "strategic_relevance": 25,
    "affected_scope": 20,
    "urgency": 15,
    "information_gain": 15,
}
LONGITUDINAL_WEIGHTS = {
    "topic_continuity": 30,
    "trend_signal": 25,
    "baseline_value": 20,
    "revisitability": 15,
    "counterfactual_value": 10,
}


def _score(components, weights):
    missing = sorted(set(weights) - set(components))
    extra = sorted(set(components) - set(weights))
    if missing or extra:
        detail = []
        if missing:
            detail.append("missing components: " + ", ".join(missing))
        if extra:
            detail.append("unknown components: " + ", ".join(extra))
        raise ValueError("; ".join(detail))
    if any(type(value) is not int or not 0 <= value <= 5 for value in components.values()):
        raise ValueError("component scores must be integers from 0 through 5")
    return round(sum(components[name] * weight / 5 for name, weight in weights.items()))


def classify_scores(immediate_score, longitudinal_score):
    """Map two 0–100 scores to an editorial level, independent of evidence status."""
    scores = (immediate_score, longitudinal_score)
    if any(not isinstance(value, (int, float)) or not 0 <= value <= 100 for value in scores):
        raise ValueError("scores must be numbers from 0 through 100")
    if immediate_score >= 80 or (immediate_score >= 70 and longitudinal_score >= 75):
        return "A"
    if immediate_score >= 60 or (immediate_score >= 50 and longitudinal_score >= 65):
        return "B"
    if immediate_score >= 40 or longitudinal_score >= 50:
        return "C"
    return "exclude"


def score_event(immediate, longitudinal):
    immediate_score = _score(immediate, IMMEDIATE_WEIGHTS)
    longitudinal_score = _score(longitudinal, LONGITUDINAL_WEIGHTS)
    return {
        "immediate_score": immediate_score,
        "longitudinal_score": longitudinal_score,
        "display_level": classify_scores(immediate_score, longitudinal_score),
    }
