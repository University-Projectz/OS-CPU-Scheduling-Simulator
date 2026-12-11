"""Runs the C++ process generator (process_generator/process_generator.cpp) and reads its output.

Steps:
  1. Write the parameters to build/data/input.txt (format from the project PDF).
  2. Compile the .cpp with g++ into build/process_generator.exe (only when the .cpp changed).
  3. Run the exe, typing the full path of input.txt where it asks for it (cin).
  4. Read build/data/processes_output.txt that the exe writes.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from algorithms import Process

if getattr(sys, "frozen", False):
    # packaged .exe: process_generator/ and build/ sit next to OS_Scheduler.exe
    PROJECT_DIR = Path(sys.executable).resolve().parent
else:
    # source: this file is in scheduler_app/, one level below the project folder
    PROJECT_DIR = Path(__file__).resolve().parent.parent
CPP_FILE = PROJECT_DIR / "process_generator" / "process_generator.cpp"
BUILD_DIR = PROJECT_DIR / "build"
EXE_FILE = BUILD_DIR / "process_generator.exe"
DATA_DIR = BUILD_DIR / "data"           # input/output of the latest run
INPUT_FILE = DATA_DIR / "input.txt"
OUTPUT_FILE = DATA_DIR / "processes_output.txt"   # name the C++ code writes

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class GeneratorError(Exception):
    pass


@dataclass
class GeneratorParams:
    count: int
    arrival_mean: float
    arrival_std: float
    burst_mean: float
    burst_std: float
    priority_lambda: float

    def validate(self) -> None:
        if self.count <= 0:
            raise ValueError("Number of processes must be greater than 0.")
        if self.count > 5000:
            raise ValueError("Number of processes must be 5000 or fewer.")
        if self.arrival_std <= 0 or self.burst_std <= 0:
            raise ValueError("Standard deviations must be greater than 0.")
        if self.priority_lambda <= 0:
            raise ValueError("Lambda must be greater than 0.")

    def to_text(self) -> str:
        return (f"{self.count}\n"
                f"{self.arrival_mean:g} {self.arrival_std:g}\n"
                f"{self.burst_mean:g} {self.burst_std:g}\n"
                f"{self.priority_lambda:g}\n")


@dataclass
class GeneratorRun:
    processes: list[Process]
    log: str                # what the C++ program printed
    compiled: bool          # True if the .cpp was (re)compiled for this run


# ---------------------------------------------------------------- files

def read_input_file(path: Path) -> GeneratorParams:
    """Read an input file in the PDF format (count / mean std / mean std / lambda)."""
    lines = [ln.split() for ln in path.read_text(encoding="utf-8-sig").splitlines() if ln.strip()]
    try:
        params = GeneratorParams(
            count=int(float(lines[0][0])),
            arrival_mean=float(lines[1][0]), arrival_std=float(lines[1][1]),
            burst_mean=float(lines[2][0]), burst_std=float(lines[2][1]),
            priority_lambda=float(lines[3][0]),
        )
    except (IndexError, ValueError):
        raise GeneratorError(f"{path.name} is not in the input format:\n"
                             "line 1: number of processes\n"
                             "line 2: arrival mean and std\n"
                             "line 3: burst mean and std\n"
                             "line 4: lambda for priority") from None
    return params


def read_process_file(path: Path) -> list[Process]:
    """Read a generator output file: count, then 'pid arrival burst priority' per line."""
    lines = [ln.split() for ln in path.read_text(encoding="utf-8-sig").splitlines() if ln.strip()]
    if not lines:
        raise GeneratorError(f"{path.name} is empty.")
    try:
        count = int(float(lines[0][0]))
        processes = []
        for parts in lines[1:count + 1]:
            pid, arrival, burst, priority = parts[:4]
            processes.append(Process(int(float(pid)), float(arrival), float(burst),
                                     int(float(priority))))
    except (IndexError, ValueError):
        raise GeneratorError(f"{path.name} is not in the process format:\n"
                             "line 1: number of processes\n"
                             "then one line per process: id arrival burst priority") from None
    if len(processes) != count:
        raise GeneratorError(f"{path.name} says {count} processes but has {len(processes)}.")
    if any(p.burst <= 0 for p in processes):
        raise GeneratorError(f"{path.name} has a process with burst time 0 or less.")
    if any(p.arrival < 0 for p in processes):
        raise GeneratorError(f"{path.name} has a process with a negative arrival time.")
    if len({p.pid for p in processes}) != len(processes):
        raise GeneratorError(f"{path.name} has two processes with the same ID.")
    return processes


# ---------------------------------------------------------------- compile & run

def find_gpp() -> str | None:
    """Path of g++ on PATH, or None if it is not installed."""
    return shutil.which("g++")


def ensure_executable() -> bool:
    """Compile the C++ generator if needed. Returns True if it was compiled now."""
    needs_build = CPP_FILE.exists() and (
        not EXE_FILE.exists() or CPP_FILE.stat().st_mtime > EXE_FILE.stat().st_mtime)
    if not needs_build:
        if EXE_FILE.exists():
            return False
        raise GeneratorError(f"Cannot find the process generator.\nLooked for:\n{CPP_FILE}\n{EXE_FILE}")

    gpp = find_gpp()
    if gpp is None:
        if EXE_FILE.exists():
            return False        # use the old build rather than fail
        raise GeneratorError("g++ was not found, so the C++ process generator cannot be compiled.\n"
                             "Add MinGW's bin folder to PATH and restart the app.")

    EXE_FILE.parent.mkdir(parents=True, exist_ok=True)
    # -static: the exe does not need MinGW's DLLs, so it runs on any Windows PC
    cmd = [gpp, "-O2", "-static", "-o", str(EXE_FILE), str(CPP_FILE)]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=120, creationflags=NO_WINDOW)
    if proc.returncode != 0:
        raise GeneratorError("Compiling the C++ process generator failed:\n\n" +
                             (proc.stderr or proc.stdout).strip())
    return True


def run_generator(params: GeneratorParams) -> GeneratorRun:
    params.validate()
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    INPUT_FILE.write_text(params.to_text(), encoding="utf-8")
    OUTPUT_FILE.unlink(missing_ok=True)       # never read an old result by mistake

    compiled = ensure_executable()
    try:
        proc = subprocess.run([str(EXE_FILE)], input=f"{INPUT_FILE}\n", cwd=DATA_DIR,
                              capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=60, creationflags=NO_WINDOW)
    except subprocess.TimeoutExpired:
        raise GeneratorError("The C++ process generator did not finish within 60 seconds.") from None

    # show the path relative to the project, so the log never contains the user's folders
    shown_path = INPUT_FILE.relative_to(PROJECT_DIR)
    log = proc.stdout.replace("Enter full path: ", f"Enter full path: {shown_path}\n").strip()
    if proc.returncode != 0 or not OUTPUT_FILE.exists():
        raise GeneratorError("The C++ process generator did not write its output file.\n\n"
                             f"It printed:\n{log or '(nothing)'}\n{proc.stderr.strip()}")
    return GeneratorRun(read_process_file(OUTPUT_FILE), log, compiled)
