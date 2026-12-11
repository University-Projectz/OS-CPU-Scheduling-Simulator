"""Builds the Windows executable (project deliverable 3) into release/OS_Scheduler/.

    python scheduler_app/build_exe.py

Result:
    release/OS_Scheduler/
        OS_Scheduler.exe                      ← double-click to run (no Python needed)
        _internal/                            Python and libraries used by the exe
        process_generator/process_generator.cpp
        build/process_generator.exe           C++ generator, compiled with -static

The compiled C++ generator is shipped next to the app, so it also runs on PCs without g++.
If g++ is installed and the .cpp is edited, the app recompiles it as usual.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import generator as gen

NAME = "OS_Scheduler"
APP_DIR = Path(__file__).resolve().parent
RELEASE_DIR = gen.PROJECT_DIR / "release"
TARGET = RELEASE_DIR / NAME


def main() -> None:
    # 1) make sure the C++ generator exe is up to date
    gen.ensure_executable()

    # 2) package the Python app
    with tempfile.TemporaryDirectory() as tmp:
        cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed",
               "--onedir", "--name", NAME, "--collect-all", "customtkinter",
               "--distpath", str(RELEASE_DIR), "--workpath", str(Path(tmp) / "work"),
               "--specpath", tmp, str(APP_DIR / "app.py")]
        print("Running PyInstaller…")
        subprocess.run(cmd, check=True)

    # 3) ship the C++ source and the compiled generator next to the exe
    (TARGET / "process_generator").mkdir(exist_ok=True)
    (TARGET / "build").mkdir(exist_ok=True)
    shutil.copy2(gen.CPP_FILE, TARGET / "process_generator" / gen.CPP_FILE.name)
    shutil.copy2(gen.EXE_FILE, TARGET / "build" / gen.EXE_FILE.name)   # copy2 keeps the newer time

    print(f"\nDone: {TARGET / (NAME + '.exe')}")


if __name__ == "__main__":
    main()
