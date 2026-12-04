"""Create a public synthetic speech example from new, original text."""
import argparse
import shutil
from pathlib import Path

from ptecoach import AnalysisConfig
from ptecoach.paths import configuration

TEXT = (
    "We are developing clear speech through patient daily practice. "
    "Young children enjoy music and learn new words together. "
    "They listen carefully and then repeat each short phrase with natural rhythm."
)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--home", type=Path, required=True)
    args = parser.parse_args()
    with configuration(AnalysisConfig(args.home)):
        from ptecoach.neural_voice import synthesize
        path, metadata = synthesize(TEXT)
        target = args.home / "example.wav"
        shutil.copy2(path, target)
        target.with_suffix(".txt").write_text(TEXT, "utf8")
        print(target)
