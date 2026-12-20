"""Build a source-only TalentFlow ZIP without local databases, credentials, or caches."""

from __future__ import annotations

from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "TalentFlow-Updated.zip"
EXCLUDED_DIRS = {
    ".git",
    ".aws",
    ".agents",
    ".codex",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".pytest_runtime",
    ".pytest_coverage",
    ".pytest_security",
    "__pycache__",
    ".venv",
    "venv",
    "node_modules",
    "dist",
    "build",
    "coverage",
    "data",
}


def include_file(path: Path) -> bool:
    relative = path.relative_to(ROOT)
    if any(
        part in EXCLUDED_DIRS or part.startswith(".pytest_") or part.startswith(".release_smoke")
        for part in relative.parts
    ):
        return False
    name = path.name.lower()
    if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
        return False
    if name.endswith((".db", ".db-shm", ".db-wal", ".sqlite", ".sqlite3", ".pyc", ".key", ".pem")):
        return False
    if name in {"talentflow-updated.zip", ".coverage"} or name.endswith(".log"):
        return False
    return path.is_file()


def main() -> None:
    files = sorted(path for path in ROOT.rglob("*") if include_file(path))
    with ZipFile(OUTPUT, "w", compression=ZIP_DEFLATED, compresslevel=8) as archive:
        for path in files:
            archive.write(path, path.relative_to(ROOT).as_posix())
    print(f"Wrote {OUTPUT} with {len(files)} source/config/test files")


if __name__ == "__main__":
    main()
