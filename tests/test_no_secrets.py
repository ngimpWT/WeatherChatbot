"""Scans the project's own files for anything shaped like a real API key.

Guards against accidentally committing a key in code, tests, docs, or examples.
The .env file is never opened, and .venv/ (installed packages) is skipped.
"""

import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {".venv", ".git", "__pycache__", ".pytest_cache"}
SCANNED_SUFFIXES = {".py", ".md", ".toml", ".ini", ".txt", ".example"}

KEY_PATTERNS = [
    re.compile(r"xai-[A-Za-z0-9]{20,}"),  # xAI keys
    re.compile(r"\b[0-9a-f]{32}\b"),  # OpenWeather keys (32 hex characters)
]


def project_files():
    for path in PROJECT_ROOT.rglob("*"):
        relative = path.relative_to(PROJECT_ROOT)
        if any(part in SKIP_DIRS for part in relative.parts):
            continue
        if path.name == ".env":  # never read the real secrets file
            continue
        if path.is_file() and path.suffix in SCANNED_SUFFIXES:
            yield path


def test_scan_covers_the_project():
    names = {p.name for p in project_files()}
    assert {"weather_api.py", "agent.py", "app.py", ".env.example"} <= names
    assert ".env" not in names


def test_no_key_like_strings_in_project_files():
    findings = []
    for path in project_files():
        text = path.read_text(encoding="utf-8")
        for pattern in KEY_PATTERNS:
            if pattern.search(text):
                findings.append(f"{path.relative_to(PROJECT_ROOT)} matches {pattern.pattern}")
    assert findings == []


def test_env_example_has_placeholders_only():
    lines = (PROJECT_ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    values = [line.split("=", 1)[1] for line in lines if "=" in line and not line.startswith("#")]
    assert values and all(v.startswith("your-") for v in values)


def test_gitignore_covers_required_entries():
    entries = (PROJECT_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    for required in [".env", ".venv/", "__pycache__/", ".pytest_cache/"]:
        assert required in entries
