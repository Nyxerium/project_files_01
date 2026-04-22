import os
import sys
import json
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

# === Environment Variables ===
JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY")
DATABASE_URL = os.getenv("DATABASE_URL")
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "bge-m3")
SIMILARITY_THRESHOLD = float(os.getenv("SIMILARITY_THRESHOLD", "0.55"))
JWT_EXPIRE_HOURS = int(os.getenv("JWT_EXPIRE_HOURS", "8"))
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()

if not JWT_SECRET_KEY:
	raise RuntimeError("JWT_SECRET_KEY fehlt in .env")
if not DATABASE_URL:
	raise RuntimeError("DATABASE_URL fehlt in .env")

# === JWT ===
JWT_ALGORITHM = "HS256"

# === Paths ===
PROJECT_ROOT = Path(__file__).resolve().parent.parent
LOGS_DIR = PROJECT_ROOT / "logs"
LOG_FILE = LOGS_DIR / "backend.log"
LOGS_DIR.mkdir(parents=True, exist_ok=True)

# === Mock Users ===
USERS_FILE = PROJECT_ROOT / "mock_users.json"

try:
	with open(USERS_FILE, encoding="utf-8") as f:
		MOCK_USERS = json.load(f)
except FileNotFoundError:
	MOCK_USERS = {}
	print("WARNING: mock_users.json fehlt -> kein Login möglich ausser in Tests", file=sys.stderr)

# === Search Parameters ===
QUERY_MIN_LENGTH = 1
QUERY_MAX_LENGTH = 2000
TOP_N = 3
MAX_RESULTS = 50

# === Error Messages ===
MSG_INVALID_CREDENTIALS = "Invalid username or password."
MSG_NOT_AUTHORIZED = "Account not authorized for access."
MSG_NO_TOKEN = "Authentication required."
MSG_TOKEN_BAD_FORMAT = "Invalid authorization header format."
MSG_TOKEN_INVALID = "Token is invalid or has expired."
MSG_SERVICE_UNAVAILABLE = "Search service temporarily unavailable."
MSG_QUERY_INVALID = "Query is empty or too long."
MSG_UNEXPECTED = "An unexpected error occurred. Please try again."

