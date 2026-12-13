"""Central config.

Import this module BEFORE cognee anywhere, so .env is loaded first.
"""
import os
from pathlib import Path

import certifi
from dotenv import load_dotenv

load_dotenv()


def repair_ssl_cert_env() -> None:
    """Make SSL_CERT_FILE and SSL_CERT_DIR point at paths Python can open.

    MSYS2 shells (Git Bash, UCRT64) export Unix-style paths such as
    /ucrt64/ssl/certs/ca-bundle.crt. Windows Python cannot open them, so every
    HTTP client in the process fails with FileNotFoundError before sending a
    request. Fall back to certifi's bundle, or to the default, when they are broken.
    """
    cert_file = os.environ.get("SSL_CERT_FILE")
    if cert_file and not Path(cert_file).is_file():
        os.environ["SSL_CERT_FILE"] = certifi.where()

    cert_dir = os.environ.get("SSL_CERT_DIR")
    if cert_dir and not Path(cert_dir).is_dir():
        del os.environ["SSL_CERT_DIR"]


repair_ssl_cert_env()

# src/research/config.py -> repo root is three levels up
REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "data"
PDF_DIR = DATA_DIR / "pdfs"

# Cognee storage must live on a SHORT path on Windows: under site-packages the
# LanceDB file paths exceed the 260 character limit and cognify fails. Set
# COGNEE_ROOT to override (servers, Docker, CI). Elsewhere, default to the repo.
_DEFAULT_COGNEE_ROOT = "D:/cg" if os.name == "nt" else str(DATA_DIR / "cognee")
COGNEE_ROOT = Path(os.getenv("COGNEE_ROOT", _DEFAULT_COGNEE_ROOT))

# One Cognee dataset per workspace. Sprint 1 uses a single default workspace.
DEFAULT_WORKSPACE = os.getenv("WORKSPACE", "ws_default")

# Answer generation (generation/answer.py): OpenRouter through LiteLLM.
# GENERATION_MODEL is the OpenRouter name without the "openrouter/" prefix.
GENERATION_MODEL = os.getenv("GENERATION_MODEL", "openai/gpt-4o-mini")
GENERATION_ENDPOINT = os.getenv("GENERATION_ENDPOINT", "https://openrouter.ai/api/v1")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    return int(raw) if raw else default


# Longest answer, in tokens. Also limits what OpenRouter holds back per request.
ANSWER_MAX_TOKENS = _env_int("ANSWER_MAX_TOKENS", 600)
# Most tokens (input plus output) one process may spend on answers. 0 turns the cap off.
SESSION_TOKEN_BUDGET = _env_int("SESSION_TOKEN_BUDGET", 200_000)

# Pages with fewer characters than this after extraction are skipped.
# Chosen arbitrarily for now, record any change in PROCESS_LOG.md.
MIN_PAGE_CHARS = 20