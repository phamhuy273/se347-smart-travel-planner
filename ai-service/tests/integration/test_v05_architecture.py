"""V-05 checks for import direction, composition root wiring, and model-off plans."""

import ast
from pathlib import Path

from fastapi.testclient import TestClient

from app.agents.coordinator_v2 import CoordinatorPlanServiceV2
from app.config import Settings
from app.core.catalog_v2 import FixtureCatalog
from app.core.errors import ProviderUnavailable
from app.main import create_app
from app.models.contracts_v2 import PlanRequestV2

BACKEND = Path(__file__).resolve().parents[2]
FORBIDDEN_ROOTS = {"fastapi", "httpx", "langgraph"}


class RecordingCatalog(FixtureCatalog):
    def __init__(self):
        super().__init__()
        self.resolved_fields = []

    def resolve(self, query, *, field):
        self.resolved_fields.append(field)
        return super().resolve(query, field=field)


class UnavailableModel:
    name = "sentinel-model"

    def __init__(self):
        self.calls = 0

    def generate(self, prompt, *, max_output_tokens, temperature=None, top_p=None):
        self.calls += 1
        raise ProviderUnavailable(retryable=False)


class RecordingRetriever:
    def __init__(self):
        self.calls = 0

    def retrieve(self, request, *, bundle, ledger):
        self.calls += 1
        return []


def test_core_has_no_framework_imports():
    files = sorted((BACKEND / "app/core").rglob("*.py"))
    assert files, "Positive control: the core directory must contain Python modules"
    violations = []
    for path in files:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), filename=str(path))):
            if isinstance(node, ast.Import):
                imports = [item.name for item in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                imports = [node.module or ""]
            else:
                continue
            for module in imports:
                if module.split(".")[0] in FORBIDDEN_ROOTS:
                    violations.append(f"{path.relative_to(BACKEND)}:{node.lineno}: {module}")
    assert not violations, "\n".join(violations)


def test_composition_root_injects_ports_and_mode_h_preserves_business_flow():
    catalog, model, retriever = RecordingCatalog(), UnavailableModel(), RecordingRetriever()
    settings = Settings(environment="test", data_mode="fixture")
    app = create_app(settings=settings, catalog_v2=catalog, text_model=model, rag_retriever=retriever)
    service = app.state.plan_builder_v2
    assert isinstance(service, CoordinatorPlanServiceV2)
    assert app.state.catalog_v2 is catalog and service.catalog is catalog
    assert app.state.text_model is model and service.rag_retriever is retriever
    assert service.llm_planner is not None

    request = PlanRequestV2.model_validate_json(
        (BACKEND / "examples/v2/plan_request.json").read_text(encoding="utf-8")
    )
    baseline = CoordinatorPlanServiceV2(FixtureCatalog(), eval_mode="H").plan(
        request, request_id="baseline"
    )
    payload = request.model_dump(mode="json")
    with TestClient(app) as client:
        fallback = client.post("/api/v2/plans", json=payload)
        assert fallback.status_code == 200
        assert catalog.resolved_fields == ["origin", "destination"]
        assert model.calls > 0 and retriever.calls > 0
        assert "MODEL_UNAVAILABLE" in {warning["code"] for warning in fallback.json()["warnings"]}
        calls_before_h = model.calls, retriever.calls

        # Keep the same injected ports and make model-off explicit for this request.
        service.eval_mode = "H"
        response = client.post("/api/v2/plans", json=payload)
    assert response.status_code == 200
    assert catalog.resolved_fields == ["origin", "destination"] * 2
    assert (model.calls, retriever.calls) == calls_before_h
    result = response.json()
    assert result["resolved_locations"] == baseline.resolved_locations.model_dump(mode="json")
    assert result["days"] == baseline.model_dump(mode="json")["days"]
    assert result["budget"] == baseline.budget.model_dump(mode="json")
    assert result["status"] == baseline.status
    assert result["feasibility"] == baseline.feasibility
    assert result["resource_usage"]["model_calls"] == 0
    assert result["rag_citations"] == []
    assert result["days"] and result["budget"]["items"]
