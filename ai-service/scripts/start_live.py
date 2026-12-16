"""Run from ai-service with the preview extra installed."""
import os
from pathlib import Path

import uvicorn
from dotenv import dotenv_values


def main():
    root = Path(__file__).resolve().parents[1]
    config = dotenv_values(root / ".env", encoding="utf-8-sig", interpolate=False)
    for name in ("SE214_ORS_API_KEY", "SE214_GEMINI_API_KEY"):
        value = (config.get(name) or "").strip()
        if not value:
            raise SystemExit(f"Missing {name} in ai-service/.env")
        os.environ[name] = value
    os.environ.setdefault("SE214_SCOOTER_URL", config.get("SE214_SCOOTER_URL", "https://valhalla1.openstreetmap.de") or "")
    os.environ.update(SE214_ENV="production", SE214_DATA_MODE="live",
                      SE214_PREFERENCE_INTERPRETER="1")
    uvicorn.run("app.main:app", app_dir=str(root), host="127.0.0.1", port=8000)


if __name__ == "__main__":
    main()
