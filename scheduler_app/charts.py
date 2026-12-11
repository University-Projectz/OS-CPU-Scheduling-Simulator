"""Matplotlib charts for the scheduler GUI (dark theme)."""
from __future__ import annotations

import matplotlib

matplotlib.use("TkAgg")

from matplotlib.figure import Figure          # noqa: E402
from matplotlib.patches import Patch          # noqa: E402

from algorithms import Process, ScheduleResult  # noqa: E402

# ---- palette (dark mode)
SURFACE = "#191919"
PAGE = "#0b0b0b"
INK = "#efefef"
INK2 = "#9c9c9c"
GRID = "#303030"
AXIS = "#474747"
IDLE = "#2c2c2c"
TOOLTIP_BG = "#262626"

# fixed categorical order; never cycled
SERIES = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"]
ALGO_COLORS = {"FCFS": SERIES[0], "HPF": SERIES[1], "RR": SERIES[2], "SRTF": SERIES[3]}
ALGO_LABELS = {"FCFS": "FCFS", "HPF": "HPF", "RR": "Round Robin", "SRTF": "SRTF"}

matplotlib.rcParams.update({
    "font.family": ["Segoe UI", "DejaVu Sans"],
    "font.size": 9,
    "text.color": INK,
    "axes.labelcolor": INK2,
    "xtick.color": INK2,
    "ytick.color": INK2,
    "axes.edgecolor": AXIS,
    "figure.facecolor": SURFACE,
    "axes.facecolor": SURFACE,
    "savefig.facecolor": SURFACE,
})


def new_figure() -> Figure:
    return Figure(figsize=(6, 3), dpi=100, facecolor=SURFACE)


WAIT_FILL = "#383838"      # process is in the ready queue


def process_colors(processes: list[Process]) -> dict[int, str] | None:
    """One hue per process when there are 8 or fewer. Above that, colors would have to repeat,
    so None is returned and charts identify processes by position, P# labels and tooltips."""
    pids = sorted(p.pid for p in processes)
    if len(pids) <= len(SERIES):
        return {pid: SERIES[i] for i, pid in enumerate(pids)}
    return None


def _style(ax, grid_axis: str = "x") -> None:
    ax.set_facecolor(SURFACE)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(AXIS)
    ax.tick_params(length=0, pad=6)
    ax.grid(True, axis=grid_axis, color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)


def _title(ax, text: str) -> None:
    ax.set_title(text, loc="left", fontsize=11, color=INK, pad=12, fontweight="semibold")


# hover items: (axes, x0, x1, y0, y1, tooltip text)
HoverItem = tuple


def _draw_lane(ax, result: ScheduleResult, y: float, colors: dict[int, str] | None, span: float,
               height: float = 0.62) -> list[HoverItem]:
    """One row with the classic Gantt chart: every CPU slice labelled with its process."""
    items: list[HoverItem] = []
    segs = result.segments
    lefts = [s.start for s in segs]
    widths = [s.end - s.start for s in segs]
    lane = ALGO_COLORS[result.key]
    fills = [IDLE if s.pid is None else (colors[s.pid] if colors else lane) for s in segs]
    # surface-colored edges give the 2px gap between neighbouring bars
    ax.broken_barh(list(zip(lefts, widths)), (y - height / 2, height), facecolors=fills,
                   edgecolor=SURFACE, linewidth=1.5)
    for s, w in zip(segs, widths):
        if s.pid is None:
            text = f"CPU idle\n{s.start:.2f} → {s.end:.2f}  ({w:.2f})"
        else:
            text = f"P{s.pid}\n{s.start:.2f} → {s.end:.2f}  ({w:.2f})"
        items.append((ax, s.start, s.end, y - height / 2, y + height / 2, text))
        if span > 0 and w / span >= 0.028:
            ax.text(s.start + w / 2, y, "idle" if s.pid is None else f"P{s.pid}",
                    ha="center", va="center", fontsize=8.5,
                    color=INK2 if s.pid is None else "#ffffff",
                    fontweight="normal" if s.pid is None else "semibold")
    return items


def draw_gantt(fig: Figure, result: ScheduleResult) -> list[HoverItem]:
    """Top row: the classic CPU Gantt chart. Below it: one row per process showing when it
    ran (algorithm color) and when it sat in the ready queue (gray)."""
    fig.clear()
    ax = fig.add_subplot(111)
    _style(ax)
    span = result.finish_time
    color = ALGO_COLORS[result.key]
    rows = result.rows                      # sorted by PID
    n = len(rows)
    cpu_y = n + 1                           # CPU lane on top, a blank gap, then P1..Pn

    items: list[HoverItem] = []
    run_items: list[HoverItem] = []
    wait_items: list[HoverItem] = []
    lane_y = {r.process.pid: n - i for i, r in enumerate(rows)}   # P1 at the top

    # waiting windows: arrival -> completion, drawn first so running slices sit on top
    for r in rows:
        ax.broken_barh([(r.process.arrival, r.completion - r.process.arrival)],
                       (lane_y[r.process.pid] - 0.28, 0.56), facecolors=WAIT_FILL, linewidth=0)
    for r in rows:
        p = r.process
        y = lane_y[p.pid]
        wait_items.append((ax, p.arrival, r.completion, y - 0.28, y + 0.28,
                           f"P{p.pid} in the system\narrived {p.arrival:.2f}, "
                           f"finished {r.completion:.2f}\nwaited {r.waiting:.2f}"))

    busy = [s for s in result.segments if s.pid is not None]
    by_lane: dict[int, list[tuple[float, float]]] = {}
    for s in busy:
        by_lane.setdefault(s.pid, []).append((s.start, s.end - s.start))
    for pid, spans in by_lane.items():
        ax.broken_barh(spans, (lane_y[pid] - 0.28, 0.56), facecolors=color, edgecolor=SURFACE,
                       linewidth=1.0)
    for s in busy:
        y = lane_y[s.pid]
        run_items.append((ax, s.start, s.end, y - 0.28, y + 0.28,
                          f"P{s.pid} running\n{s.start:.2f} → {s.end:.2f}  ({s.end - s.start:.2f})"))

    items += _draw_lane(ax, result, cpu_y, None, span, height=0.8)
    items += run_items + wait_items

    ax.set_yticks([cpu_y] + list(lane_y.values()))
    ax.set_yticklabels(["CPU"] + [f"P{pid}" for pid in lane_y], color=INK)
    ax.get_yticklabels()[0].set_fontweight("bold")
    if n > 25:                              # too many rows to label all: label every k-th
        step = -(-n // 25)
        for i, label in enumerate(ax.get_yticklabels()[1:]):
            label.set_visible(i % step == 0)
    ax.axhline(n + 0.5, color=AXIS, linewidth=0.8)
    ax.set_ylim(0.4, cpu_y + 0.6)
    ax.set_xlim(0, span * 1.01 if span else 1)
    ax.set_xlabel("Time")
    _title(ax, f"{result.name} — Gantt chart")
    handles = [Patch(color=color, label="Running"),
               Patch(color=WAIT_FILL, label="Waiting in ready queue"),
               Patch(color=IDLE, label="CPU idle")]
    ax.legend(handles=handles, loc="lower right", bbox_to_anchor=(1, 1.0), ncol=3, frameon=False,
              fontsize=8.5, labelcolor=INK2, handlelength=1, columnspacing=1.2)
    fig.subplots_adjust(left=0.05, right=0.985, top=0.9, bottom=0.1)
    return items


def draw_all_timelines(fig: Figure, results: dict[str, ScheduleResult],
                       colors: dict[int, str] | None) -> list[HoverItem]:
    fig.clear()
    ax = fig.add_subplot(111)
    _style(ax)
    keys = list(results)
    span = max(r.finish_time for r in results.values())
    items: list[HoverItem] = []
    for i, key in enumerate(keys):
        y = len(keys) - 1 - i          # first algorithm on top
        items += _draw_lane(ax, results[key], y, colors, span, height=0.7)
    ax.set_yticks(range(len(keys)))
    ax.set_yticklabels([ALGO_LABELS[k] for k in reversed(keys)], color=INK)
    ax.set_ylim(-0.6, len(keys) - 0.4)
    ax.set_xlim(0, span * 1.01 if span else 1)
    ax.set_xlabel("Time")
    _title(ax, "Same processes, four schedules")
    if colors:
        handles = [Patch(color=c, label=f"P{pid}") for pid, c in colors.items()]
        ax.legend(handles=handles, loc="lower right", bbox_to_anchor=(1, 1.0), ncol=len(handles),
                  frameon=False, fontsize=8.5, labelcolor=INK2, handlelength=1, columnspacing=1)
    fig.subplots_adjust(left=0.09, right=0.985, top=0.86, bottom=0.16)
    return items


def draw_comparison(fig: Figure, results: dict[str, ScheduleResult]) -> list[HoverItem]:
    fig.clear()
    ax = fig.add_subplot(111)
    _style(ax, grid_axis="y")
    metrics = [("Avg waiting", "avg_waiting"), ("Avg turnaround", "avg_turnaround"),
               ("Avg response", "avg_response")]
    keys = list(results)
    width = 0.8 / len(keys)
    items: list[HoverItem] = []
    for j, key in enumerate(keys):
        xs = [i - 0.4 + width * (j + 0.5) for i in range(len(metrics))]
        vals = [getattr(results[key], attr) for _, attr in metrics]
        ax.bar(xs, vals, width=width, color=ALGO_COLORS[key], edgecolor=SURFACE, linewidth=1.5,
               label=ALGO_LABELS[key])
        for x, v, (label, _) in zip(xs, vals, metrics):
            items.append((ax, x - width / 2, x + width / 2, 0, max(v, 1e-9),
                          f"{ALGO_LABELS[key]}\n{label}: {v:.2f}"))
    ax.set_xticks(range(len(metrics)))
    ax.set_xticklabels([m for m, _ in metrics], color=INK)
    ax.set_ylabel("Time units")
    ax.spines["bottom"].set_visible(True)
    _title(ax, "Average times per algorithm")
    ax.legend(loc="lower right", bbox_to_anchor=(1, 1.0), ncol=len(keys), frameon=False,
              fontsize=8.5, labelcolor=INK2, handlelength=1, columnspacing=1)
    fig.subplots_adjust(left=0.1, right=0.98, top=0.84, bottom=0.12)
    return items


def draw_distributions(fig: Figure, processes: list[Process]) -> list[HoverItem]:
    """Histograms of what the generator produced: arrival, burst (normal) and priority (Poisson)."""
    fig.clear()
    axes = fig.subplots(3, 1)
    items: list[HoverItem] = []
    n = len(processes)
    bins = max(4, min(20, n // 2))
    color = SERIES[0]
    for ax, title, values in ((axes[0], "Arrival time (normal)", [p.arrival for p in processes]),
                              (axes[1], "Burst time (normal)", [p.burst for p in processes])):
        _style(ax, grid_axis="y")
        counts, edges, _ = ax.hist(values, bins=bins, color=color, edgecolor=SURFACE, linewidth=1.5)
        for c, a, b in zip(counts, edges[:-1], edges[1:]):
            if c:
                items.append((ax, a, b, 0, c, f"{a:.2f} – {b:.2f}\n{int(c)} processes"))
        ax.set_title(title, loc="left", fontsize=10, color=INK, pad=6)
        ax.yaxis.get_major_locator().set_params(integer=True)

    ax = axes[2]
    _style(ax, grid_axis="y")
    prios = [p.priority for p in processes]
    lo, hi = min(prios), max(prios)
    xs = list(range(lo, hi + 1))
    counts = [prios.count(x) for x in xs]
    ax.bar(xs, counts, width=0.8, color=color, edgecolor=SURFACE, linewidth=1.5)
    for x, c in zip(xs, counts):
        if c:
            items.append((ax, x - 0.4, x + 0.4, 0, c, f"Priority {x}\n{c} processes"))
    ax.set_title("Priority (Poisson)", loc="left", fontsize=10, color=INK, pad=6)
    ax.yaxis.get_major_locator().set_params(integer=True)
    ax.xaxis.get_major_locator().set_params(integer=True)
    fig.subplots_adjust(left=0.1, right=0.97, top=0.93, bottom=0.06, hspace=0.6)
    return items


class Hover:
    """Tooltip that follows the mouse over bars of a chart."""

    def __init__(self, canvas):
        self.canvas = canvas
        self.items: list[HoverItem] = []
        self.annots: dict = {}
        canvas.mpl_connect("motion_notify_event", self._on_move)
        canvas.mpl_connect("figure_leave_event", lambda e: self._hide())

    def set_items(self, items: list[HoverItem]) -> None:
        self.items = items
        self.annots = {}        # figure was cleared, old annotations are gone

    def _annot(self, ax):
        if ax not in self.annots:
            a = ax.annotate("", xy=(0, 0), xytext=(12, 12), textcoords="offset points",
                            fontsize=9, color=INK, zorder=100,
                            bbox=dict(boxstyle="round,pad=0.5", fc=TOOLTIP_BG, ec=AXIS, lw=0.8))
            a.set_visible(False)
            self.annots[ax] = a
        return self.annots[ax]

    def _hide(self) -> None:
        changed = False
        for a in self.annots.values():
            if a.get_visible():
                a.set_visible(False)
                changed = True
        if changed:
            self.canvas.draw_idle()

    def _on_move(self, event) -> None:
        if event.inaxes is None or event.xdata is None:
            self._hide()
            return
        for ax, x0, x1, y0, y1, text in self.items:
            if ax is event.inaxes and x0 <= event.xdata <= x1 and y0 <= event.ydata <= y1:
                for other_ax, a in self.annots.items():
                    if other_ax is not ax:
                        a.set_visible(False)
                a = self._annot(ax)
                a.xy = (event.xdata, event.ydata)
                a.set_text(text)
                # keep the tooltip inside the figure
                w, h = self.canvas.figure.bbox.width, self.canvas.figure.bbox.height
                a.set_position((-12 if event.x > w * 0.7 else 12, -12 if event.y > h * 0.75 else 12))
                a.set_ha("right" if event.x > w * 0.7 else "left")
                a.set_va("top" if event.y > h * 0.75 else "bottom")
                a.set_visible(True)
                self.canvas.draw_idle()
                return
        self._hide()
