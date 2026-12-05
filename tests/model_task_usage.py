"""Aggregate host usage without dropping failed attempts or imputing missing counts."""

USAGE_FIELDS = (
    "input_tokens",
    "output_tokens",
    "cached_input_tokens",
    "cache_write_input_tokens",
    "uncached_input_tokens",
)


def token_count(value):
    return value if type(value) is int and value >= 0 else None


def read_turn_usage(turns):
    """The host runs one turn per attempt; no unique completed usage means unknown."""
    if len(turns) != 1 or not isinstance(turns[0], dict):
        return None
    usage = {key: token_count(turns[0].get(key)) for key in USAGE_FIELDS[:-1]}
    if not all(usage[key] is not None for key in USAGE_FIELDS[:2]):
        return None
    total, cached = usage["input_tokens"], usage["cached_input_tokens"]
    if cached is not None and cached <= total:
        usage["uncached_input_tokens"] = total - cached
    else:
        usage["cached_input_tokens"] = usage["uncached_input_tokens"] = None
    return usage


def summarize(runs, *, task_key=None):
    """Count all attempts in the numerator and each verified task once in the denominator."""
    wins = (
        len({row[task_key] for row in runs if row["success"]})
        if task_key is not None
        else sum(row["success"] for row in runs)
    )
    totals = {}
    counts = {}
    for key in USAGE_FIELDS:
        values = [token_count((row["usage"] or {}).get(key)) for row in runs]
        counts[key] = sum(value is not None for value in values)
        totals[key] = sum(values) if runs and counts[key] == len(runs) else None
    unknown = sum(
        any(token_count((row["usage"] or {}).get(key)) is None for key in USAGE_FIELDS[:2])
        for row in runs
    )
    per_win = (
        (totals["input_tokens"] + totals["output_tokens"]) / wins if wins and not unknown else None
    )
    return {
        "runs": len(runs),
        "successes": wins,
        "attempts_with_unknown_usage": unknown,
        "usage_attempt_counts": counts,
        "usage": totals,
        "tokens_per_success": per_win,
    }
