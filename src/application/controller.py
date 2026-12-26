"""The web app: CORS, error handling and the routers (application/api/). Run with
`uvicorn application.controller:app` from src/. Endpoints only read the request, call a service
and return its answer."""
import mimetypes
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from application.api import experiments, trading
from application.errors import BrokerStopped, Conflict, InvalidInput, NotConnected, NotFound
from utils.logging_config import setup_logging

setup_logging()

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173"
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)

# The HTTP status each service error becomes. Anything else is a 500, logged with its traceback.
STATUSES = {InvalidInput: 400, NotFound: 404, Conflict: 409, BrokerStopped: 502, NotConnected: 503}
for error, status in STATUSES.items():
    app.add_exception_handler(
        error, lambda request, exc, status=status: JSONResponse(status_code=status, content={"detail": str(exc)}))

app.include_router(experiments.router)
app.include_router(trading.router)

# The built frontend (npm run build), so the whole app is one server. Last, so the API routes come first.
FRONTEND = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if FRONTEND.exists():
    mimetypes.add_type("text/javascript", ".js")   # some Windows setups call .js plain text, which browsers refuse to run
    app.mount("/", StaticFiles(directory=FRONTEND, html=True))
