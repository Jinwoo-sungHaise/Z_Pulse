# ================================================================
# Z-Pulse Diagnostic Interface (VM Mode – Hybrid v1.6 – Simulation)
# Zavaleta Enterprise — Z-Tech Division
# VM Mode:
#   - No hardware detection
#   - Simulated telemetry + DTCs
#   - Mouse wheel + keyboard zoom
#   - Checkbox-based panel visibility
#   - Keyboard toggles (T, L, S, E, A)
#   - Log OFF => Fullscreen diagnostic view (Stats + Events + Errors)
# ================================================================

import tkinter as tk
from tkinter import scrolledtext
import os, threading, time, random, json
from collections import deque

# ---------- Matplotlib ----------
import matplotlib
matplotlib.use("TkAgg")
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

# ================================================================
# THEME CONSTANTS
# ================================================================
BG_COLOR        = "#050505"
HEADER_COLOR    = "#00e6e6"
ACCENT_COLOR    = "#00b3b3"
BUTTON_TEXT     = "#000000"
TEXT_COLOR      = "#e6f7f7"
PANEL_COLOR     = "#0b0b0b"
PANEL_OUTLINE   = "#0a5e5e"
ONLINE_COLOR    = "#00ffcc"
OFFLINE_COLOR   = "#ff5555"

PLOT_MAX_POINTS = 120
ERROR_CHIP_LIFETIME_MS = 20000  # 20 seconds

SPEED_WARN = 95
RPM_WARN   = 6500


def _here(*parts):
    try:
        base = os.path.dirname(__file__)
    except Exception:
        base = "."
    return os.path.join(base, *parts)


RECENT_ERRORS_PATH = _here("recent_errors_vm.json")

# ================================================================
# Simulated ERROR_CODES for VM mode (C1)
# ================================================================
ERROR_CODES = {
    "P0301": {"level": "YELLOW", "desc": "Cylinder 1 misfire detected"},
    "P0420": {"level": "YELLOW", "desc": "Catalyst system efficiency below threshold"},
    "P0171": {"level": "YELLOW", "desc": "System too lean (Bank 1)"},
    "P0113": {"level": "YELLOW", "desc": "Intake air temperature sensor high"},
    "P0500": {"level": "YELLOW", "desc": "Vehicle speed sensor malfunction"},
    "P0700": {"level": "RED",    "desc": "Transmission control system malfunction"},
    "U0100": {"level": "RED",    "desc": "Lost communication with ECM/PCM"},
}


class Z_Pulse_Gui:
    def __init__(self, master: tk.Tk):
        self.master = master
        master.title("Zavaleta Enterprise | Z-Tech — Z-Pulse VM Mode v1.6")
        master.geometry("1100x780")
        master.configure(bg=BG_COLOR)

        # Runtime state
        self.running = True
        self.trip_active = False
        self.last_error_codes = set()

        # Telemetry buffers
        self.speed_deque = deque(maxlen=PLOT_MAX_POINTS)
        self.rpm_deque   = deque(maxlen=PLOT_MAX_POINTS)

        # Error systems
        self.active_error_chips = []
        self.recent_errors = self._load_recent_errors()

        # Counters
        self.info_count = tk.IntVar(value=0)
        self.warn_count = tk.IntVar(value=0)
        self.crit_count = tk.IntVar(value=0)

        # Trip meta
        self.distance_num = tk.StringVar(value="0.00 Miles")
        self.avg_speed_num = tk.StringVar(value="0 mph")
        self.duration_num = tk.StringVar(value="0 s")
        self.distance_var = tk.StringVar(value="Distance: 0.00 mi")
        self.avg_text_var = tk.StringVar(value="Avg Speed: 0.0 mph")
        self.duration_var = tk.StringVar(value="Duration: 0 s")
        self.gear_var = tk.StringVar(value="Gear: N")
        self.trips_var = tk.StringVar(value="Total Trips: 0")
        self.error_var = tk.StringVar(value="Errors: None")

        # ---------------------------------------------------------
        # Header
        # ---------------------------------------------------------
        top_frame = tk.Frame(master, bg=BG_COLOR)
        top_frame.pack(fill="x", padx=12, pady=(12, 6))

        tk.Label(
            top_frame,
            text="ZAVALETA ENTERPRISE",
            font=("Helvetica", 12, "bold"),
            bg=BG_COLOR,
            fg=HEADER_COLOR
        ).pack(anchor="w")

        tk.Label(
            top_frame,
            text="Z-Tech Division — Z-Pulse VM Diagnostic v1.6 (Simulation)",
            font=("Helvetica", 10),
            bg=BG_COLOR,
            fg="#00cccc"
        ).pack(anchor="w")

        divider = tk.Frame(master, bg=HEADER_COLOR, height=2)
        divider.pack(fill="x", padx=12, pady=(6, 12))

        # ---------------------------------------------------------
        # Two-column layout root
        # ---------------------------------------------------------
        self.main_frame = tk.Frame(master, bg=BG_COLOR)
        self.main_frame.pack(fill="both", expand=True, padx=12, pady=6)

        self.left_col = tk.Frame(self.main_frame, bg=BG_COLOR)
        self.right_col = tk.Frame(self.main_frame, bg=BG_COLOR)

        self.left_col.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self.right_col.grid(row=0, column=1, sticky="nsew")

        self.main_frame.columnconfigure(0, weight=2)
        self.main_frame.columnconfigure(1, weight=1)
        self.main_frame.rowconfigure(0, weight=1)

        # Left column row stretch
        self.left_col.rowconfigure(0, weight=3)
        self.left_col.rowconfigure(1, weight=1)
        self.left_col.columnconfigure(0, weight=1)

        # ---------------------------------------------------------
        # Left: Telemetry + Log
        # ---------------------------------------------------------
        self.charts_panel = tk.Frame(
            self.left_col, bg=PANEL_COLOR,
            highlightbackground=PANEL_OUTLINE, highlightthickness=1
        )
        self.charts_panel.grid(row=0, column=0, sticky="nsew", pady=(0, 8))

        tk.Label(
            self.charts_panel,
            text="Live Telemetry (Simulation)",
            bg=PANEL_COLOR,
            fg=TEXT_COLOR,
            font=("Helvetica", 12, "bold")
        ).pack(anchor="w", padx=8, pady=(8, 0))

        self.fig = Figure(figsize=(6, 3.5), dpi=100)
        self.fig.patch.set_facecolor(BG_COLOR)
        self.ax_speed = self.fig.add_subplot(211)
        self.ax_rpm   = self.fig.add_subplot(212)

        for ax in (self.ax_speed, self.ax_rpm):
            ax.set_facecolor("#121212")
            ax.tick_params(colors="#00cccc", labelsize=8)
            for spine in ax.spines.values():
                spine.set_color("#00cccc")
            ax.grid(True, linestyle="--", color="#003333", alpha=0.35)

        self.ax_speed.set_title("Speed (mph)", color="#00ffff", fontsize=10)
        self.ax_rpm.set_title("RPM", color="#00ffff", fontsize=10)
        self.ax_speed.set_ylim(0, 220)
        self.ax_rpm.set_ylim(0, 10000)

        self.speed_line, = self.ax_speed.plot([], [], color="#00ffff", linewidth=2)
        self.rpm_line,   = self.ax_rpm.plot([], [], color="#ff5cf0", linewidth=2)

        self.canvas = FigureCanvasTkAgg(self.fig, master=self.charts_panel)
        self.canvas.get_tk_widget().pack(fill="both", expand=True, padx=8, pady=8)

        # Mouse wheel zoom
        self.fig.canvas.mpl_connect("scroll_event", self._on_zoom)

        # Log panel
        self.log_panel = tk.Frame(
            self.left_col, bg=PANEL_COLOR,
            highlightbackground=PANEL_OUTLINE, highlightthickness=1
        )
        self.log_panel.grid(row=1, column=0, sticky="nsew")

        tk.Label(
            self.log_panel,
            text="System Log",
            bg=PANEL_COLOR, fg=TEXT_COLOR,
            font=("Helvetica", 12, "bold")
        ).pack(anchor="w", padx=8, pady=(8, 0))

        self.log_box = scrolledtext.ScrolledText(
            self.log_panel, height=10, bg="#0b0b0b", fg=TEXT_COLOR,
            font=("Helvetica", 10), insertbackground=TEXT_COLOR
        )
        self.log_box.pack(fill="both", expand=True, padx=8, pady=8)
        self.log_box.config(state="disabled")

        # ---------------------------------------------------------
        # Right: Status / Controls
        # ---------------------------------------------------------
        control_panel = tk.Frame(
            self.right_col, bg=PANEL_COLOR,
            highlightbackground=PANEL_OUTLINE, highlightthickness=1
        )
        control_panel.pack(fill="x", pady=(0, 8))

        tk.Label(
            control_panel,
            text="Status:",
            bg=PANEL_COLOR, fg=TEXT_COLOR,
            font=("Helvetica", 11, "bold")
        ).pack(anchor="w", padx=8, pady=(8, 2))

        # Note: removed "Virtual Adapter Connected" text per user request
        self.status_label = tk.Label(
            control_panel,
            text="Simulation Ready (VM Mode)",
            bg=PANEL_COLOR, fg=ONLINE_COLOR,
            font=("Helvetica", 11)
        )
        self.status_label.pack(anchor="w", padx=8, pady=(0, 8))

        btn_row = tk.Frame(control_panel, bg=PANEL_COLOR)
        btn_row.pack(fill="x", padx=8, pady=(0, 10))

        self.start_btn = tk.Button(
            btn_row, text="Start Trip",
            bg=ACCENT_COLOR, fg=BUTTON_TEXT,
            relief="flat", bd=0, cursor="hand2",
            width=18, command=self.start_trip
        )
        self.start_btn.grid(row=0, column=0, padx=(0, 8), pady=(0, 6))

        self.reset_btn = tk.Button(
            btn_row, text="Reset Telemetry",
            bg=ACCENT_COLOR, fg=BUTTON_TEXT,
            relief="flat", bd=0, cursor="hand2",
            width=18, command=self.reset_telemetry
        )
        self.reset_btn.grid(row=0, column=1, padx=(0, 0), pady=(0, 6))

        # ---------------------------------------------------------
        # Display Options (checkbox-based)
        # ---------------------------------------------------------
        display_panel = tk.Frame(
            self.right_col, bg=PANEL_COLOR,
            highlightbackground=PANEL_OUTLINE, highlightthickness=1
        )
        display_panel.pack(fill="x", pady=(0, 8))

        tk.Label(
            display_panel,
            text="Display Options:",
            bg=PANEL_COLOR, fg=TEXT_COLOR,
            font=("Helvetica", 11, "bold")
        ).pack(anchor="w", padx=8, pady=(6, 2))

        self.show_charts = tk.BooleanVar(value=True)
        self.show_log = tk.BooleanVar(value=True)
        self.show_stats = tk.BooleanVar(value=True)
        self.show_events = tk.BooleanVar(value=True)
        self.show_errors = tk.BooleanVar(value=True)

        def toggle():
            self._update_display_visibility()

        for text, var in [
            ("Live Telemetry Charts [T]", self.show_charts),
            ("System Log [L]", self.show_log),
            ("Trip Stats [S]", self.show_stats),
            ("Warning/Critical Events [E]", self.show_events),
            ("Active Errors [A]", self.show_errors),
        ]:
            tk.Checkbutton(
                display_panel,
                text=text,
                variable=var,
                font=("Helvetica", 10),
                bg=PANEL_COLOR,
                fg=TEXT_COLOR,
                activebackground=PANEL_COLOR,
                activeforeground=TEXT_COLOR,
                selectcolor=BG_COLOR,
                command=toggle
            ).pack(anchor="w", padx=12)

        # Keyboard shortcuts for toggles
        master.bind("t", lambda e: self._toggle_shortcut(self.show_charts))
        master.bind("l", lambda e: self._toggle_shortcut(self.show_log))
        master.bind("s", lambda e: self._toggle_shortcut(self.show_stats))
        master.bind("e", lambda e: self._toggle_shortcut(self.show_events))
        master.bind("a", lambda e: self._toggle_shortcut(self.show_errors))

        # Zoom shortcuts
        master.bind("+", lambda e: self._keyboard_zoom("in"))
        master.bind("-", lambda e: self._keyboard_zoom("out"))
        master.bind("0", lambda e: self._keyboard_zoom("reset"))

        # ---------------------------------------------------------
        # Connected-only area (VM-style diagnostics)
        # ---------------------------------------------------------
        self.connected_only_wrap = tk.Frame(self.right_col, bg=BG_COLOR)
        self.connected_only_wrap.pack(fill="both", expand=True, padx=(0, 8))

        # Trip Stats Panel
        self.stats_panel = tk.Frame(
            self.connected_only_wrap, bg=PANEL_COLOR,
            highlightbackground=HEADER_COLOR, highlightthickness=1
        )
        tk.Label(
            self.stats_panel,
            text="CURRENT TRIP STATS",
            bg=PANEL_COLOR, fg="#a6ffff",
            font=("Helvetica", 12, "bold")
        ).pack(anchor="center", pady=(8, 2))

        stat_grid = tk.Frame(self.stats_panel, bg=PANEL_COLOR)
        stat_grid.pack(pady=(0, 6))
        self._make_stat(stat_grid, 0, "Distance", self.distance_num)
        self._make_stat(stat_grid, 1, "Average Speed", self.avg_speed_num)
        self._make_stat(stat_grid, 2, "Duration", self.duration_num)

        counters = tk.Frame(self.stats_panel, bg=PANEL_COLOR)
        counters.pack(pady=(2, 4))
        self._make_counter(counters, 0, "CRITICAL", self.crit_count, "#ff3b3b")
        self._make_counter(counters, 1, "WARNING",  self.warn_count, "#ff9e00")
        self._make_counter(counters, 2, "INFO",     self.info_count, "#00c8ff")

        for var in (
            self.distance_var, self.trips_var, self.error_var,
            self.avg_text_var, self.duration_var, self.gear_var
        ):
            tk.Label(
                self.stats_panel,
                textvariable=var,
                bg=PANEL_COLOR, fg=TEXT_COLOR,
                font=("Helvetica", 10)
            ).pack(anchor="w", padx=12, pady=(2, 0))

        # Events panel
        self.events_panel = tk.Frame(
            self.connected_only_wrap, bg=PANEL_COLOR,
            highlightbackground=PANEL_OUTLINE, highlightthickness=1
        )
        tk.Label(
            self.events_panel,
            text="WARNING and CRITICAL EVENTS",
            bg=PANEL_COLOR, fg="#ffffcc",
            font=("Helvetica", 11, "bold")
        ).pack(anchor="w", padx=8, pady=(8, 6))

        self.event_list_outer = tk.Frame(self.events_panel, bg=PANEL_COLOR)
        self.event_list_outer.pack(fill="both", expand=True, padx=8, pady=(0, 6))

        self.event_canvas = tk.Canvas(
            self.event_list_outer,
            bg=PANEL_COLOR,
            highlightthickness=0,
            height=160
        )
        self.event_scrollbar = tk.Scrollbar(
            self.event_list_outer,
            orient="vertical",
            command=self.event_canvas.yview
        )
        self.event_frame = tk.Frame(self.event_canvas, bg=PANEL_COLOR)

        self.event_frame.bind(
            "<Configure>",
            lambda e: self.event_canvas.configure(scrollregion=self.event_canvas.bbox("all"))
        )
        self.event_canvas.create_window((0, 0), window=self.event_frame, anchor="nw")
        self.event_canvas.configure(yscrollcommand=self.event_scrollbar.set)
        self.event_canvas.pack(side="left", fill="both", expand=True)
        self.event_scrollbar.pack(side="right", fill="y")

        # Error chips
        self.error_chip_frame = tk.Frame(
            self.connected_only_wrap, bg=PANEL_COLOR,
            highlightbackground=PANEL_OUTLINE, highlightthickness=1
        )
        tk.Label(
            self.error_chip_frame,
            text="Active Errors",
            bg=PANEL_COLOR, fg="#a6ffff",
            font=("Helvetica", 11, "bold")
        ).pack(anchor="w", padx=8, pady=(8, 4))

        self.error_chip_stack = tk.Frame(self.error_chip_frame, bg=PANEL_COLOR)
        self.error_chip_stack.pack(fill="x", padx=8, pady=(0, 8))

        # Apply initial display filters (standard layout)
        self._apply_standard_layout()
        self._update_display_visibility()

        # Footer
        footer = tk.Label(
            master,
            text="© 2025 Zavaleta Enterprise — Z-Tech Division (VM Prototype)",
            bg=BG_COLOR,
            fg="#0a9a9a",
            font=("Helvetica", 8)
        )
        footer.pack(side="bottom", pady=(6, 12))

        # ---------------------------------------------------------
        # Telemetry Thread (Simulation)
        # ---------------------------------------------------------
        threading.Thread(target=self._telemetry_loop, daemon=True).start()

    # =========================================================
    # Layout helpers
    # =========================================================
    def _apply_standard_layout(self):
        """Two-column layout active."""
        # Restore grid for left/right
        self.left_col.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self.right_col.grid(row=0, column=1, sticky="nsew")

        self.main_frame.columnconfigure(0, weight=2)
        self.main_frame.columnconfigure(1, weight=1)

        # Left rows: charts + log
        self.left_col.rowconfigure(0, weight=3)
        self.left_col.rowconfigure(1, weight=1)

        # Ensure diagnostics wrapper is packed normally
        if not self.connected_only_wrap.winfo_ismapped():
            self.connected_only_wrap.pack(fill="both", expand=True, padx=(0, 8))

    def _apply_fullscreen_diag(self):
        """Fullscreen diagnostics: hide left column and charts/log."""
        # Hide left column entirely
        self.left_col.grid_remove()

        # Right column takes full width
        self.right_col.grid(row=0, column=0, sticky="nsew", padx=0)
        self.main_frame.columnconfigure(0, weight=1)
        self.main_frame.columnconfigure(1, weight=0)

        # Make sure diagnostics wrapper fills everything
        if not self.connected_only_wrap.winfo_ismapped():
            self.connected_only_wrap.pack(fill="both", expand=True, padx=0)

    # =========================================================
    # UI Stat helpers
    # =========================================================
    def _make_stat(self, parent, col, title, var):
        cell = tk.Frame(parent, bg=PANEL_COLOR)
        cell.grid(row=0, column=col, padx=12)
        tk.Label(
            cell,
            text=title,
            bg=PANEL_COLOR, fg=TEXT_COLOR,
            font=("Helvetica", 10, "bold")
        ).pack()
        tk.Label(
            cell,
            textvariable=var,
            bg=PANEL_COLOR, fg="#e8ffff",
            font=("Helvetica", 14, "bold")
        ).pack()

    def _make_counter(self, parent, col, label_text, var, border_color):
        cell = tk.Frame(
            parent,
            bg=PANEL_COLOR,
            highlightthickness=2,
            highlightbackground=border_color
        )
        cell.grid(row=0, column=col, padx=8)
        tk.Label(
            cell,
            text=label_text,
            bg=PANEL_COLOR, fg=TEXT_COLOR,
            font=("Helvetica", 10, "bold")
        ).pack()
        tk.Label(
            cell,
            textvariable=var,
            bg=PANEL_COLOR, fg="#e8ffff",
            font=("Helvetica", 12, "bold"),
            width=6
        ).pack(pady=(2, 4))

    # =========================================================
    # Start / Reset
    # =========================================================
    def start_trip(self):
        if self.trip_active:
            return
        self.trip_active = True
        self.start_time = time.time()
        self.start_btn.config(state="disabled")
        self._log("Simulation trip started — 60-second run.")

        # Reset per-trip stats
        self.trip_distance_miles = 0.0
        self.trip_samples = []

    def reset_telemetry(self):
        self.speed_deque.clear()
        self.rpm_deque.clear()
        self.update_plot()

        self.info_count.set(0)
        self.warn_count.set(0)
        self.crit_count.set(0)
        self.last_error_codes = set()
        self._clear_all_error_chips()

        self.distance_num.set("0.00 Miles")
        self.avg_speed_num.set("0 mph")
        self.duration_num.set("0 s")
        self.distance_var.set("Distance: 0.00 mi")
        self.avg_text_var.set("Avg Speed: 0.0 mph")
        self.duration_var.set("Duration: 0 s")
        self.gear_var.set("Gear: N")
        self.error_var.set("Errors: None")

        self._log("Telemetry buffers reset (VM Mode).")

    def _clear_all_error_chips(self):
        for (frame, lvl, code, desc, ts) in list(self.active_error_chips):
            try:
                frame.destroy()
            except Exception:
                pass
            self._archive_recent_error(lvl, code, desc, ts)
        self.active_error_chips.clear()

    # =========================================================
    # Telemetry loop (simulation)
    # =========================================================
    def _telemetry_loop(self):
        self.trip_distance_miles = 0.0
        self.trip_samples = []
        self.start_time = None

        while self.running:
            if self.trip_active:
                try:
                    # Simulated telemetry
                    speed = random.randint(0, 130)
                    rpm   = random.randint(700, 7000)

                    self.speed_deque.append(speed)
                    self.rpm_deque.append(rpm)
                    self.update_plot()

                    now = time.time()
                    if self.start_time is None:
                        self.start_time = now
                        self.trip_distance_miles = 0.0
                        self.trip_samples.clear()

                    # Distance: mph * hours(0.5s) -> miles
                    self.trip_distance_miles += (speed / 3600.0) * 0.5
                    self.trip_samples.append(speed)
                    avg_spd = sum(self.trip_samples) / len(self.trip_samples) if self.trip_samples else 0.0
                    dur = int(now - self.start_time)

                    self.distance_num.set(f"{self.trip_distance_miles:.2f} Miles")
                    self.avg_speed_num.set(f"{avg_spd:.0f} mph")
                    self.duration_num.set(f"{dur} s")
                    self.distance_var.set(f"Distance: {self.trip_distance_miles:.2f} mi")
                    self.avg_text_var.set(f"Avg Speed: {avg_spd:.1f} mph")
                    self.duration_var.set(f"Duration: {dur} s")
                    self.gear_var.set(f"Gear: {self._estimate_gear(speed)}")

                    # Auto-end trip after 60 seconds
                    if dur >= 60:
                        self.trip_active = False
                        self.start_btn.config(state="normal")
                        self._log("Trip ended (60-second simulation).")

                    # Threshold-based warnings
                    if speed >= SPEED_WARN:
                        self._emit_threshold_event(
                            "YELLOW",
                            "SPD_HI",
                            f"High speed detected ({speed} mph)"
                        )
                    if rpm >= RPM_WARN:
                        self._emit_threshold_event(
                            "YELLOW",
                            "RPM_HI",
                            f"High RPM detected ({rpm} rpm)"
                        )

                    # Simulated DTCs (medium frequency ~ every 10–20s)
                    if random.random() < 0.03:
                        code = random.choice(list(ERROR_CODES.keys()))
                        if code not in self.last_error_codes:
                            self.last_error_codes.add(code)
                            meta = ERROR_CODES.get(code, {})
                            level = meta.get("level", "YELLOW")
                            desc  = meta.get("desc", "Simulated DTC reported by VM")
                            self._emit_threshold_event(level, code, desc)

                except Exception as e:
                    self._log(f"VM Telemetry error: {e}")
                    self.start_time = None
                    self.trip_distance_miles = 0.0
                    self.trip_samples.clear()
                    self.last_error_codes.clear()

            else:
                self.start_time = None
                self.trip_distance_miles = 0.0
                self.trip_samples.clear()
                self.last_error_codes.clear()

            time.sleep(0.5)

    def _estimate_gear(self, speed):
        if speed < 5:
            return "N"
        if speed < 15:
            return "1"
        if speed < 30:
            return "2"
        if speed < 45:
            return "3"
        if speed < 65:
            return "4"
        if speed < 85:
            return "5"
        return "6"

    # =========================================================
    # Event + Error Chips
    # =========================================================
    def _emit_threshold_event(self, level, code, desc):
        if level == "RED":
            self.crit_count.set(self.crit_count.get() + 1)
        elif level == "YELLOW":
            self.warn_count.set(self.warn_count.get() + 1)
        else:
            self.info_count.set(self.info_count.get() + 1)

        if level in ("YELLOW", "RED"):
            self._add_event_row(level, code, desc)
            self.error_var.set(f"Errors: {level}")
            self._add_error_chip(level, code, desc)
        else:
            self.error_var.set("Errors: None")

        tag = "[CRITICAL]" if level == "RED" else "[WARNING]" if level == "YELLOW" else "[INFO]"
        self._log(f"{tag} {code}: {desc}")

    def _add_event_row(self, level, code, desc):
        row = tk.Frame(self.event_frame, bg=PANEL_COLOR)
        row.pack(fill="x", pady=2)

        color = "#ff4d4d" if level == "RED" else "#ffcc66"
        tag = "[RED]" if level == "RED" else "[YELLOW]"

        tk.Label(
            row,
            text=f"{tag} {code}: {desc}",
            fg=color, bg=PANEL_COLOR,
            font=("Helvetica", 10),
            anchor="w", justify="left"
        ).pack(anchor="w", padx=8)

    def _add_error_chip(self, level, code, desc):
        CHIP_BG = {"RED": "#3b0f0f", "YELLOW": "#3b3b0f"}
        CHIP_BORDER = {"RED": "#ff6666", "YELLOW": "#dacc44"}
        CHIP_FG = {"RED": "#ff4d4d", "YELLOW": "#ffff88"}

        frame = tk.Frame(
            self.error_chip_stack,
            bg=CHIP_BG.get(level, "#222222"),
            highlightthickness=1,
            highlightbackground=CHIP_BORDER.get(level, "#666666")
        )
        frame.pack(fill="x", pady=4)

        emoji = "🟥" if level == "RED" else "🟨"

        tk.Label(
            frame,
            text=f"{emoji} {code} — {desc}",
            bg=CHIP_BG.get(level, "#222222"),
            fg=CHIP_FG.get(level, "#ffffff"),
            font=("Helvetica", 10, "bold"),
            anchor="w", justify="left"
        ).pack(side="left", padx=8, pady=6)

        ts = time.strftime("%Y-%m-%d %H:%M:%S")
        self.active_error_chips.append((frame, level, code, desc, ts))

        self.master.after(
            ERROR_CHIP_LIFETIME_MS,
            lambda: self._auto_clear_chip(frame, level, code, desc, ts)
        )

    def _auto_clear_chip(self, frame, level, code, desc, ts):
        if not any(t[0] is frame for t in self.active_error_chips):
            return
        try:
            frame.destroy()
        except Exception:
            pass
        self.active_error_chips = [
            t for t in self.active_error_chips if t[0] is not frame
        ]
        self._archive_recent_error(level, code, desc, ts)

    # =========================================================
    # Error archive (VM)
    # =========================================================
    def _archive_recent_error(self, level, code, desc, ts):
        entry = {"timestamp": ts, "level": level, "code": code, "desc": desc}
        self.recent_errors.append(entry)
        try:
            with open(RECENT_ERRORS_PATH, "w") as f:
                json.dump(self.recent_errors, f, indent=2)
        except Exception as e:
            self._log(f"[ARCHIVE] Failed to save recent errors: {e}")

    def _load_recent_errors(self):
        if os.path.exists(RECENT_ERRORS_PATH):
            try:
                with open(RECENT_ERRORS_PATH, "r") as f:
                    data = json.load(f)
                if isinstance(data, list):
                    return data
            except Exception:
                pass
        return []

    # =========================================================
    # Zoom controls
    # =========================================================
    def _on_zoom(self, event):
        ax = event.inaxes
        if ax is None:
            return

        # Smooth zoom factors
        scale = 1.15 if event.delta < 0 else 0.85

        x_min, x_max = ax.get_xlim()
        y_min, y_max = ax.get_ylim()
        x_c = (x_min + x_max) / 2
        y_c = (y_min + y_max) / 2

        x_r = (x_max - x_min) * scale / 2
        y_r = (y_max - y_min) * scale / 2

        ax.set_xlim(x_c - x_r, x_c + x_r)
        ax.set_ylim(y_c - y_r, y_c + y_r)
        self.canvas.draw_idle()

    def _keyboard_zoom(self, direction):
        axes = [self.ax_speed, self.ax_rpm]

        for ax in axes:
            x_min, x_max = ax.get_xlim()
            y_min, y_max = ax.get_ylim()

            if direction == "reset":
                if ax == self.ax_speed:
                    ax.set_ylim(0, 220)
                else:
                    ax.set_ylim(0, 10000)
                ax.set_xlim(0, PLOT_MAX_POINTS)
                continue

            scale = 0.85 if direction == "in" else 1.15

            x_c = (x_min + x_max) / 2
            y_c = (y_min + y_max) / 2

            x_r = (x_max - x_min) * scale / 2
            y_r = (y_max - y_min) * scale / 2

            ax.set_xlim(x_c - x_r, x_c + x_r)
            ax.set_ylim(y_c - y_r, y_c + y_r)

        self.canvas.draw_idle()

    # =========================================================
    # Display Visibility
    # =========================================================
    def _update_display_visibility(self):
        """
        Handles:
        - Standard two-column layout
        - Fullscreen diagnostic layout when log is OFF (your option A)
        """

        # First: handle fullscreen diagnostic mode when log is OFF
        if not self.show_log.get():
            # Enforce fullscreen diagnostics: no charts, no log
            if self.show_charts.get():
                self.show_charts.set(False)

            # Hide left side panels
            self.charts_panel.grid_forget()
            self.log_panel.grid_forget()
            self._apply_fullscreen_diag()

            # Inside diagnostics wrapper, pack panels based on toggles
            for w in (self.stats_panel, self.events_panel, self.error_chip_frame):
                try:
                    w.pack_forget()
                except Exception:
                    pass

            if self.show_stats.get():
                self.stats_panel.pack(fill="x", pady=(0, 8))
            if self.show_events.get():
                self.events_panel.pack(fill="both", expand=True, pady=(0, 8))
            if self.show_errors.get():
                self.error_chip_frame.pack(fill="x", pady=(0, 8))

            return

        # If we get here, we're in standard two-column layout
        self._apply_standard_layout()

        # Left side uses grid (charts + log)
        # Hide both first
        self.charts_panel.grid_forget()
        self.log_panel.grid_forget()

        if self.show_charts.get():
            self.charts_panel.grid(row=0, column=0, sticky="nsew", pady=(0, 8))
        if self.show_log.get():
            self.log_panel.grid(row=1, column=0, sticky="nsew")

        # Adjust left row weights depending on what is visible
        has_charts = self.show_charts.get()
        has_log = self.show_log.get()

        if has_charts and has_log:
            self.left_col.rowconfigure(0, weight=3)
            self.left_col.rowconfigure(1, weight=1)
        elif has_charts and not has_log:
            self.left_col.rowconfigure(0, weight=1)
            self.left_col.rowconfigure(1, weight=0)
        elif not has_charts and has_log:
            # Log takes full height
            self.left_col.rowconfigure(0, weight=0)
            self.left_col.rowconfigure(1, weight=1)
        else:
            # Neither visible: no weight
            self.left_col.rowconfigure(0, weight=0)
            self.left_col.rowconfigure(1, weight=0)

        # Right side (stats / events / errors) uses pack
        for w in (self.stats_panel, self.events_panel, self.error_chip_frame):
            try:
                w.pack_forget()
            except Exception:
                pass

        if self.show_stats.get():
            self.stats_panel.pack(fill="x", pady=(0, 8))
        if self.show_events.get():
            self.events_panel.pack(fill="both", expand=True, pady=(0, 8))
        if self.show_errors.get():
            self.error_chip_frame.pack(fill="x", pady=(0, 8))

    def _toggle_shortcut(self, var):
        var.set(not var.get())
        self._update_display_visibility()

    # =========================================================
    # Logging + Plot
    # =========================================================
    def _log(self, text):
        self.log_box.config(state="normal")
        self.log_box.insert(tk.END, text + "\n")
        self.log_box.see(tk.END)
        self.log_box.config(state="disabled")

    def update_plot(self):
        x = list(range(len(self.speed_deque)))
        self.speed_line.set_data(x, list(self.speed_deque))
        self.rpm_line.set_data(x, list(self.rpm_deque))

        self.ax_speed.set_xlim(0, max(PLOT_MAX_POINTS, len(x)))
        self.ax_rpm.set_xlim(0, max(PLOT_MAX_POINTS, len(x)))

        try:
            self.canvas.draw_idle()
        except Exception:
            pass

    # =========================================================
    # Shutdown
    # =========================================================
    def shutdown(self):
        self.running = False


# ================================================================
# ENTRY POINT
# ================================================================
if __name__ == "__main__":
    root = tk.Tk()
    app = Z_Pulse_Gui(root)
    root.protocol("WM_DELETE_WINDOW", lambda: (app.shutdown(), root.destroy()))
    root.mainloop()
