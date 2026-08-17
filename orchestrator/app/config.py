import os
from pathlib import Path
from dotenv import load_dotenv

# Load .env if present; falls back to real environment variables otherwise.
_ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
if _ENV_PATH.exists():
    load_dotenv(_ENV_PATH)

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://appuser:apppassword@localhost:5432/appdb")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "").strip()
TARGET_REPO_PATH = os.getenv("TARGET_REPO_PATH", "../url-shortener-service")
MAX_RETRIES = int(os.getenv("MAX_RETRIES", "2"))

AGENT_MODE = "real" if ANTHROPIC_API_KEY else "simulated"
