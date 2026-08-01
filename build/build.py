"""Cross-platform PyInstaller build for KANON (Windows .exe / macOS .app).

Mirrors build/build.ps1, which stays as the local Windows convenience script.
This one is what CI runs on both platforms, and what you run on a Mac.

    python build/build.py [--console] [--skip-test]

Produces build/dist/KANON/ on Windows and build/dist/KANON.app on macOS, then
runs the built binary with --selftest. That self-test is the check that
matters: a windowed build has no console, so a numpy/scipy/soundfile/
matplotlib DLL missing from the bundle would otherwise show up only as a
window that never appears.
"""

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "build"
DIST = BUILD / "dist"
WORK = BUILD / "work"
APP_NAME = "KANON"
ENTRY = ROOT / "app" / "main.py"

IS_MAC = sys.platform == "darwin"
IS_WIN = os.name == "nt"

# Modules this app never imports. Most are here because PyInstaller's static
# analysis follows optional "try: import <big thing>" branches inside numpy,
# scipy and fontTools: with whatever else happens to be installed on the build
# machine, an unfiltered build came out at 619 MB, most of it torch and pyarrow
# that are never touched at runtime. The self-test proves the list is safe.
NEVER_IMPORTED = [
    "librosa", "numba", "llvmlite",
    "torch", "torchvision", "torchaudio", "torchgen",
    "pyarrow", "pandas", "sklearn", "scikit_learn", "statsmodels", "seaborn",
    "tensorflow", "jax", "jaxlib", "cupy", "dask", "sympy", "h5py",
    "PyQt5", "PyQt6", "PySide2", "PySide6", "wx", "gtk",
    "IPython", "ipykernel", "jupyter", "notebook", "nbconvert",
    "pytest", "sphinx", "docutils", "setuptools_scm",
]


def run(args, **kw):
    print("  $", " ".join(str(a) for a in args), flush=True)
    return subprocess.run([str(a) for a in args], **kw).returncode


def installed(module: str) -> bool:
    return run([sys.executable, "-c", f"import {module}"],
               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) == 0


def check_prerequisites():
    for module in ("numpy", "scipy", "soundfile", "pyloudnorm",
                   "matplotlib", "customtkinter"):
        if not installed(module):
            sys.exit(f"missing dependency: {module}")

    if run([sys.executable, "-c", "import PyInstaller"],
           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) != 0:
        print("  installing pyinstaller...", flush=True)
        if run([sys.executable, "-m", "pip", "install", "pyinstaller"]) != 0:
            sys.exit("could not install pyinstaller")

    # librosa must not be a dependency: numba + llvmlite would add well over
    # 100 MB. If it is ever imported, fail loudly rather than ship it.
    for folder in ("core", "report", "app"):
        for path in (ROOT / folder).glob("*.py"):
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.strip().startswith(("import librosa", "from librosa")):
                    sys.exit(f"librosa imported in {path}; not a dependency")


def build(console: bool, with_dnd: bool):
    args = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean",
        "--onedir",
        "--console" if console else "--windowed",
        "--name", APP_NAME,
        "--distpath", DIST,
        "--workpath", WORK,
        "--specpath", BUILD,
        "--paths", ROOT,
        # customtkinter ships themes/assets as data files; without this the
        # build starts and then dies looking for dark-blue.json.
        "--collect-data", "customtkinter",
        "--hidden-import", "soundfile",
        "--hidden-import", "pyloudnorm",
        "--hidden-import", "scipy.signal",
        # savefig(format="svg") loads this backend at runtime, so PyInstaller's
        # static analysis never sees it and leaves it out of the bundle. The
        # packaged app then dies the moment it writes an album page - which is
        # exactly what the --selftest below caught.
        "--hidden-import", "matplotlib.backends.backend_svg",
    ]
    if with_dnd:
        # Drag-and-drop is optional, so this is only added when tkinterdnd2 is
        # installed. collect-all rather than collect-data: each platform
        # folder holds a loadable .dll/.dylib beside its .tcl files, and
        # collect-data skips shared libraries by design. tkinterdnd2 looks for
        # them relative to its own __file__, which is where these land.
        args += ["--collect-all", "tkinterdnd2"]
    if IS_MAC:
        args += ["--osx-bundle-identifier", "audio.kanon.suite"]
    for module in NEVER_IMPORTED:
        args += ["--exclude-module", module]
    args.append(ENTRY)

    if run(args) != 0:
        sys.exit("pyinstaller failed")


def built_binary() -> Path:
    """Path to the executable inside the bundle, per platform."""
    if IS_MAC:
        return DIST / f"{APP_NAME}.app" / "Contents" / "MacOS" / APP_NAME
    return DIST / APP_NAME / (f"{APP_NAME}.exe" if IS_WIN else APP_NAME)


def bundle_root() -> Path:
    """The thing a user copies: the .app on macOS, the folder on Windows."""
    return (DIST / f"{APP_NAME}.app") if IS_MAC else (DIST / APP_NAME)


def folder_size_mb(path: Path) -> float:
    total = sum(f.stat().st_size for f in path.rglob("*") if f.is_file())
    return round(total / (1024 * 1024), 1)


def smoke_test(with_dnd: bool):
    binary = built_binary()
    if not binary.exists():
        sys.exit(f"expected {binary} to exist")

    test_dir = BUILD / "smoketest"
    if test_dir.exists():
        shutil.rmtree(test_dir)
    test_dir.mkdir(parents=True)

    print("  running the built binary with --selftest...", flush=True)
    run([binary, "--selftest", test_dir])

    result = test_dir / "selftest.txt"
    if not result.exists():
        sys.exit("the build produced no selftest.txt - "
                 "rebuild with --console to see the traceback")
    text = result.read_text(encoding="utf-8")
    if not text.startswith("ok"):
        print(text)
        sys.exit("self-test failed inside the built binary")

    for name in ("selftest__report.html", "selftest__album.html"):
        page = test_dir / name
        if not page.exists():
            sys.exit(f"expected {page}")
        if page.stat().st_size < 20000:
            sys.exit(f"{page} looks too small to hold its plots")

    # tkinterdnd2 finds its Tcl library beside its own __file__, so collecting
    # the Python module without that folder gives a build where every drop is
    # silently ignored. The self-test reports what actually shipped.
    dragdrop = next((line for line in text.splitlines()
                     if line.startswith("dragdrop ")), "dragdrop (not reported)")
    if with_dnd and not dragdrop.startswith("dragdrop tkinterdnd2 + tkdnd"):
        sys.exit(f"tkinterdnd2 went into the build but its tkdnd library did "
                 f"not: {dragdrop}")

    print("  self-test passed:")
    for line in text.strip().splitlines():
        print(f"    {line}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--console", action="store_true",
                    help="attach a console window (to see tracebacks live)")
    ap.add_argument("--skip-test", action="store_true")
    args = ap.parse_args()

    print(f"KANON build  ({sys.platform}, python {sys.version.split()[0]})")
    print(f"  root:  {ROOT}")
    print(f"  entry: {ENTRY}")

    check_prerequisites()
    with_dnd = installed("tkinterdnd2")
    print(f"  drag-and-drop: "
          f"{'tkinterdnd2 found' if with_dnd else 'no tkinterdnd2, leaving it out'}")
    build(args.console, with_dnd)

    root = bundle_root()
    print(f"  built: {root}  ({folder_size_mb(root)} MB)")

    if args.skip_test:
        print("  smoke test skipped")
        return
    smoke_test(with_dnd)


if __name__ == "__main__":
    main()
