"""Match a private trip note to known public places before building any model prompt."""

import re
from collections.abc import Sequence
from dataclasses import replace
from itertools import pairwise

from app.core.catalog_v2 import CatalogPoi, normalize

# Only public catalog IDs and their relative priority may leave the planner.
_INTERESTS = {
    "culture": r"van hoa|lich su|di san|kien truc",
    "nature": r"thien nhien|phong canh|ngam canh|sinh thai|chup anh",
    "relaxation": r"nghi duong|thu gian|nhe nhang|yen tinh|thu tha|nguoi lon tuoi|nguoi cao tuoi",
    "family": r"gia dinh|tre nho|tre em|em be|con nho|cho be",
    "adventure": r"kham pha|mao hiem|phieu luu|van dong",
    "food": r"am thuc|dac san|an uong|mon dia phuong|quan an",
}
# A venue type is more specific than a broad interest. Match it against the
# name, never infer accessibility, ingredients or other guarantees from tags.
_VENUES = {
    "chua": "chua|thien vien",
    "bao tang": "bao tang",
    "di tich": "di tich|co do|nha co",
    "bien": "bien|bai tam",
    "cho dem": "cho dem",
    "di dao|dao pho|pho di bo|dao buoi toi": "pho co|pho di bo|cho dem|ben ninh kieu|cau tinh yeu",
    "cho noi": "cho noi",
    "pho co": "pho co",
    "leo nui|leo doc|leo (?:nhieu )?bac|trekking|leo cau thang": "nui|dinh ban co|hang mua|ngu hanh son",
    "di thuyen|ngoi thuyen|cheo thuyen": "thuyen|ben tau|trang an|tam coc|cho noi",
    "an chay|mon chay": "chay|vegan|vegetarian",
}
_NEGATIVE = re.compile(r"\b(khong(?! gian)|tranh|bo qua|han che|ngai|dung di|it di)\b")
_SPLIT = re.compile(
    r"[,.;!?\n]+|\b(?:nhung|tuy nhien|thay vao do|con toi|muon|thich|uu tien)\b"
)
_GENERIC = {
    "khu du", "du lich", "khu di", "di tich", "sinh thai", "nha hang", "quan an",
    "quan the", "thanh pho", "khu vui", "vui choi", "trung tam", "dia diem",
    "diem den", "tham quan", "cua hang", "cong vien", "quan ca", "ca phe",
}


def _contains(text: str, pattern: str) -> bool:
    return re.search(rf"\b(?:{pattern})\b", text) is not None


def _pairs(text: str) -> set[str]:
    words = text.split()
    return {f"{x} {y}" for x, y in pairwise(words)} - _GENERIC


def _clauses(note: str):
    text = normalize(note.replace("\n", ","))
    # Keep negated verbs together, including "không muốn" and "không thích".
    text = re.sub(r"\b(khong|tranh|han che) (?:muon|thich|uu tien)\b", r"\1", text)
    text = text.replace("thay vi", ", tranh ")
    for part in _SPLIT.split(text):
        if not part.strip():
            continue
        negation = _NEGATIVE.search(part)
        if not negation:
            yield part.strip(), 1
            continue
        before, after = part[:negation.start()].strip(), part[negation.end():].strip()
        if before:
            yield before, 1
        if after:
            yield after, -1


def personalize(pois: list[CatalogPoi], note: str | None) -> list[CatalogPoi]:
    """Return request-local copies. Stronger, more specific mentions win."""
    if not note:
        return pois

    scores = [0] * len(pois)
    names = [re.sub(r"[^a-z0-9]+", " ", normalize(p.name)).strip() for p in pois]
    pairs = [_pairs(name) for name in names]
    for part, direction in _clauses(note):
        mentioned = _pairs(part)
        interests = {k for k, phrase in _INTERESTS.items() if _contains(part, phrase)}
        venues = [pattern for phrase, pattern in _VENUES.items() if _contains(part, phrase)]
        cafe = _contains(part, "cafe|ca phe|coffee")
        for i, poi in enumerate(pois):
            if mentioned & pairs[i]:
                weight = 3
            elif (cafe and poi.dining == "cafe") or any(
                _contains(names[i], pattern) for pattern in venues
            ):
                weight = 2
            elif interests.intersection(poi.categories):
                weight = 1
            else:
                continue
            if weight >= abs(scores[i]):
                scores[i] = direction * weight
    return [replace(p, preference_score=score) for p, score in zip(pois, scores)]


def reconcile_scores(pois: list[CatalogPoi], note: str | None) -> list[CatalogPoi]:
    """Keep explicit negative venue requests even when the model prefers a broad theme."""
    if not note:
        return pois
    local = personalize(pois, note)
    result = []
    for poi, match in zip(pois, local):
        model, rule = poi.preference_score, match.preference_score
        if model < 0 or rule <= -2:
            score = min(model, rule)
        elif rule == 3:
            score = max(model, rule)
        else:
            score = model or rule
        result.append(replace(poi, preference_score=score))
    return result


def preference_summary(pois: Sequence[CatalogPoi], scheduled: set[str]) -> str:
    """Report matches against the final schedule, including unfulfilled requests."""
    if not pois:
        return "Chưa tìm thấy điểm phù hợp với ghi chú. Thử nêu tên địa điểm hoặc hoạt động cụ thể."
    wanted = sorted((p for p in pois if p.preference_score > 0), key=lambda p: -p.preference_score)
    avoided = [p for p in pois if p.preference_score < 0]
    included = [p.name for p in wanted if p.poi_id in scheduled]
    remaining = [p.name for p in avoided if p.poi_id in scheduled]
    parts = []
    if included:
        parts.append("Điểm phù hợp trong lịch gồm " + ", ".join(included[:3]) + ".")
    elif wanted:
        parts.append("Chưa xếp được điểm phù hợp với ghi chú.")
    if remaining:
        parts.append("Lịch vẫn có điểm bạn muốn hạn chế như " + ", ".join(remaining[:3]) + ".")
    elif avoided:
        parts.append("Đã bỏ qua " + ", ".join(p.name for p in avoided[:2]) + " theo ghi chú.")
    return " ".join(parts)
