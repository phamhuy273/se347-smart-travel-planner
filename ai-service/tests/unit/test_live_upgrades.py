import httpx

from app.adapters.http import ProviderHttp
from app.adapters.scooter import ScooterRouter
from app.core.budget import request_scope
from app.core.catalog_v2 import CatalogPoi
from app.core.live_reference_costs import LiveReferenceCostCatalog
from app.core.trip_preferences import reconcile_scores
from app.core.visitor_info import visitor_info
from app.models.contracts_v2 import MinuteRange


def test_admission_and_hours_use_same_source():
    data = visitor_info("VN-GUIDE:bao-tang-cham")
    assert data["hours"] == "07:00-17:00"
    quote = LiveReferenceCostCatalog().activity_price("VN-GUIDE:bao-tang-cham", "dn")
    assert quote.unit_price_range_vnd.lower == data["price"] == 60000
    assert visitor_info("ORS-POI:unknown") is None
    assert "2025" in visitor_info("VN-GUIDE:trang-an")["label"]


def test_directed_motorbike_routes():
    calls = []

    def handler(req):
        assert b"motor_scooter" in req.content
        assert "authorization" not in req.headers
        calls.append(req)
        return httpx.Response(200, json={"trip": {"summary": {"length": 6.2, "time": 921}}})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    router = ScooterRouter(ProviderHttp("valhalla", client), "http://localhost:8002")
    a, b = (105.9, 20.2), (106.0, 20.3)
    with request_scope():
        first = router.route(a, b)
        assert first.distance_meters == 6200
        assert first.duration_minutes.upper == 16
        assert router.route(a, b) == first
        assert router.route(b, a)
        assert len(calls) == 2


def test_exclusion_beats_generic_nature_interest():
    p = CatalogPoi(
        "a",
        "Hang Múa – Đỉnh Ngọa Long",
        (105.0, 20.0),
        ("nature",),
        MinuteRange(lower=30, upper=60),
        (),
        preference_score=3,
    )
    assert reconcile_scores([p], "Ưu tiên thiên nhiên, tránh leo núi")[0].preference_score < 0
    assert reconcile_scores([p], "Không thích leo nhiều bậc thang")[0].preference_score < 0
