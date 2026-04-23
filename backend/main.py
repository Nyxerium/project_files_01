import logging
from pathlib import Path
from fastapi import FastAPI, Depends, Request
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse, RedirectResponse
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
from config import LOG_LEVEL, LOG_FILE, MSG_UNEXPECTED
from auth import authenticate_user, create_access_token, get_current_user, LoginRequest, LoginResponse
from search import perform_search, SearchRequest, SearchResponse

# === Logging Setup ===
_formatter = logging.Formatter(
	fmt="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
	datefmt="%Y-%m-%d %H:%M:%S"
)

_console_handler = logging.StreamHandler()
_console_handler.setFormatter(_formatter)

_file_handler = logging.FileHandler(LOG_FILE, encoding="utf-8")
_file_handler.setFormatter(_formatter)

_root = logging.getLogger()
_root.setLevel(LOG_LEVEL)
_root.addHandler(_console_handler)
_root.addHandler(_file_handler)

logger = logging.getLogger("main")

# === App ===
app = FastAPI(
	title="Smart Ticket Helper API",
	description="Semantische Suche über OTOBO-Support-Tickets (PoC)",
	version="1.0.0"
)

# === Rate Limiter ===
# Schützt /api/auth/login vor Brute-Force: 10 Versuche pro Minute pro IP.
limiter = Limiter(key_func=get_remote_address)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)


# CSP-Header: sagt dem Browser welche Quellen erlaubt sind (Schutz gegen XSS).
# Bootstrap + Alpine.js kommen vom jsdelivr CDN, alles andere nur vom eigenen Server.
@app.middleware("http")
async def add_csp_header(request: Request, call_next):
	response = await call_next(request)
	response.headers["Content-Security-Policy"] = (
		"default-src 'self'; "
		"script-src 'self' 'unsafe-eval' https://cdn.jsdelivr.net; "
		"style-src 'self' https://cdn.jsdelivr.net 'unsafe-inline'; "
		"img-src 'self' data:; "
		"connect-src 'self'; "
		"frame-ancestors 'none'"
	)
	return response

logger.info("Backend starting - log level %s", LOG_LEVEL)


# === Routes ===
@app.post("/api/auth/login", response_model=LoginResponse,
responses={
    401: {"description": "Invalid credentials"},
    403: {"description": "Account not authorized"},
    429: {"description": "Too many login attempts"},
})
@limiter.limit("10/minute")
def login(request: Request, body: LoginRequest):
	user = authenticate_user(body.username, body.password)
	token = create_access_token(user["username"], user["role"])
	return LoginResponse(token=token, username=user["username"], role=user["role"])


@app.post("/api/search", response_model=SearchResponse, responses={
    401: {"description": "Missing or invalid token"},
    422: {"description": "Query too short or too long"},
})
def search(request: SearchRequest, current_user: dict = Depends(get_current_user)):
	# Log query length only — nie den Query-Text selbst (Datenschutz)
	logger.info("Search request from user='%s', query_length=%d", current_user["username"], len(request.query))
	return perform_search(request.query)


# === Global Exception Handler ===
@app.exception_handler(Exception)
async def unexpected_error_handler(request: Request, exc: Exception):
	logger.exception("Unexpected error on %s %s: %s", request.method, request.url.path, exc)
	return JSONResponse(status_code=500, content={"detail": MSG_UNEXPECTED})


# === Root Redirect ===
@app.get("/")
def root():
	return RedirectResponse(url="/static/login.html")


# === Static Files — must be mounted last ===
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

logger.info("Backend ready - serving on port 8000, docs at /docs")
