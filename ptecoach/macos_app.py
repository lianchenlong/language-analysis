"""A native development app host: Python runs inside the bundle's process."""
import ctypes
import json
import plistlib
import subprocess
import sys
import sysconfig
from pathlib import Path

BUNDLE_ID = "org.ptecoach.desktop"


def microphone_usage_declared():
    if sys.platform != "darwin":
        return True
    try:
        # Query the actual main bundle, not an arbitrary Info.plist on disk.
        objc = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
        objc.objc_getClass.restype = ctypes.c_void_p
        objc.objc_getClass.argtypes = [ctypes.c_char_p]
        objc.sel_registerName.restype = ctypes.c_void_p
        objc.sel_registerName.argtypes = [ctypes.c_char_p]
        send = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(("objc_msgSend", objc))
        send_arg = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(("objc_msgSend", objc))
        string = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_char_p)(("objc_msgSend", objc))
        bundle = send(objc.objc_getClass(b"NSBundle"), objc.sel_registerName(b"mainBundle"))
        key = string(objc.objc_getClass(b"NSString"), objc.sel_registerName(b"stringWithUTF8String:"),
                     b"NSMicrophoneUsageDescription")
        value = send_arg(bundle, objc.sel_registerName(b"objectForInfoDictionaryKey:"), key)
        return bool(value)
    except (OSError, AttributeError):
        return False


def python_library():
    candidates = [
        Path(sysconfig.get_config_var("LIBDIR") or "") / (sysconfig.get_config_var("LDLIBRARY") or ""),
        Path(sys.base_prefix) / "Python",
        Path(sys.base_prefix) / "lib" / "libpython3.12.dylib",
    ]
    return next((p.resolve() for p in candidates if p.is_file()
                 and (p.suffix == ".dylib" or p.name == "Python")), None)


def create_app(target=None, home=None, models=None):
    if sys.platform != "darwin":
        raise RuntimeError("mac-app is available on macOS only")
    target = Path(target or Path.home() / "Applications" / "PTECoach.app").expanduser().absolute()
    if target.suffix != ".app":
        raise ValueError("Target must end in .app")
    library = python_library()
    if library is None:
        raise RuntimeError("Cannot locate Python 3.12 shared library. Use a framework or shared-library Python build.")
    contents = target / "Contents"
    if (contents / "Info.plist").is_file():
        existing = plistlib.loads((contents / "Info.plist").read_bytes())
        if existing.get("CFBundleIdentifier") != BUNDLE_ID:
            raise ValueError("Refusing to overwrite a different application")
    resources = contents / "Resources"
    executable = contents / "MacOS" / "PTECoach"
    resources.mkdir(parents=True, exist_ok=True)
    executable.parent.mkdir(parents=True, exist_ok=True)
    from . import __version__
    info = {
        "CFBundleName": "PTECoach", "CFBundleDisplayName": "PTECoach",
        "CFBundleIdentifier": BUNDLE_ID, "CFBundleVersion": __version__,
        "CFBundleShortVersionString": __version__, "CFBundleExecutable": "PTECoach",
        "CFBundlePackageType": "APPL", "NSHighResolutionCapable": True,
        "NSMicrophoneUsageDescription": "Record English practice when you click Start recording.",
    }
    (contents / "Info.plist").write_bytes(plistlib.dumps(info))
    localized = {
        "en": "Record English practice when you click Start recording.",
        "zh-Hans": "仅在点击开始录音后采集英语练习音频。",
    }
    for code, description in localized.items():
        folder = resources / (code + ".lproj")
        folder.mkdir(exist_ok=True)
        (folder / "InfoPlist.strings").write_text(
            '"NSMicrophoneUsageDescription" = ' + json.dumps(description, ensure_ascii=False) + ";\n", "utf8")
    # Retain the venv interpreter for workers. Do not change a shared Python install.
    paths = [p for p in sys.path if p and Path(p).is_dir()]
    bootstrap = (
        "import sys, site\n"
        f"sys.executable = {sys.executable!r}\n"
        f"sys.prefix = {sys.prefix!r}\n"
        f"sys.exec_prefix = {sys.exec_prefix!r}\n"
        f"sys.path[:0] = {paths!r}\n"
        f"site.addsitedir({sysconfig.get_path('purelib')!r})\n"
        f"sys.argv = {['ptecoach', 'gui'] + (['--home', str(home)] if home else []) + (['--models', str(models)] if models else [])!r}\n"
        "from ptecoach.cli import main\n"
        "raise SystemExit(main())\n"
    )
    (resources / "bootstrap.py").write_text(bootstrap, "utf8")
    # A shell exec loses the host identity. Load libpython in this Mach-O process.
    source = r'''
#import <Cocoa/Cocoa.h>
#include <dlfcn.h>
#include <stdio.h>
#include <wchar.h>
int main(int argc, char **argv) {
    @autoreleasepool {
        void *lib = dlopen(PYLIB, RTLD_NOW | RTLD_GLOBAL);
        if (!lib) { NSLog(@"PTECoach: %s", dlerror()); return 1; }
        wchar_t *(*decode)(const char *, size_t *) = dlsym(lib, "Py_DecodeLocale");
        void (*sethome)(const wchar_t *) = dlsym(lib, "Py_SetPythonHome");
        void (*setprogram)(const wchar_t *) = dlsym(lib, "Py_SetProgramName");
        void (*initialize)(void) = dlsym(lib, "Py_Initialize");
        int (*run)(FILE *, const char *, int, void *) = dlsym(lib, "PyRun_SimpleFileExFlags");
        if (!decode || !sethome || !setprogram || !initialize || !run) return 2;
        sethome(decode(PYHOME, NULL));
        setprogram(decode(PYEXE, NULL));
        initialize();
        NSString *path = [[NSBundle mainBundle] pathForResource:@"bootstrap" ofType:@"py"];
        FILE *script = fopen([path fileSystemRepresentation], "r");
        if (!script) return 3;
        return run(script, [path fileSystemRepresentation], 1, NULL) == 0 ? 0 : 4;
    }
}
'''
    definitions = "\n".join("#define " + k + " " + json.dumps(str(v))
                            for k, v in {"PYLIB": library, "PYHOME": sys.base_prefix, "PYEXE": sys.executable}.items())
    native = resources / "launcher.m"
    native.write_text(definitions + "\n" + source, "utf8")
    try:
        subprocess.run(["xcrun", "clang", "-fobjc-arc", "-framework", "Cocoa",
                        str(native), "-o", str(executable)], check=True, capture_output=True, text=True)
        subprocess.run(["codesign", "--force", "--sign", "-", "--identifier", BUNDLE_ID, str(target)],
                       check=True, capture_output=True, text=True)
    except (OSError, subprocess.CalledProcessError) as error:
        detail = getattr(error, "stderr", None) or str(error)
        raise RuntimeError("Cannot build Mac launcher. Install Xcode Command Line Tools (xcode-select --install).\n" + detail) from error
    return target
