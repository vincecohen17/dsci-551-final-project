"""Shared settings. Values come from environment variables or a .env file in the repo root."""
import os
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]

try:  # optional: python-dotenv
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
except ImportError:
    pass

RAW_DIR = ROOT / "data" / "raw"
CLEAN_DIR = ROOT / "data" / "clean"
RESULTS_DIR = ROOT / "results"
SQL_DIR = ROOT / "sql"

MYSQL_HOST = os.getenv("MYSQL_HOST", "127.0.0.1")
MYSQL_PORT = int(os.getenv("MYSQL_PORT", "3306"))
MYSQL_USER = os.getenv("MYSQL_USER", "root")
MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD", "")
MYSQL_DB = os.getenv("MYSQL_DB", "nhl551")

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017")
MONGO_DB = os.getenv("MONGO_DB", "nhl551")
MONGO_SEASON = int(os.getenv("MONGO_SEASON", "20242025"))

SEASONS = [s.strip() for s in os.getenv("NHL_SEASONS", "20232024,20242025").split(",") if s.strip()]
API_SLEEP_S = float(os.getenv("NHL_API_SLEEP", "1.0"))
