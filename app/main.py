import os
from urllib.parse import urlsplit

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.account import router as account_router
from app.ai import router as ai_router
from app.favorites import router as favorites_router
from app.meetup import router as meetup_router
from app.messages import router as messages_router
from app.ml.routes import router as ml_router
from app.notifications import router as notifications_router
from app.products import router as products_router
from app.purchase_requests import router as purchase_requests_router
from app.skills import router as skills_router
from app.universities import router as universities_router


def _cors_origins() -> list[str]:
    raw = os.getenv("CORS_ORIGINS", "http://localhost:5173")
    origins = [origin.strip() for origin in raw.split(",") if origin.strip()]
    for origin in origins:
        url = urlsplit(origin)
        if (
            url.scheme not in {"http", "https"}
            or not url.hostname
            or "*" in origin
            or url.username is not None
            or url.path
            or "?" in origin
            or "#" in origin
        ):
            raise ValueError("CORS_ORIGINS must contain only exact HTTP(S) origins")
        # Reading .port validates an explicitly configured port.
        _ = url.port
    return origins


app = FastAPI(
    title="Student Reuse Marketplace API",
    version="0.1.0",
    description="Python API for the UTTC AI-course student reuse marketplace.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)

app.include_router(products_router)
app.include_router(account_router)
app.include_router(universities_router)
app.include_router(meetup_router)
app.include_router(messages_router)
app.include_router(notifications_router)
app.include_router(purchase_requests_router)
app.include_router(skills_router)
app.include_router(favorites_router)
app.include_router(ml_router)
app.include_router(ai_router)


@app.get("/health", tags=["operations"])
def health() -> dict[str, str]:
    """Simple liveness endpoint for local and Cloud Run checks."""
    return {"status": "ok"}
