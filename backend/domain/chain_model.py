"""Infer co-occurring chapters and test how one precedent can sway the result.

The baseline scoring is unchanged: binary topic tags, weighted Jaccard similarity
against the historical chains, at most five positive-similarity neighbors and a
0.55 support threshold.  On top of that baseline every original neighbor is
removed in turn and the neighbors are reselected from the remaining precedents
("leave one precedent out").  A chapter whose requirement differs between the
baseline and any reselection has *flipped*: its presence in the suggested chain
depends on a single exemplar.  If any reselection leaves fewer than two
positive-similarity precedents, no suggestion is emitted at all.
"""
import numpy as np
from sklearn.preprocessing import MultiLabelBinarizer

from core.errors import DomainError
from domain.terms import Chapter, Topic

THRESHOLD = 0.55
MAX_NEIGHBORS = 5
MIN_SUPPORT = 2


def _similarity(topics, rows):
    encoder = MultiLabelBinarizer(classes=[topic.value for topic in Topic])
    history = encoder.fit_transform([row["topics"] for row in rows]).astype(bool)
    requested = encoder.transform([topics])[0].astype(bool)
    overlap = np.logical_and(history, requested).sum(axis=1)
    union = np.logical_or(history, requested).sum(axis=1)
    return overlap / union


def _choose(indices, similarity, rows):
    nearest = sorted(indices, key=lambda index: (-similarity[index], rows[index]["code"]))[:MAX_NEIGHBORS]
    return [index for index in nearest if similarity[index] > 0]


def _scores(chosen, similarity, rows):
    total = sum(float(similarity[index]) for index in chosen)
    return {
        chapter.value: sum(float(similarity[index]) for index in chosen if chapter.value in rows[index]["chapters"]) / total
        for chapter in Chapter
    }


def _required(scores, mandatory):
    return sorted({Chapter.REGISTRY.value, *mandatory,
                   *(chapter for chapter, score in scores.items() if score >= THRESHOLD)})


def _evidence(chosen, similarity, rows):
    return [{"code": rows[index]["code"], "jaccard": float(similarity[index])} for index in chosen]


def assess(topics, rows, mandatory=()):
    """Return baseline scores, baseline evidence and the leave-one-out sensitivity."""
    similarity = _similarity(topics, rows)
    baseline = _choose(range(len(rows)), similarity, rows)
    if len(baseline) < MIN_SUPPORT:
        raise DomainError(409, "Existing precedent chains do not support these notice topics")
    base_scores = _scores(baseline, similarity, rows)
    base_required = _required(base_scores, mandatory)
    base_evidence = _evidence(baseline, similarity, rows)

    variants = []
    flips = {}
    for removed in baseline:
        code = rows[removed]["code"]
        remaining = [index for index in range(len(rows)) if index != removed]
        chosen = _choose(remaining, similarity, rows)
        if len(chosen) < MIN_SUPPORT:
            raise DomainError(
                409, f"Removing precedent {code} leaves fewer than two similar precedent chains",
            )
        scores = _scores(chosen, similarity, rows)
        required = _required(scores, mandatory)
        neighbors = _evidence(chosen, similarity, rows)
        variants.append({"removed": code, "neighbors": neighbors, "scores": scores, "required": required})
        for chapter in set(base_required) | set(required):
            was, now = chapter in base_required, chapter in required
            if was == now:
                continue
            entry = flips.setdefault(chapter, {
                "chapter": chapter,
                "baseline_required": was,
                "triggers": [],
                "neighbors_before": base_evidence,
                "neighbors_after": {},
            })
            entry["triggers"].append({"removed": code, "required": now})
            entry["neighbors_after"][code] = neighbors

    sensitivity = {
        "baseline": {"neighbors": base_evidence, "scores": base_scores, "required": base_required},
        "variants": variants,
        "flips": sorted(flips.values(), key=lambda item: item["chapter"]),
    }
    return base_scores, base_evidence, base_required, sensitivity


def infer(topics, rows):
    """Backward-compatible baseline inference (scores, neighbors)."""
    scores, evidence, _required_chapters, _sensitivity = assess(topics, rows)
    return scores, evidence
