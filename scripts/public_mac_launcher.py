"""Create a local development app shell with a microphone usage description."""
import os
import plistlib
import shlex
import sys
from pathlib import Path


def main():
    if sys.platform != "darwin":
        raise SystemExit("Run this helper on macOS using the project's Python environment")
    target = Path.home() / "Applications" / "PTECoach Development.app"
    contents = target / "Contents"
    executable = contents / "MacOS" / "PTECoach"
    executable.parent.mkdir(parents=True, exist_ok=True)
    info = {
        "CFBundleName": "PTECoach Development",
        "CFBundleIdentifier": "org.ptecoach.development",
        "CFBundleVersion": "0.13.0",
        "CFBundleExecutable": "PTECoach",
        "CFBundlePackageType": "APPL",
        "NSMicrophoneUsageDescription": "Record English speech only when you click Start / 仅在点击开始时录制英语练习。",
        "NSHighResolutionCapable": True,
    }
    with (contents / "Info.plist").open("wb") as stream:
        plistlib.dump(info, stream)
    executable.write_text("#!/bin/sh\nexec " + shlex.quote(sys.executable) + " -m ptecoach gui\n", "utf8")
    executable.chmod(0o755)
    print(target)
    print("Development shell only. Microphone attribution must be verified on your Mac.")


if __name__ == "__main__":
    main()
