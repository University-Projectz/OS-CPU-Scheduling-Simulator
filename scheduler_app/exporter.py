"""Saves one run (processes + results of the four algorithms) to a folder:

    <folder>/
        input.txt        generator input (only when the processes came from the generator)
        output.txt       the processes: count, then "pid arrival burst priority" per line
        results.txt      tables, averages and analysis, readable as plain text
        results.csv      one row per algorithm and process, for Excel
        charts/          PNG charts for the report
"""
from __future__ import annotations

import csv
import shutil
from datetime import datetime
from pathlib import Path

from matplotlib.figure import Figure

import algorithms as alg
import charts

ALGO_KEYS = ["FCFS", "HPF", "RR", "SRTF"]


def _save(fig: Figure, path: Path) -> None:
    fig.savefig(path, dpi=200, facecolor=charts.SURFACE)


def save_charts(folder: Path, processes: list[alg.Process],
                results: dict[str, alg.ScheduleResult]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    n = len(processes)

    fig = Figure(figsize=(7, 8))
    charts.draw_distributions(fig, processes)
    _save(fig, folder / "01_processes_distributions.png")

    for i, key in enumerate(ALGO_KEYS, start=2):
        fig = Figure(figsize=(13, min(3 + 0.32 * n, 16)))
        charts.draw_gantt(fig, results[key])
        _save(fig, folder / f"0{i}_gantt_{key.lower()}.png")

    fig = Figure(figsize=(9, 5))
    charts.draw_comparison(fig, results)
    _save(fig, folder / "06_comparison_averages.png")

    fig = Figure(figsize=(13, 4.5))
    charts.draw_all_timelines(fig, results, charts.process_colors(processes))
    _save(fig, folder / "07_comparison_timelines.png")


def write_process_file(path: Path, processes: list[alg.Process]) -> None:
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"{len(processes)}\n")
        for p in sorted(processes, key=lambda p: p.pid):
            f.write(f"{p.pid} {p.arrival:g} {p.burst:g} {p.priority}\n")


def results_text(processes: list[alg.Process], results: dict[str, alg.ScheduleResult],
                 quantum: float, source: str, title: str = "OS Scheduler results") -> str:
    lines = [f"{title} — {datetime.now():%Y-%m-%d %H:%M}",
             f"{len(processes)} processes · {source} · Round Robin quantum = {quantum:g}", ""]

    lines += ["Summary", "-------",
              f"{'Algorithm':<12} {'Avg waiting':>12} {'Avg turnaround':>15} {'Avg response':>13} "
              f"{'CPU util.':>10} {'Switches':>9}"]
    tied = alg.tied_best(results)
    for key in ALGO_KEYS:
        r = results[key]
        mark = ("  ← best" if len(tied) == 1 else "  ← tie") if key in tied else ""
        lines.append(f"{key:<12} {r.avg_waiting:>12.2f} {r.avg_turnaround:>15.2f} "
                     f"{r.avg_response:>13.2f} {r.utilization:>9.1f}% {r.context_switches:>9}{mark}")
    lines.append("")

    for key in ALGO_KEYS:
        r = results[key]
        lines += [r.name, "-" * len(r.name),
                  f"{'PID':>4} {'Arrival':>9} {'Burst':>9} {'Prio':>5} {'Start':>9} "
                  f"{'Finish':>9} {'Waiting':>9} {'Turnar.':>9} {'Response':>9}"]
        for x in r.rows:
            p = x.process
            lines.append(f"{p.pid:>4} {p.arrival:>9.2f} {p.burst:>9.2f} {p.priority:>5} "
                         f"{x.start:>9.2f} {x.completion:>9.2f} {x.waiting:>9.2f} "
                         f"{x.turnaround:>9.2f} {x.response:>9.2f}")
        lines += [f"Average waiting time:    {r.avg_waiting:.2f}",
                  f"Average turnaround time: {r.avg_turnaround:.2f}",
                  f"Average response time:   {r.avg_response:.2f}",
                  f"CPU utilization:         {r.utilization:.1f}%",
                  f"Context switches:        {r.context_switches}",
                  "Gantt: " + " | ".join(
                      f"{'idle' if s.pid is None else 'P' + str(s.pid)} {s.start:.2f}-{s.end:.2f}"
                      for s in r.segments), ""]

    lines += ["Analysis", "--------"] + ["- " + s for s in alg.analyze(results, quantum)]
    return "\n".join(lines) + "\n"


def write_csv(path: Path, results: dict[str, alg.ScheduleResult]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Algorithm", "PID", "Arrival", "Burst", "Priority", "Start",
                    "Completion", "Waiting", "Turnaround", "Response"])
        for key in ALGO_KEYS:
            for x in results[key].rows:
                p = x.process
                w.writerow([key, p.pid, p.arrival, p.burst, p.priority, round(x.start, 4),
                            round(x.completion, 4), round(x.waiting, 4),
                            round(x.turnaround, 4), round(x.response, 4)])


def export_run(folder: Path, processes: list[alg.Process], results: dict[str, alg.ScheduleResult],
               quantum: float, source: str, input_file: Path | None = None,
               output_file: Path | None = None, title: str = "OS Scheduler results") -> None:
    folder.mkdir(parents=True, exist_ok=True)
    if input_file is not None and input_file.exists():
        shutil.copy2(input_file, folder / "input.txt")
    if output_file is not None and output_file.exists():
        shutil.copy2(output_file, folder / "output.txt")
    else:
        write_process_file(folder / "output.txt", processes)
    (folder / "results.txt").write_text(results_text(processes, results, quantum, source, title),
                                        encoding="utf-8")
    write_csv(folder / "results.csv", results)
    save_charts(folder / "charts", processes, results)
