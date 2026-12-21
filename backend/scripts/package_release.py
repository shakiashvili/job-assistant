"""Build a source-only TalentFlow ZIP without local databases, credentials, or caches."""

from __future__ import annotations

from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "TalentFlow-Updated.zip"
EXCLUDED_DIRS = {
    ".git",
    "TalentFlow-Remote-B2B",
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
    if (name.startswith(".env") and name != ".env.example") or path.is_symlink():
        return False
    if name.endswith((".pdf", ".doc", ".docx", ".rtf", ".db", ".db-shm", ".db-wal", ".sqlite", ".sqlite3", ".pyc", ".key", ".pem", ".zip", ".eml", ".p12", ".sqlite-wal")):
        return False
    if name in {"talentflow-updated.zip", ".coverage", "credentials.json", "token.json", "candidate_skills.md", "ground_truth.json"} or name.endswith(".log"):
        return False
    if name.startswith(".coverage") or any((parent / "backend/app/main.py").is_file() for parent in path.parents if parent != ROOT and ROOT in parent.parents):
        return False
    return path.is_file()


def main() -> None:
    files = sorted(path for path in ROOT.rglob("*") if include_file(path))
    required = {"backend/app/main.py", "backend/app/db/profile_repository.py",
                "backend/tests/fixtures/sample_candidate_skills.md", "frontend/package-lock.json",
                "extension/manifest.json"}
    missing = required - {path.relative_to(ROOT).as_posix() for path in files}
    if missing:
        raise ValueError(f"Incomplete release: {sorted(missing)}")
    with ZipFile(OUTPUT, "w", compression=ZIP_DEFLATED, compresslevel=8) as archive:
        for path in files:
            archive.write(path, path.relative_to(ROOT).as_posix())
    print(f"Wrote {OUTPUT} with {len(files)} source/config/test files")


if __name__ == "__main__":
    main()
