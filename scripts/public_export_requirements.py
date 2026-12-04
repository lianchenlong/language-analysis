"""Export the uv lock without exposing PyTorch's index to unrelated packages."""
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    subprocess.run([sys.executable, "-m", "uv", "export", "--locked", "--all-extras",
                    "--no-emit-project", "--no-hashes", "--output-file",
                    "requirements-lock.txt"], cwd=ROOT, check=True,
                   stdout=subprocess.DEVNULL)
    lock = tomllib.loads((ROOT / "uv.lock").read_text("utf8"))
    torch = next(p for p in lock["package"] if p["name"] == "torch" and p["version"].endswith("+cpu"))
    wheel = next(w for w in torch["wheels"] if w["url"].endswith("cp312-cp312-win_amd64.whl"))
    path = ROOT / "requirements-lock.txt"
    text = path.read_text("utf8")
    text = text.replace("torch==2.9.1+cpu ;", f"torch @ {wheel['url']}#{wheel['hash'].replace(':', '=')} ;")
    path.write_text(text, "utf8")


if __name__ == "__main__":
    main()
