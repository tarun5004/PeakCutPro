"""Bounded candidate selection and ranking in seconds relative to the supplied media."""

from bisect import bisect_left, bisect_right
from collections.abc import Mapping
from difflib import SequenceMatcher
from math import isfinite
from numbers import Real
import re

MAX_WORDS = 50_000
MAX_SAMPLES = 10_000
MAX_CANDIDATES = 32
TEXT_LIMIT = 2_000
SENTENCE_END = re.compile(r"""[.!?।！？…]["'”’)]*$""")
PROMOTION = re.compile(r"^(?:welcome back|like and subscribe|this video is sponsored)\b", re.I)
MODALITIES = {"audio": "audio_energy", "visual": "visual_activity"}


def _number(value, low, high):
    if isinstance(value, bool) or not isinstance(value, Real) or not low <= value <= high or not isfinite(value):
        raise ValueError("Candidate analysis received a number outside its allowed range.")
    return float(value)


def _signal(samples, duration):
    times, values = [], []
    for sample in samples:
        if len(times) == MAX_SAMPLES or not isinstance(sample, (list, tuple)) or len(sample) != 2:
            raise ValueError("Candidate analysis received too many or invalid media samples.")
        times.append(_number(sample[0], times[-1] if times else 0, duration))
        values.append(_number(sample[1], -1e6, 1e6))
    return times, values


def duplicate(left, right):
    intersection = min(left["end"], right["end"]) - max(left["start"], right["start"])
    shorter = min(left["end"] - left["start"], right["end"] - right["start"])
    if shorter > 0 and intersection / shorter >= .65:
        return True
    a = re.findall(r"[^\W_]+", left["text"].casefold())
    b = re.findall(r"[^\W_]+", right["text"].casefold())
    return min(len(a), len(b)) >= 5 and SequenceMatcher(None, a[:80], b[:80], autojunk=False).ratio() >= .88


def build_candidates(words, duration, strategy, *, energy=(), activity=(), scene_boundaries=(),
                     min_len=None, max_len=None, limit=MAX_CANDIDATES):
    """Find sentence groups first and use measured signal peaks when speech is missing."""
    duration = _number(duration, 0, 86_400)
    if type(limit) is not int or not 1 <= limit <= MAX_CANDIDATES:
        raise ValueError("Candidate limit must be from 1 to 32.")
    minimum = _number(strategy["duration"]["min"] if min_len is None else min_len, .1, 180)
    maximum = _number(strategy["duration"]["max"] if max_len is None else max_len, minimum, 180)
    if len(words) > MAX_WORDS or len(scene_boundaries) > MAX_SAMPLES:
        raise ValueError("This block has too many transcript words or scene boundaries.")
    starts, ends, tokens = [], [], []
    for word in words:
        if not isinstance(word, Mapping) or not isinstance(word.get("w"), str) or len(word["w"]) > 200:
            raise ValueError("Invalid transcript word.")
        start = _number(word.get("s"), starts[-1] if starts else 0, duration)
        end = _number(word.get("e"), start, duration)
        starts.append(start)
        ends.append(end)
        tokens.append(word["w"].strip())

    audio_times, audio_values = _signal(energy, duration)
    visual_times, visual_values = _signal(activity, duration)
    scenes = sorted({_number(value, 0, duration) for value in scene_boundaries})
    if duration < minimum:
        return []
    # Preserve a sample in each part of the source even if one part is much louder.
    buckets = {}
    bucket_width = duration / limit
    visual_priority = strategy["resolved"] in {"gaming", "sports", "entertainment", "music"}

    def offer(start, end, text, complete, speech=False):
        if end - start < minimum - 1e-8 or end - start > maximum + 1e-8 or PROMOTION.search(text):
            return
        observations = {}
        for label, times, values in (("audio_energy", audio_times, audio_values),
                                     ("visual_activity", visual_times, visual_values)):
            first, last = bisect_left(times, start), bisect_right(times, end)
            if first < last:
                # Use a bounded sample grid to avoid scanning dense signals for each candidate.
                step = max(1, (last - first + 31) // 32)
                observations[label] = round(max(values[first:last:step]), 2)
        scene_count = bisect_right(scenes, end) - bisect_left(scenes, start)
        if scene_count:
            observations["scene_changes"] = scene_count
        preference = (speech and complete, speech, len(text.split()) >= 5,
                      observations.get("visual_activity", 0) if visual_priority else 0)
        row = {"start": start, "end": end, "text": text, "complete_boundary": complete,
               "observations": observations}
        number = min(limit - 1, int(start / bucket_width))
        bucket = buckets.setdefault(number, [])
        bucket.append((preference, row))
        bucket.sort(key=lambda item: item[0], reverse=True)
        del bucket[3:]

    # A sentence may end at punctuation or a pause. A forced trim is visible to the judge.
    boundaries = [i + 1 for i, token in enumerate(tokens) if SENTENCE_END.search(token)
                  or i == len(tokens) - 1 or starts[i + 1] - ends[i] >= 1.25]
    if boundaries:
        for first in [0, *boundaries[:-1]]:
            start = starts[first]
            earliest = bisect_right(boundaries, first)
            for boundary in boundaries[earliest:earliest + 24]:
                tail = ends[boundary - 1]
                if tail - start > maximum:
                    break
                if tail - start >= minimum:
                    end_is_known = boundary < len(tokens) or bool(SENTENCE_END.search(tokens[boundary - 1]))
                    offer(start, tail, " ".join(tokens[first:min(boundary, first + 300)])[:TEXT_LIMIT],
                          end_is_known, True)
                    break
            else:
                boundary = None
            if boundary is not None and ends[boundary - 1] - start > maximum:
                cutoff = bisect_right(starts, start + maximum)
                if cutoff > first:
                    offer(start, min(start + maximum, ends[cutoff - 1]),
                          " ".join(tokens[first:min(cutoff, first + 300)])[:TEXT_LIMIT], False, True)

    if not buckets:
        anchors = [(value, t) for t, value in zip(audio_times, audio_values) if value >= -45]
        anchors += [(value, t) for t, value in zip(visual_times, visual_values) if value > 0]
        anchors += [(1, t) for t in scenes]
        for _, at in sorted(anchors, reverse=True)[:limit * 4]:
            start = min(duration - minimum, max(0, at - minimum / 2))
            first, last = bisect_left(starts, start), bisect_left(starts, start + minimum)
            offer(start, start + minimum, " ".join(tokens[first:min(last, first + 300)])[:TEXT_LIMIT], False)

    result = []
    for depth in range(3):
        for _, bucket in sorted(buckets.items()):
            if len(bucket) <= depth:
                continue
            row = bucket[depth][1]
            if not any(duplicate(row, existing) for existing in result):
                result.append(row)
            if len(result) == limit:
                break
        if len(result) == limit:
            break
    return [dict(row, id=f"c{index:02d}") for index, row in enumerate(
        sorted(result, key=lambda row: (row["start"], row["end"])), 1)]


def rank_candidates(candidates, judgments, strategy, *, max_clips=6, visual_ids=(), unmatched_quote=None):
    """Ignore unavailable modalities and keep the original candidate timestamps."""
    if not 1 <= max_clips <= 20 or len(candidates) > MAX_CANDIDATES or len(judgments) > len(candidates):
        raise ValueError("Too many clips or candidate judgments.")
    by_id = {row["id"]: row for row in candidates}
    weights = strategy["weights"]
    seen, ranked = set(), []
    for judgment in judgments:
        if not isinstance(judgment, Mapping) or not isinstance(judgment.get("id"), str):
            raise ValueError("Candidate judgment is missing its ID.")
        candidate_id = judgment["id"]
        if candidate_id not in by_id or candidate_id in seen or type(judgment.get("accept")) is not bool:
            raise ValueError("Candidate judgment contains an unknown or repeated ID or missing decision.")
        seen.add(candidate_id)
        if not judgment["accept"]:
            continue
        row = by_id[candidate_id]
        quote, reason = judgment.get("quote"), judgment.get("reason")
        if not isinstance(reason, str) or not reason.strip() or not isinstance(quote, str):
            raise ValueError("Candidate judgment must include a reason and a quote.")
        if row["text"]:
            words = quote.strip().split()
            # Normalize spacing and case, and keep the original transcript's spelling in the result.
            match = re.search(r"\s+".join(map(re.escape, words)), row["text"], re.IGNORECASE) if words else None
            if not match:
                if unmatched_quote is None:
                    raise ValueError("Candidate quote was not found in the transcript.")
                unmatched_quote(candidate_id)
                continue
            quote = match.group()
        if not row["text"] and (quote.strip() or candidate_id not in visual_ids):
            continue
        scores = judgment.get("scores")
        if not isinstance(scores, Mapping) or any(key not in weights for key in scores):
            raise ValueError("Candidate judgment has invalid score components.")
        components = {key: _number(scores.get(key), 0, 100) for key in weights if key not in MODALITIES}
        if candidate_id in visual_ids and "visual" in scores:
            components["visual"] = _number(scores["visual"], 0, 100)
        active = {key: weights[key] for key in components if weights[key] > 0}
        total = sum(active.values())
        if not total:
            raise ValueError("This strategy needs a positive weight for available evidence.")
        effective = {key: value / total for key, value in active.items()}
        score = round(sum(components[key] * weight for key, weight in effective.items()))
        ranked.append(dict(row, score=score, components=components, weights=effective,
                           quote=quote.strip(), reason=reason.strip()[:300],
                           warnings=[f"{key} quality was not assessed." for key in MODALITIES if key not in components]))
    selected = []
    for row in sorted(ranked, key=lambda row: (-row["score"], row["start"], row["id"])):
        if not any(duplicate(row, previous) for previous in selected):
            selected.append(row)
        if len(selected) == max_clips:
            break
    return selected
