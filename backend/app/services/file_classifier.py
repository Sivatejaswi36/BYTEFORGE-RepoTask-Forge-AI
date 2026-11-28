"""Shared file classification, secret detection, and binary heuristics."""

from __future__ import annotations

import os
import re

EXTENSION_TO_LANGUAGE: dict[str, str] = {
    ".py": "python",
    ".pyi": "python",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".go": "go",
    ".rs": "rust",
    ".java": "java",
    ".kt": "kotlin",
    ".rb": "ruby",
    ".php": "php",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".hpp": "cpp",
    ".cs": "csharp",
    ".sql": "sql",
    ".sh": "shell",
    ".bash": "shell",
    ".ps1": "powershell",
    ".json": "json",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".toml": "toml",
    ".xml": "xml",
    ".md": "markdown",
    ".rst": "restructuredtext",
    ".html": "html",
    ".css": "css",
    ".scss": "scss",
}

BINARY_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".ico",
        ".bmp",
        ".pdf",
        ".zip",
        ".tar",
        ".gz",
        ".tgz",
        ".7z",
        ".rar",
        ".exe",
        ".dll",
        ".so",
        ".dylib",
        ".bin",
        ".pyc",
        ".pyo",
        ".pyd",
        ".class",
        ".jar",
        ".war",
        ".woff",
        ".woff2",
        ".ttf",
        ".eot",
        ".mp3",
        ".mp4",
        ".wav",
        ".sqlite",
        ".db",
    }
)

_SAFE_ENV_TEMPLATES: frozenset[str] = frozenset({".env.example", ".env.template", ".env.sample"})
_SECRET_FILENAMES: frozenset[str] = frozenset(
    {
        ".env",
        ".npmrc",
        ".pypirc",
        ".netrc",
        "id_rsa",
        "id_dsa",
        "id_ecdsa",
        "id_ed25519",
        "credentials.json",
        "secrets.json",
        "secrets.yaml",
        "secrets.yml",
        "service-account.json",
    }
)
_SECRET_EXTENSIONS: frozenset[str] = frozenset({".pem", ".key", ".p12", ".pfx", ".jks", ".keystore"})
_SECRET_PATH_RE = re.compile(r"(^|/)\.env(\.|$)", re.IGNORECASE)

CONFIG_FILENAMES: frozenset[str] = frozenset(
    {
        "pyproject.toml",
        "setup.py",
        "setup.cfg",
        "requirements.txt",
        "requirements-dev.txt",
        "pipfile",
        "poetry.lock",
        "package.json",
        "package-lock.json",
        "pnpm-lock.yaml",
        "yarn.lock",
        "tsconfig.json",
        "vite.config.ts",
        "vite.config.js",
        "tailwind.config.ts",
        "tailwind.config.js",
        "dockerfile",
        "docker-compose.yml",
        "docker-compose.yaml",
        "makefile",
        ".gitignore",
        ".env.example",
        "cargo.toml",
        "go.mod",
        "pom.xml",
        "build.gradle",
        "pytest.ini",
        ".flake8",
        "ruff.toml",
    }
)

TEST_DIR_NAMES: frozenset[str] = frozenset({"tests", "test", "__tests__", "spec", "specs"})


def detect_extension(rel_path: str) -> str:
    """Return lowercase file extension or '(no_ext)' if absent."""
    _, ext = os.path.splitext(os.path.basename(rel_path))
    return ext.lower() if ext else "(no_ext)"


def detect_language(rel_path: str) -> str:
    """Infer programming/markup language from filename or extension."""
    basename = os.path.basename(rel_path).lower()
    if basename == "dockerfile":
        return "dockerfile"
    if basename == "makefile":
        return "makefile"
    ext = detect_extension(rel_path)
    return EXTENSION_TO_LANGUAGE.get(ext, "unknown")


def is_secret_path(rel_path: str) -> bool:
    """Identify sensitive secret or credential files that must never be indexed or exposed."""
    basename = os.path.basename(rel_path).lower()
    if basename in _SAFE_ENV_TEMPLATES:
        return False
    if basename in _SECRET_FILENAMES:
        return True
    if _SECRET_PATH_RE.search(rel_path):
        return True
    _, ext = os.path.splitext(basename)
    if ext in _SECRET_EXTENSIONS:
        return True
    if "secret" in basename and ext in {".json", ".yaml", ".yml", ".toml", ".ini", ".env"}:
        return True
    return False


def is_binary_content(rel_path: str, sample: bytes) -> bool:
    """Heuristically determine whether a file is binary via extension or NUL/control bytes."""
    ext = detect_extension(rel_path)
    if ext in BINARY_EXTENSIONS:
        return True
    if not sample:
        return False
    if b"\x00" in sample[:8192]:
        return True
    try:
        sample[:8192].decode("utf-8")
        return False
    except UnicodeDecodeError:
        return True


def is_test_path(rel_path: str) -> bool:
    """Detect whether a normalized relative path belongs to a test file or test directory."""
    parts = [p.lower() for p in rel_path.split("/")]
    if any(part in TEST_DIR_NAMES for part in parts[:-1]):
        return True
    basename = parts[-1]
    return (
        basename.startswith("test_")
        or basename.endswith(("_test.py", "_test.go", "_test.rs"))
        or ".test." in basename
        or ".spec." in basename
    )


def is_readme_path(rel_path: str) -> bool:
    """Return True if path is a README document."""
    basename = os.path.basename(rel_path).lower()
    return basename in {"readme", "readme.md", "readme.rst", "readme.txt"}


def is_config_path(rel_path: str) -> bool:
    """Return True if path is a recognized build, dependency, or runtime configuration file."""
    basename = os.path.basename(rel_path).lower()
    return basename in CONFIG_FILENAMES or basename.startswith("requirements") and basename.endswith(".txt")
