"""Build a Linux release without user files, local databases or credentials."""

import hashlib
import io
import shutil
import subprocess
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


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
    tracked = subprocess.check_output(
        ["git", "ls-files", "-z", "--", "server/*.py", "server/schema.sql", "server/examples/*"],
        cwd=ROOT,
    )
    sources = [Path(p.decode("utf-8")) for p in tracked.split(b"\0") if p]
    if Path("server/main.py") not in sources:
        raise SystemExit("The project must be built inside its Git checkout.")
    for src in sources:
        if src.parent == Path("server/examples") and src.suffix not in {
            ".docx",
            ".pptx",
            ".xlsx",
            ".pdf",
        }:
            raise SystemExit(f"Unexpected example format: {src}")
    public = [Path("dist") / name for name in ("index.html", "book.svg", "study-cat-v1.webp")]
    assets = sorted((ROOT / "dist/assets").glob("index-*"))
    if {p.suffix for p in assets} != {".css", ".js"}:
        raise SystemExit("Expected built CSS and JavaScript.")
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
