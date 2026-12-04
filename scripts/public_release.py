"""Build and audit local public artifacts, with an explicit source allowlist."""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def audit(name, data):
    path = Path(name)
    forbidden = {"PROJECT_RECORD.md", ".env", "history.sqlite3", "lexicon.sqlite3"}
    if path.name in forbidden or any(part in ("tmp", "output", ".venv", "__pycache__") for part in path.parts):
        raise ValueError("Private/generated file in release: " + name)
    if len(data) > 5 * 1024 * 1024:
        raise ValueError("Unexpected large file in release: " + name)
    if re.search(rb"[A-Z]:[\\/](?:Users|[^\x00-\x7f])", data):
        raise ValueError("Local identity/path in release: " + name)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=ROOT / "output" / "opensource-0.14.0")
    args = parser.parse_args()
    output = args.output.resolve()
    release_root = (ROOT / "output").resolve()
    if output == release_root or not output.is_relative_to(release_root):
        parser.error("Output must be a dedicated directory under output/")
    output.mkdir(parents=True, exist_ok=True)
    subprocess.run([sys.executable, "-m", "build", "--no-isolation", "--outdir", str(output)],
                   cwd=ROOT, check=True)
    manifest = {}
    for artifact in output.iterdir():
        if artifact.suffix == ".whl":
            with zipfile.ZipFile(artifact) as archive:
                for name in archive.namelist():
                    audit(name, archive.read(name))
        elif artifact.name.endswith(".tar.gz"):
            with tarfile.open(artifact) as archive:
                for member in archive.getmembers():
                    if member.isfile():
                        audit(member.name, archive.extractfile(member).read())
            export = output / "source"
            # This is our regenerated artifact, never the working checkout.
            if export.exists():
                resolved = export.resolve()
                if resolved.parent != output or not resolved.is_relative_to(release_root):
                    raise ValueError("Unsafe generated-source cleanup path")
                shutil.rmtree(resolved)
            export.mkdir(exist_ok=True)
            with tarfile.open(artifact) as archive:
                for member in archive.getmembers():
                    if member.isfile():
                        relative = Path(*Path(member.name).parts[1:])
                        destination = export / relative
                        if not destination.resolve().is_relative_to(export):
                            raise ValueError("Invalid release member")
                        destination.parent.mkdir(parents=True, exist_ok=True)
                        destination.write_bytes(archive.extractfile(member).read())
        else:
            continue
        manifest[artifact.name] = {"sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
                                   "bytes": artifact.stat().st_size}
    (output / "SHA256.json").write_text(json.dumps(manifest, indent=2), "utf8")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
