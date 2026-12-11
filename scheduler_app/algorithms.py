"""CPU scheduling algorithms: FCFS, HPF (non-preemptive), Round Robin, SRTF (preemptive).

Assumptions (from the project PDF):
  * Ties are broken by process order (lower PID first).
  * The greatest priority number is the highest priority.
  * No process waits for I/O.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass

EPS = 1e-9


@dataclass(frozen=True)
class Process:
    pid: int
    arrival: float
    burst: float
    priority: int


@dataclass
class Segment:
    """A slice of the CPU timeline. pid is None while the CPU is idle."""
    pid: int | None
    start: float
    end: float


@dataclass
class ProcessResult:
    process: Process
    start: float        # first time the process got the CPU
    completion: float

    @property
    def turnaround(self) -> float:
        return self.completion - self.process.arrival

    @property
    def waiting(self) -> float:
        return self.turnaround - self.process.burst

    @property
    def response(self) -> float:
        return self.start - self.process.arrival


@dataclass
class ScheduleResult:
    key: str            # short id, e.g. "FCFS"
    name: str           # full name for titles
    segments: list[Segment]
    rows: list[ProcessResult]   # sorted by PID

    def _avg(self, attr: str) -> float:
        return sum(getattr(r, attr) for r in self.rows) / len(self.rows)

    @property
    def avg_waiting(self) -> float:
        return self._avg("waiting")

    @property
    def avg_turnaround(self) -> float:
        return self._avg("turnaround")

    @property
    def avg_response(self) -> float:
        return self._avg("response")

    @property
    def finish_time(self) -> float:
        return max(r.completion for r in self.rows)

    @property
    def first_arrival(self) -> float:
        return min(r.process.arrival for r in self.rows)

    @property
    def utilization(self) -> float:
        """Percent of time the CPU was busy, from the first arrival to the last completion."""
        span = self.finish_time - self.first_arrival
        busy = sum(r.process.burst for r in self.rows)
        return 100.0 if span <= EPS else 100.0 * busy / span

    @property
    def throughput(self) -> float:
        """Processes completed per time unit."""
        span = self.finish_time - self.first_arrival
        return 0.0 if span <= EPS else len(self.rows) / span

    @property
    def context_switches(self) -> int:
        """Times the CPU moved from one process to a different one."""
        busy = [s for s in self.segments if s.pid is not None]
        return max(0, len(busy) - 1)


# ---------------------------------------------------------------- helpers

def _add_segment(segments: list[Segment], pid: int | None, start: float, end: float) -> None:
    if end - start <= EPS:
        return
    if segments and segments[-1].pid == pid and abs(segments[-1].end - start) <= EPS:
        segments[-1].end = end          # same process keeps running: merge
    else:
        segments.append(Segment(pid, start, end))


def _by_arrival(processes: list[Process]) -> list[Process]:
    return sorted(processes, key=lambda p: (p.arrival, p.pid))


def _build(key: str, name: str, processes: list[Process], segments: list[Segment],
           first_start: dict[int, float], completion: dict[int, float]) -> ScheduleResult:
    rows = [ProcessResult(p, first_start[p.pid], completion[p.pid])
            for p in sorted(processes, key=lambda p: p.pid)]
    return ScheduleResult(key, name, segments, rows)


# ---------------------------------------------------------------- algorithms

def fcfs(processes: list[Process]) -> ScheduleResult:
    """First Come First Serve: run in arrival order, ties by PID."""
    t = 0.0
    segments: list[Segment] = []
    first_start: dict[int, float] = {}
    completion: dict[int, float] = {}
    for p in _by_arrival(processes):
        if t < p.arrival:
            _add_segment(segments, None, t, p.arrival)
            t = p.arrival
        first_start[p.pid] = t
        _add_segment(segments, p.pid, t, t + p.burst)
        t += p.burst
        completion[p.pid] = t
    return _build("FCFS", "First Come First Serve", processes, segments, first_start, completion)


def hpf(processes: list[Process]) -> ScheduleResult:
    """Non-preemptive Highest Priority First. Bigger number = higher priority.
    Ties: earlier arrival, then lower PID."""
    pending = _by_arrival(processes)
    t = 0.0
    segments: list[Segment] = []
    first_start: dict[int, float] = {}
    completion: dict[int, float] = {}
    while pending:
        ready = [p for p in pending if p.arrival <= t + EPS]
        if not ready:
            nxt = pending[0].arrival
            _add_segment(segments, None, t, nxt)
            t = nxt
            continue
        p = min(ready, key=lambda p: (-p.priority, p.arrival, p.pid))
        first_start[p.pid] = t
        _add_segment(segments, p.pid, t, t + p.burst)
        t += p.burst
        completion[p.pid] = t
        pending.remove(p)
    return _build("HPF", "Highest Priority First (non-preemptive)", processes, segments,
                  first_start, completion)


def round_robin(processes: list[Process], quantum: float) -> ScheduleResult:
    """Round Robin. Processes that arrive during a time slice (or exactly when it ends)
    join the queue before the process that was just preempted."""
    if quantum <= 0:
        raise ValueError("Quantum must be greater than 0")
    order = _by_arrival(processes)
    n = len(order)
    remaining = {p.pid: p.burst for p in order}
    queue: deque[Process] = deque()
    segments: list[Segment] = []
    first_start: dict[int, float] = {}
    completion: dict[int, float] = {}
    t = 0.0
    i = 0

    def admit(upto: float) -> None:
        nonlocal i
        while i < n and order[i].arrival <= upto + EPS:
            queue.append(order[i])
            i += 1

    admit(t)
    while queue or i < n:
        if not queue:
            nxt = order[i].arrival
            _add_segment(segments, None, t, nxt)
            t = nxt
            admit(t)
            continue
        p = queue.popleft()
        first_start.setdefault(p.pid, t)
        run = min(quantum, remaining[p.pid])
        _add_segment(segments, p.pid, t, t + run)
        t += run
        remaining[p.pid] -= run
        admit(t)
        if remaining[p.pid] > EPS:
            queue.append(p)
        else:
            completion[p.pid] = t
    return _build("RR", f"Round Robin (q = {quantum:g})", processes, segments,
                  first_start, completion)


def srtf(processes: list[Process]) -> ScheduleResult:
    """Preemptive Shortest Remaining Time First. Ties: earlier arrival, then lower PID,
    so a running process is not preempted by a new one with the same remaining time."""
    order = _by_arrival(processes)
    n = len(order)
    remaining = {p.pid: p.burst for p in order}
    ready: list[Process] = []
    segments: list[Segment] = []
    first_start: dict[int, float] = {}
    completion: dict[int, float] = {}
    t = 0.0
    i = 0
    while len(completion) < n:
        while i < n and order[i].arrival <= t + EPS:
            ready.append(order[i])
            i += 1
        if not ready:
            nxt = order[i].arrival
            _add_segment(segments, None, t, nxt)
            t = nxt
            continue
        p = min(ready, key=lambda p: (remaining[p.pid], p.arrival, p.pid))
        first_start.setdefault(p.pid, t)
        next_arrival = order[i].arrival if i < n else float("inf")
        end = min(t + remaining[p.pid], next_arrival)   # run until done or the next arrival
        _add_segment(segments, p.pid, t, end)
        remaining[p.pid] -= end - t
        t = end
        if remaining[p.pid] <= EPS:
            completion[p.pid] = t
            ready.remove(p)
    return _build("SRTF", "Shortest Remaining Time First (preemptive)", processes, segments,
                  first_start, completion)


def run_all(processes: list[Process], quantum: float) -> dict[str, ScheduleResult]:
    return {
        "FCFS": fcfs(processes),
        "HPF": hpf(processes),
        "RR": round_robin(processes, quantum),
        "SRTF": srtf(processes),
    }


# ---------------------------------------------------------------- analysis

def best_algorithm(results: dict[str, ScheduleResult]) -> str:
    """Lowest average waiting time; ties broken by turnaround, then list order."""
    keys = list(results)
    return min(keys, key=lambda k: (round(results[k].avg_waiting, 9),
                                    round(results[k].avg_turnaround, 9), keys.index(k)))


TIE_TOLERANCE = 0.005      # averages shown with 2 decimals: closer than this looks equal


def tied_best(results: dict[str, ScheduleResult]) -> list[str]:
    """All algorithms whose average waiting time equals the lowest one."""
    low = min(r.avg_waiting for r in results.values())
    return [k for k, r in results.items() if r.avg_waiting - low < TIE_TOLERANCE]


def best_label(results: dict[str, ScheduleResult], names: dict[str, str] | None = None) -> str:
    """'SRTF', or 'Tie: FCFS, HPF' when several share the lowest average waiting time."""
    names = names or {}
    tied = [names.get(k, k) for k in tied_best(results)]
    if len(tied) == 1:
        return tied[0]
    return "Tie (all four)" if len(tied) == len(results) else "Tie: " + ", ".join(tied)


def analyze(results: dict[str, ScheduleResult], quantum: float) -> list[str]:
    """Plain-language findings for this input."""
    lines: list[str] = []
    best = best_algorithm(results)
    b = results[best]
    tied = tied_best(results)

    ranking = sorted(results.values(), key=lambda r: r.avg_waiting)
    lines.append("Ranking by average waiting time: " +
                 "  <  ".join(f"{r.key} ({r.avg_waiting:.2f})" for r in ranking))

    best_tat = min(results.values(), key=lambda r: r.avg_turnaround)
    if len(tied) > 1:
        lines.append(f"{', '.join(tied)} tie with the lowest average waiting time "
                     f"({b.avg_waiting:.2f}). When processes rarely overlap, there is almost "
                     f"nothing to choose between, so different algorithms give the same schedule.")
    elif best_tat.key == best:
        lines.append(f"{best} is the best algorithm for this input: it has the lowest average "
                     f"waiting time ({b.avg_waiting:.2f}) and the lowest average turnaround "
                     f"time ({b.avg_turnaround:.2f}).")
    else:
        lines.append(f"{best} has the lowest average waiting time ({b.avg_waiting:.2f}); "
                     f"{best_tat.key} has the lowest average turnaround time "
                     f"({best_tat.avg_turnaround:.2f}).")

    best_rt = min(results.values(), key=lambda r: r.avg_response)
    if best_rt.key != best:
        lines.append(f"{best_rt.key} has the lowest average response time "
                     f"({best_rt.avg_response:.2f}): processes start running sooner, "
                     f"which matters for interactive systems.")

    f, s = results["FCFS"], results["SRTF"]
    if s.avg_waiting > EPS and f.avg_waiting > 1.3 * s.avg_waiting:
        pct = 100 * (f.avg_waiting - s.avg_waiting) / s.avg_waiting
        lines.append(f"FCFS waits {pct:.0f}% longer than SRTF on average: long processes that "
                     f"arrive first hold the CPU and short ones wait behind them (convoy effect).")

    h = results["HPF"]
    if len(h.rows) >= 2:
        top = max(h.rows, key=lambda r: (r.process.priority, -r.process.pid))
        low = min(h.rows, key=lambda r: (r.process.priority, -r.process.pid))
        if top.process.priority != low.process.priority:
            lines.append(f"HPF: P{top.process.pid} (priority {top.process.priority}) waited "
                         f"{top.waiting:.2f}, while P{low.process.pid} (priority "
                         f"{low.process.priority}) waited {low.waiting:.2f}. HPF serves high "
                         f"priority numbers first, not short jobs, so its averages depend on "
                         f"how priority and burst time line up.")

    r = results["RR"]
    lines.append(f"Round Robin (q = {quantum:g}) made {r.context_switches} context switches, "
                 f"versus {f.context_switches} for FCFS. A smaller quantum gives faster response "
                 f"but more switching overhead.")

    longest = max(s.rows, key=lambda x: (x.process.burst, -x.process.pid))
    lines.append(f"SRTF is optimal for average waiting time, but it needs burst times in advance "
                 f"and makes long processes wait: the longest one, P{longest.process.pid} "
                 f"(burst {longest.process.burst:.2f}), waited {longest.waiting:.2f}.")
    return lines
