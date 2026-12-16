"""Preference matching is local, bounded and scoped to a single request."""

from app.core.trip_preferences import personalize
from app.core.vn_regional_pois import regional_highlights_for


def test_note_matches_accents_both_ways_and_does_not_change_the_catalog():
    original = regional_highlights_for("Ninh Bình", "Ninh Bình")
    assert personalize(original, None) is original
    for note in (
        "Thích đi thuyền ở Tràng An nhưng không muốn leo núi.",
        "Thich di thuyen o Trang An, tranh leo nui",
    ):
        ranked = personalize(original, note)
        scores = {p.poi_id: p.preference_score for p in ranked}
        assert scores["VN-GUIDE:trang-an"] > scores["VN-GUIDE:tam-coc"] > 0
        assert scores["VN-GUIDE:hang-mua"] < 0
        assert scores["VN-GUIDE:bai-dinh"] == 0
    assert all(not p.preference_score for p in original)


def test_negative_lists_and_positive_place_names_have_separate_scope():
    pois = regional_highlights_for("Đà Nẵng", "Đà Nẵng")
    scores = {p.poi_id: p.preference_score for p in personalize(
        pois, "Tránh chùa và bảo tàng, muốn tắm biển Mỹ Khê"
    )}
    assert scores["VN-GUIDE:bao-tang-cham"] < 0
    assert scores["VN-GUIDE:chua-linh-ung"] < 0
    assert scores["VN-GUIDE:bien-my-khe"] > 0
    assert scores["VN-GUIDE:ngu-hanh-son"] == 0


def test_local_tourism_filter_skips_fitness_businesses():
    from app.adapters.ors import _is_low_quality_poi_name

    assert _is_low_quality_poi_name("Gym Bảo Anh")
    assert not _is_low_quality_poi_name("Chợ Cồn")
