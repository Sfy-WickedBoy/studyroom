"""Build a Linux release without user files, local databases or credentials."""

import hashlib
import io
import shutil
import subprocess
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]

# Bundle all runtime modules even for a local build before the first commit.
# A wildcard over untracked server files could also collect private scripts.
MODULES = [
    "__init__",
    "accounts",
    "api",
    "balance",
    "calendar_tools",
    "classify",
    "db",
    "downloads",
    "extract",
    "launch",
    "legacy",
    "library",
    "main",
    "outline",
    "planner",
    "reviews",
    "search",
    "sources",
    "subjects",
    "tutor",
]
SCHEMAS = ("schema.sql", "balance.sql", "sources.sql", "reviews.sql")


def include(archive, name, data):
    item = tarfile.TarInfo(name)
    item.size = len(data)
    item.mode = 0o644
    archive.addfile(item, io.BytesIO(data))


def build():
    npm = shutil.which("npm.cmd") or shutil.which("npm")
    if not npm:
        raise SystemExit("Install npm before building the app.")
    subprocess.run([npm, "run", "build"], cwd=ROOT, check=True)
    requirements = subprocess.check_output(
        ["uv", "export", "--frozen", "--no-dev", "--no-emit-project", "--no-header"],
        cwd=ROOT,
    ).replace(b"\r\n", b"\n")
    sources = [Path("server") / (name + ".py") for name in MODULES]
    sources.extend(Path("server") / name for name in SCHEMAS)
    tracked = subprocess.check_output(
        ["git", "ls-files", "-z", "--", "server/examples/*"], cwd=ROOT
    )
    examples = [Path(p.decode("utf-8")) for p in tracked.split(b"\0") if p]
    if not examples:
        raise SystemExit("Missing versioned example files.")
    for src in examples:
        if src.parent != Path("server/examples") or src.suffix not in {
            ".docx",
            ".pptx",
            ".xlsx",
            ".pdf",
        }:
            raise SystemExit(f"Unexpected example file: {src}")
    sources.extend(examples)
    public = [Path("dist") / name for name in ("index.html", "book.svg", "study-cat-v1.webp")]
    assets = sorted((ROOT / "dist/assets").glob("*"))
    if {p.suffix for p in assets} != {".css", ".js", ".mjs"}:
        raise SystemExit("Expected built CSS, JavaScript and the PDF worker.")
    assets.extend(p for p in sorted((ROOT / "dist/pdfjs").rglob("*")) if p.is_file())
    if not any(p.suffix == ".bcmap" for p in assets):
        raise SystemExit("Missing local PDF character maps.")
    release = ROOT / "tmp/release"
    release.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=release) as temp:
        bundle = Path(temp) / "studyroom.tar.gz"
        with tarfile.open(bundle, "w:gz") as archive:
            for rel in sources + public + [p.relative_to(ROOT) for p in assets]:
                file = ROOT / rel
                if file.resolve() != file or not file.is_file():
                    raise SystemExit(f"Expected a regular project file: {rel}")
                include(archive, rel.as_posix(), file.read_bytes())
            include(archive, "requirements.txt", requirements)
            include(archive, "studyroom.service", (ROOT / "deploy/studyroom.service").read_bytes())
        checksum = hashlib.sha256(bundle.read_bytes()).hexdigest()
        output = release / f"studyroom-{checksum[:12]}.tar.gz"
        bundle.replace(output)
    print(f"{checksum}  {output.name}")
    print("requirements SHA256", hashlib.sha256(requirements).hexdigest())


if __name__ == "__main__":
    build()
