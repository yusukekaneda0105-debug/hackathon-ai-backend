import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.ml.routes import router as ml_router
from app.products import router as products_router


def _cors_origins() -> list[str]:
    raw = os.getenv("CORS_ORIGINS", "http://localhost:5173")
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


app = FastAPI(
    title="Student Reuse Marketplace API",
    version="0.1.0",
    description="Python API for the UTTC AI-course student reuse marketplace.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

app.include_router(products_router)
app.include_router(ml_router)


@app.get("/health", tags=["operations"])
def health() -> dict[str, str]:
    """Simple liveness endpoint for local and Cloud Run checks."""
    return {"status": "ok"}
