"""OS Scheduler — desktop app.

Generates processes with the C++ process generator, runs FCFS, HPF, Round Robin and SRTF on
the same processes, and shows tables, Gantt charts and a comparison.

Run (from the project folder):
    pip install -r requirements.txt
    python scheduler_app/app.py
"""
from __future__ import annotations

import queue
import threading
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import customtkinter as ctk
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

import algorithms as alg
import charts
import exporter
import generator as gen

# ---- UI colors (match charts.py)
WINDOW_BG = "#0f0f0f"
SIDEBAR_BG = "#151515"
PANEL_BG = charts.SURFACE
CARD_BG = "#212121"
INK = charts.INK
INK2 = charts.INK2
ACCENT = "#338ced"
ACCENT_HOVER = "#257de0"
ERROR = "#eb6263"

ALGO_KEYS = ["FCFS", "HPF", "RR", "SRTF"]
TAB_NAMES = {"FCFS": "FCFS", "HPF": "HPF", "RR": "Round Robin", "SRTF": "SRTF"}

# PDF sample input
DEFAULTS = {"count": "10", "arrival_mean": "8.5", "arrival_std": "1.4",
            "burst_mean": "10", "burst_std": "5.3", "priority_lambda": "7.9", "quantum": "2"}


def fmt(x: float) -> str:
    return f"{x:.2f}"


class Table(ctk.CTkFrame):
    """ttk.Treeview with a scrollbar, styled for the dark theme."""

    def __init__(self, master, columns: list[tuple[str, int]], height: int = 8,
                 scrollbar: bool = True):
        super().__init__(master, fg_color=PANEL_BG, corner_radius=0)
        self.tree = ttk.Treeview(self, columns=[c for c, _ in columns], show="headings",
                                 style="Dark.Treeview", height=height)
        for name, width in columns:
            self.tree.heading(name, text=name)
            self.tree.column(name, width=width, minwidth=50, anchor="center", stretch=True)
        self.tree.tag_configure("avg", background=CARD_BG, font=("Segoe UI", 10, "bold"))
        self.tree.tag_configure("best", foreground="#53c556", font=("Segoe UI", 10, "bold"))
        self.tree.grid(row=0, column=0, sticky="nsew")
        if scrollbar:
            sb = ctk.CTkScrollbar(self, command=self.tree.yview)
            self.tree.configure(yscrollcommand=sb.set)
            sb.grid(row=0, column=1, sticky="ns")
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

    def set_rows(self, rows: list[tuple], tags: list[tuple] | None = None) -> None:
        self.tree.delete(*self.tree.get_children())
        for i, row in enumerate(rows):
            self.tree.insert("", "end", values=row, tags=tags[i] if tags else ())


class Chart:
    """A matplotlib figure embedded in a Tk frame, with hover tooltips."""

    def __init__(self, master):
        self.figure = charts.new_figure()
        self.canvas = FigureCanvasTkAgg(self.figure, master=master)
        self.widget = self.canvas.get_tk_widget()
        self.widget.configure(bg=PANEL_BG, highlightthickness=0)
        self.hover = charts.Hover(self.canvas)

    def show(self, items) -> None:
        self.hover.set_items(items)
        self.canvas.draw_idle()

    def placeholder(self, text: str) -> None:
        self.figure.clear()
        self.figure.text(0.5, 0.5, text, ha="center", va="center", color=INK2, fontsize=11)
        self.show([])


class StatCard(ctk.CTkFrame):
    def __init__(self, master, label: str):
        super().__init__(master, fg_color=CARD_BG, corner_radius=10)
        ctk.CTkLabel(self, text=label, text_color=INK2,
                     font=ctk.CTkFont("Segoe UI", 12)).pack(anchor="w", padx=14, pady=(10, 0))
        self.value = ctk.CTkLabel(self, text="—", text_color=INK,
                                  font=ctk.CTkFont("Segoe UI", 24, "bold"))
        self.value.pack(anchor="w", padx=14, pady=(0, 10))

    def set(self, text: str) -> None:
        self.value.configure(text=text)


class SchedulerApp(ctk.CTk):
    def __init__(self):
        super().__init__(fg_color=WINDOW_BG)
        self.title("OS Scheduler")
        self.geometry("1280x780")
        self.minsize(1100, 680)
        self.after(0, lambda: self.state("zoomed"))

        self.processes: list[alg.Process] = []
        self.results: dict[str, alg.ScheduleResult] = {}
        self.quantum = 2.0
        self.source = ""            # where the current processes came from
        self.generator_log = ""
        self.busy = False

        self._init_styles()
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self._build_sidebar()
        self._build_main()
        self._load_default_params()

        # automated: generate and run everything as soon as the window opens
        self.after(400, self.generate_and_run)

    # ------------------------------------------------------------ setup

    def _init_styles(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("Dark.Treeview", background=PANEL_BG, fieldbackground=PANEL_BG,
                        foreground=INK, rowheight=28, borderwidth=0, font=("Segoe UI", 10))
        style.configure("Dark.Treeview.Heading", background=CARD_BG, foreground=INK2,
                        relief="flat", borderwidth=0, font=("Segoe UI", 10, "bold"), padding=6)
        style.map("Dark.Treeview", background=[("selected", "#1757ac")],
                  foreground=[("selected", "#ffffff")])
        style.map("Dark.Treeview.Heading", background=[("active", "#2a2a2a")])
        style.layout("Dark.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])

    def _section(self, parent, text: str) -> None:
        ctk.CTkLabel(parent, text=text.upper(), text_color=INK2,
                     font=ctk.CTkFont("Segoe UI", 11, "bold")).pack(anchor="w", padx=20, pady=(18, 6))

    def _field_row(self, parent, label: str, keys: list[str], hints: list[str]) -> None:
        ctk.CTkLabel(parent, text=label, text_color=INK,
                     font=ctk.CTkFont("Segoe UI", 12)).pack(anchor="w", padx=20)
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", padx=20, pady=(2, 8))
        for i, (key, hint) in enumerate(zip(keys, hints)):
            entry = ctk.CTkEntry(row, placeholder_text=hint, height=32)
            entry.grid(row=0, column=i, sticky="ew", padx=(0, 8) if i < len(keys) - 1 else 0)
            row.grid_columnconfigure(i, weight=1)
            self.entries[key] = entry

    def _build_sidebar(self) -> None:
        bar = ctk.CTkFrame(self, fg_color=SIDEBAR_BG, corner_radius=0, width=310)
        bar.grid(row=0, column=0, sticky="nsw")
        bar.grid_propagate(False)
        bar.pack_propagate(False)

        ctk.CTkLabel(bar, text="OS Scheduler", text_color=INK,
                     font=ctk.CTkFont("Segoe UI", 22, "bold")).pack(anchor="w", padx=20, pady=(22, 0))
        ctk.CTkLabel(bar, text="FCFS · HPF · Round Robin · SRTF", text_color=INK2,
                     font=ctk.CTkFont("Segoe UI", 12)).pack(anchor="w", padx=20)

        self.entries: dict[str, ctk.CTkEntry] = {}
        self._section(bar, "Process generator (C++)")
        self._field_row(bar, "Number of processes", ["count"], ["e.g. 10"])
        self._field_row(bar, "Arrival time — mean, std", ["arrival_mean", "arrival_std"],
                        ["mean", "std"])
        self._field_row(bar, "Burst time — mean, std", ["burst_mean", "burst_std"], ["mean", "std"])
        self._field_row(bar, "Priority — lambda (Poisson)", ["priority_lambda"], ["lambda"])
        ctk.CTkButton(bar, text="Load input file…", height=30, fg_color="transparent",
                      border_width=1, border_color="#3a3a3a", text_color=INK, hover_color="#242424",
                      command=self.load_input_file).pack(fill="x", padx=20, pady=(2, 0))

        self._section(bar, "Round Robin")
        self._field_row(bar, "Time quantum", ["quantum"], ["e.g. 2"])

        self.run_btn = ctk.CTkButton(bar, text="Generate & Run All", height=44, fg_color=ACCENT,
                                     hover_color=ACCENT_HOVER,
                                     font=ctk.CTkFont("Segoe UI", 14, "bold"),
                                     command=self.generate_and_run)
        self.run_btn.pack(fill="x", padx=20, pady=(18, 4))
        self.status = ctk.CTkLabel(bar, text="", text_color=INK2, justify="left", wraplength=270,
                                   anchor="w", font=ctk.CTkFont("Segoe UI", 12))
        self.status.pack(fill="x", padx=20, pady=(0, 8))

        secondary = dict(height=32, fg_color="#242424", hover_color="#2e2e2e", text_color=INK)
        self.rerun_btn = ctk.CTkButton(bar, text="Re-run on same processes",
                                       command=self.rerun_same, **secondary)
        self.rerun_btn.pack(fill="x", padx=20, pady=4)
        ctk.CTkButton(bar, text="Open processes file…", command=self.open_process_file,
                      **secondary).pack(fill="x", padx=20, pady=4)
        self.export_btn = ctk.CTkButton(bar, text="Export results…", command=self.export_results,
                                        **secondary)
        self.export_btn.pack(fill="x", padx=20, pady=4)

    def _build_main(self) -> None:
        self.tabs = ctk.CTkTabview(self, fg_color=PANEL_BG, segmented_button_fg_color="#1f1f1f",
                                   segmented_button_selected_color=ACCENT,
                                   segmented_button_selected_hover_color=ACCENT_HOVER,
                                   segmented_button_unselected_color="#1f1f1f",
                                   segmented_button_unselected_hover_color="#2a2a2a",
                                   text_color=INK, corner_radius=12)
        self.tabs.grid(row=0, column=1, sticky="nsew", padx=16, pady=(6, 16))
        self.tabs._segmented_button.configure(font=ctk.CTkFont("Segoe UI", 13, "bold"), height=34)

        self._build_processes_tab(self.tabs.add("Processes"))
        self.algo_views = {}
        for key in ALGO_KEYS:
            self.algo_views[key] = self._build_algorithm_tab(self.tabs.add(TAB_NAMES[key]))
        self._build_comparison_tab(self.tabs.add("Comparison"))

    def _build_processes_tab(self, tab) -> None:
        tab.grid_columnconfigure(0, weight=3)
        tab.grid_columnconfigure(1, weight=2)
        tab.grid_rowconfigure(1, weight=1)

        self.proc_header = ctk.CTkLabel(tab, text="", text_color=INK2, anchor="w", justify="left",
                                        font=ctk.CTkFont("Segoe UI", 12))
        self.proc_header.grid(row=0, column=0, columnspan=2, sticky="ew", padx=8, pady=(4, 8))

        self.proc_table = Table(tab, [("PID", 70), ("Arrival", 110), ("Burst", 110),
                                      ("Priority", 90)])
        self.proc_table.grid(row=1, column=0, sticky="nsew", padx=(8, 12))

        right = ctk.CTkFrame(tab, fg_color="transparent")
        right.grid(row=1, column=1, rowspan=2, sticky="nsew")
        right.grid_rowconfigure(0, weight=1)
        right.grid_columnconfigure(0, weight=1)
        self.dist_chart = Chart(right)
        self.dist_chart.widget.grid(row=0, column=0, sticky="nsew")

        log_frame = ctk.CTkFrame(tab, fg_color="transparent")
        log_frame.grid(row=2, column=0, sticky="ew", padx=(8, 12), pady=(10, 4))
        ctk.CTkLabel(log_frame, text="C++ generator output", text_color=INK2,
                     font=ctk.CTkFont("Segoe UI", 11, "bold")).pack(anchor="w")
        self.log_box = ctk.CTkTextbox(log_frame, height=130, fg_color=CARD_BG, text_color=INK2,
                                      font=ctk.CTkFont("Consolas", 12), wrap="word")
        self.log_box.pack(fill="x")
        self.log_box.configure(state="disabled")

    def _build_algorithm_tab(self, tab) -> dict:
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_rowconfigure(1, weight=3)
        tab.grid_rowconfigure(2, weight=2)

        cards_row = ctk.CTkFrame(tab, fg_color="transparent")
        cards_row.grid(row=0, column=0, sticky="ew", padx=8, pady=(4, 8))
        cards = {}
        for i, label in enumerate(["Avg waiting", "Avg turnaround", "Avg response",
                                   "CPU utilization", "Context switches"]):
            card = StatCard(cards_row, label)
            card.grid(row=0, column=i, sticky="ew", padx=(0, 10) if i < 4 else 0)
            cards_row.grid_columnconfigure(i, weight=1)
            cards[label] = card

        chart = Chart(tab)
        chart.widget.grid(row=1, column=0, sticky="nsew", padx=8)

        table = Table(tab, [("PID", 60), ("Arrival", 90), ("Burst", 90), ("Priority", 80),
                            ("Start", 90), ("Completion", 100), ("Waiting", 90),
                            ("Turnaround", 100), ("Response", 90)])
        table.grid(row=2, column=0, sticky="nsew", padx=8, pady=(8, 4))
        return {"cards": cards, "chart": chart, "table": table}

    def _build_comparison_tab(self, tab) -> None:
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_columnconfigure(1, weight=1)
        tab.grid_rowconfigure(1, weight=1)
        tab.grid_rowconfigure(2, weight=1)

        banner = ctk.CTkFrame(tab, fg_color=CARD_BG, corner_radius=10)
        banner.grid(row=0, column=0, columnspan=2, sticky="ew", padx=8, pady=(4, 10))
        self.best_title = ctk.CTkLabel(banner, text="Best algorithm: —", text_color=INK,
                                       font=ctk.CTkFont("Segoe UI", 20, "bold"))
        self.best_title.pack(anchor="w", padx=16, pady=(10, 0))
        self.best_sub = ctk.CTkLabel(banner, text="", text_color=INK2,
                                     font=ctk.CTkFont("Segoe UI", 12))
        self.best_sub.pack(anchor="w", padx=16, pady=(0, 10))

        self.compare_chart = Chart(tab)
        self.compare_chart.widget.grid(row=1, column=0, sticky="nsew", padx=(8, 8))

        right = ctk.CTkFrame(tab, fg_color="transparent")
        right.grid(row=1, column=1, sticky="nsew", padx=(8, 8))
        right.grid_columnconfigure(0, weight=1)
        right.grid_rowconfigure(1, weight=1)
        self.compare_table = Table(right, [("Algorithm", 120), ("Avg waiting", 95),
                                           ("Avg turnaround", 110), ("Avg response", 100),
                                           ("CPU util.", 80), ("Switches", 75)], height=4,
                                          scrollbar=False)
        self.compare_table.grid(row=0, column=0, sticky="ew")
        self.analysis_box = ctk.CTkTextbox(right, fg_color=CARD_BG, text_color=INK, wrap="word",
                                           font=ctk.CTkFont("Segoe UI", 12))
        self.analysis_box.grid(row=1, column=0, sticky="nsew", pady=(10, 0))
        self.analysis_box.configure(state="disabled")

        self.timeline_chart = Chart(tab)
        self.timeline_chart.widget.grid(row=2, column=0, columnspan=2, sticky="nsew", padx=8,
                                        pady=(10, 4))

    # ------------------------------------------------------------ inputs

    def _load_default_params(self) -> None:
        for key, value in DEFAULTS.items():
            self.entries[key].insert(0, value)

    def _set_entry(self, key: str, value) -> None:
        self.entries[key].delete(0, "end")
        self.entries[key].insert(0, f"{value:g}" if isinstance(value, float) else str(value))

    def _read_params(self) -> gen.GeneratorParams:
        names = {"count": "Number of processes", "arrival_mean": "Arrival mean",
                 "arrival_std": "Arrival std", "burst_mean": "Burst mean", "burst_std": "Burst std",
                 "priority_lambda": "Lambda"}
        values = {}
        for key, label in names.items():
            text = self.entries[key].get().strip()
            try:
                values[key] = float(text)
            except ValueError:
                raise ValueError(f"{label}: '{text}' is not a number.") from None
        if values["count"] != int(values["count"]):
            raise ValueError("Number of processes must be a whole number.")
        params = gen.GeneratorParams(count=int(values["count"]),
                                     **{k: v for k, v in values.items() if k != "count"})
        params.validate()
        return params

    def _read_quantum(self) -> float:
        text = self.entries["quantum"].get().strip()
        try:
            q = float(text)
        except ValueError:
            raise ValueError(f"Time quantum: '{text}' is not a number.") from None
        if q <= 0:
            raise ValueError("Time quantum must be greater than 0.")
        return q

    # ------------------------------------------------------------ actions

    def _set_status(self, text: str, error: bool = False) -> None:
        self.status.configure(text=text, text_color=ERROR if error else INK2)

    def _set_busy(self, busy: bool) -> None:
        self.busy = busy
        state = "disabled" if busy else "normal"
        for btn in (self.run_btn, self.rerun_btn, self.export_btn):
            btn.configure(state=state)
        self.run_btn.configure(text="Working…" if busy else "Generate & Run All")

    def generate_and_run(self) -> None:
        if self.busy:
            return
        try:
            params = self._read_params()
            quantum = self._read_quantum()
        except ValueError as e:
            messagebox.showerror("Check the inputs", str(e))
            return
        self._set_busy(True)
        self._set_status("Running the C++ process generator…")

        # The generator runs in a background thread so the window does not freeze.
        # Tkinter must only be touched from the main thread, so the thread puts its result
        # in a queue and the main thread polls it.
        done: queue.Queue = queue.Queue()

        def work():
            try:
                done.put(("ok", gen.run_generator(params)))
            except Exception as e:  # noqa: BLE001 — show any failure to the user
                done.put(("error", e))

        def poll():
            try:
                kind, value = done.get_nowait()
            except queue.Empty:
                self.after(50, poll)
                return
            if kind == "ok":
                self._on_generated(value, quantum)
            else:
                self._on_generate_failed(value)

        threading.Thread(target=work, daemon=True).start()
        self.after(50, poll)

    def _on_generate_failed(self, error: Exception) -> None:
        self._set_busy(False)
        self._set_status("The generator failed. See the message.", error=True)
        messagebox.showerror("Process generator", str(error))

    def _on_generated(self, run: gen.GeneratorRun, quantum: float) -> None:
        self._set_busy(False)
        self.generator_log = run.log
        note = " (compiled the .cpp first)" if run.compiled else ""
        self.source = f"Generated by process_generator.cpp{note}"
        self._run_algorithms(run.processes, quantum)

    def rerun_same(self) -> None:
        if not self.processes:
            messagebox.showinfo("No processes", "Generate or open processes first.")
            return
        try:
            quantum = self._read_quantum()
        except ValueError as e:
            messagebox.showerror("Check the inputs", str(e))
            return
        self._run_algorithms(self.processes, quantum)

    def load_input_file(self) -> None:
        path = filedialog.askopenfilename(title="Open generator input file",
                                          filetypes=[("Text files", "*.txt"), ("All files", "*.*")])
        if not path:
            return
        try:
            params = gen.read_input_file(Path(path))
        except (gen.GeneratorError, OSError) as e:
            messagebox.showerror("Input file", str(e))
            return
        self._set_entry("count", params.count)
        self._set_entry("arrival_mean", params.arrival_mean)
        self._set_entry("arrival_std", params.arrival_std)
        self._set_entry("burst_mean", params.burst_mean)
        self._set_entry("burst_std", params.burst_std)
        self._set_entry("priority_lambda", params.priority_lambda)
        self._set_status(f"Loaded {Path(path).name}. Press Generate & Run All.")

    def open_process_file(self) -> None:
        path = filedialog.askopenfilename(title="Open processes file (generator output)",
                                          filetypes=[("Text files", "*.txt"), ("All files", "*.*")])
        if not path:
            return
        try:
            processes = gen.read_process_file(Path(path))
            quantum = self._read_quantum()
        except (gen.GeneratorError, OSError, ValueError) as e:
            messagebox.showerror("Processes file", str(e))
            return
        self.source = f"Opened from {Path(path).name}"     # file name only, no folders
        self.generator_log = "(processes were opened from a file, the generator was not run)"
        self._run_algorithms(processes, quantum)

    # ------------------------------------------------------------ display

    def _run_algorithms(self, processes: list[alg.Process], quantum: float) -> None:
        self.processes = processes
        self.quantum = quantum
        self.results = alg.run_all(processes, quantum)
        self.colors = charts.process_colors(processes)
        self._show_processes()
        for key in ALGO_KEYS:
            self._show_algorithm(key)
        self._show_comparison()
        self._set_status(f"✓ {len(processes)} processes · 4 algorithms done "
                         f"({datetime.now():%H:%M:%S})\n"
                         f"Best for this input: {alg.best_label(self.results, TAB_NAMES)}")

    def _show_processes(self) -> None:
        ps = self.processes
        self.proc_header.configure(
            text=f"{len(ps)} processes  ·  {self.source}  ·  Round Robin quantum = {self.quantum:g}")
        self.proc_table.set_rows([(p.pid, fmt(p.arrival), fmt(p.burst), p.priority)
                                  for p in sorted(ps, key=lambda p: p.pid)])
        self.dist_chart.show(charts.draw_distributions(self.dist_chart.figure, ps))
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.insert("1.0", self.generator_log)
        self.log_box.configure(state="disabled")

    def _show_algorithm(self, key: str) -> None:
        r = self.results[key]
        view = self.algo_views[key]
        view["cards"]["Avg waiting"].set(fmt(r.avg_waiting))
        view["cards"]["Avg turnaround"].set(fmt(r.avg_turnaround))
        view["cards"]["Avg response"].set(fmt(r.avg_response))
        view["cards"]["CPU utilization"].set(f"{r.utilization:.1f}%")
        view["cards"]["Context switches"].set(str(r.context_switches))

        chart = view["chart"]
        chart.show(charts.draw_gantt(chart.figure, r))

        rows = [(x.process.pid, fmt(x.process.arrival), fmt(x.process.burst), x.process.priority,
                 fmt(x.start), fmt(x.completion), fmt(x.waiting), fmt(x.turnaround),
                 fmt(x.response)) for x in r.rows]
        rows.append(("Average", "", "", "", "", "", fmt(r.avg_waiting), fmt(r.avg_turnaround),
                     fmt(r.avg_response)))
        view["table"].set_rows(rows, [()] * (len(rows) - 1) + [("avg",)])

    def _show_comparison(self) -> None:
        best = alg.best_algorithm(self.results)
        b = self.results[best]
        tied = alg.tied_best(self.results)
        self.best_title.configure(
            text=f"Best algorithm for this input: {alg.best_label(self.results, TAB_NAMES)}")
        self.best_sub.configure(text=f"Lowest average waiting time ({fmt(b.avg_waiting)}), "
                                     f"average turnaround {fmt(b.avg_turnaround)}.  "
                                     f"Same {len(self.processes)} processes for all four algorithms.")

        self.compare_chart.show(charts.draw_comparison(self.compare_chart.figure, self.results))
        self.timeline_chart.show(charts.draw_all_timelines(self.timeline_chart.figure,
                                                           self.results, self.colors))

        rows, tags = [], []
        for key in ALGO_KEYS:
            r = self.results[key]
            rows.append((TAB_NAMES[key], fmt(r.avg_waiting), fmt(r.avg_turnaround),
                         fmt(r.avg_response), f"{r.utilization:.1f}%", r.context_switches))
            tags.append(("best",) if key in tied else ())
        self.compare_table.set_rows(rows, tags)

        self.analysis_box.configure(state="normal")
        self.analysis_box.delete("1.0", "end")
        self.analysis_box.insert("1.0", "\n\n".join("•  " + s for s in
                                                    alg.analyze(self.results, self.quantum)))
        self.analysis_box.configure(state="disabled")

    # ------------------------------------------------------------ export

    def export_results(self) -> None:
        if not self.results:
            messagebox.showinfo("Nothing to export", "Run the algorithms first.")
            return
        folder = filedialog.askdirectory(title="Choose where to save the results")
        if not folder:
            return
        out = Path(folder) / f"scheduler_results_{datetime.now():%Y%m%d_%H%M%S}"
        try:
            self._write_export(out)
        except OSError as e:
            messagebox.showerror("Export", f"Could not save the results:\n{e}")
            return
        self._set_status(f"Exported to {out}")
        messagebox.showinfo("Export", f"Saved charts, tables and input/output files to:\n{out}")

    def _write_export(self, out: Path) -> None:
        generated = self.source.startswith("Generated")
        exporter.export_run(out, self.processes, self.results, self.quantum, self.source,
                            input_file=gen.INPUT_FILE if generated else None,
                            output_file=gen.OUTPUT_FILE if generated else None)


def main() -> None:
    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("blue")
    app = SchedulerApp()
    app.mainloop()


if __name__ == "__main__":
    main()
