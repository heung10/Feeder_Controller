"""Three-feeder manual controller. Protocol 5; no motor feedback available."""
from __future__ import annotations

import csv
import os
import queue
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

try:
    import serial
    from serial.tools import list_ports
except ImportError:
    serial = None
    list_ports = None

APP_TITLE = "Feeder Controller — 3 Feeders"
PROTOCOL = 5
POSITIONS = {3: (0.25, 0.27), 2: (0.75, 0.27), 1: (0.5, 0.76)}
CYCLES = {"½ cycle · 600 ms": 1, "1 cycle · 1200 ms": 2, "2 cycles · 2400 ms": 4}
CSV_FIELDS = ["trial_index", "request_id", "source", "feeders", "estimated_start_time",
              "mega_start_ms", "timing_basis"] + [
    f"feeder{i}_{field}" for i in range(1, 4) for field in ("cycles", "direction", "duration_ms")]


def safe_filename(value):
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in value).strip("_") or "session"


def resource_path(name):
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / name


def event_row(line, received_at, trial_index):
    """Only a valid Mega START event produces a trial; GUI clicks do not."""
    parts = line.split(",")
    if len(parts) != 7 or parts[0] != "START" or parts[2] not in ("GUI", "physical"):
        raise ValueError("Invalid START event")
    request, mega_ms = int(parts[1]), int(parts[3])
    values = tuple(int(v) for v in parts[4:])
    if request < 1 or not 0 <= mega_ms <= 0xFFFFFFFF or not any(values):
        raise ValueError("Invalid event identifiers")
    if any(v not in (0, 1, -1, 2, -2, 4, -4) for v in values):
        raise ValueError("Invalid event amount")
    row = dict(trial_index=trial_index, request_id=request, source=parts[2],
               feeders="+".join(str(i + 1) for i, v in enumerate(values) if v),
               estimated_start_time=received_at, mega_start_ms=mega_ms,
               timing_basis="Mega pulse release; PC receive time; no motor feedback")
    for i, v in enumerate(values, 1):
        row[f"feeder{i}_cycles"] = abs(v) / 2 if v else ""
        row[f"feeder{i}_direction"] = ("forward" if v > 0 else "backward") if v else ""
        row[f"feeder{i}_duration_ms"] = abs(v) * 600 if v else ""
    return row, values


class SerialWorker(threading.Thread):
    def __init__(self, port, incoming, outgoing):
        super().__init__(daemon=True)
        self.port, self.incoming, self.outgoing = port, incoming, outgoing
        self.stop_event = threading.Event()

    def run(self):
        try:
            with serial.Serial(self.port, 115200, timeout=0.02, write_timeout=0.5) as connection:
                if self.stop_event.wait(2.0):
                    return
                # Startup output may be old or missed. Explicitly query protocol/state.
                connection.reset_input_buffer()
                connection.write(b"HELLO\n")
                buffer = bytearray()
                while not self.stop_event.is_set():
                    try:
                        command, expires = self.outgoing.get_nowait()
                    except queue.Empty:
                        command = None
                    if command is not None:
                        if time.monotonic() > expires:
                            raise TimeoutError("Command expired before transmission")
                        connection.write((command + "\n").encode("ascii"))
                    buffer.extend(connection.read(max(1, min(connection.in_waiting, 256))))
                    if len(buffer) > 4096:
                        raise ValueError("Oversized serial message")
                    while b"\n" in buffer:
                        raw, _, remainder = buffer.partition(b"\n")
                        buffer = bytearray(remainder)
                        received = datetime.now().astimezone().isoformat(timespec="milliseconds")
                        self.incoming.put(("line", raw.decode("ascii", errors="replace").strip(), received))
        except Exception as exc:
            self.incoming.put(("error", str(exc), ""))
        finally:
            self.incoming.put(("disconnected", "", ""))


class FeederController(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("960x850")
        self.minsize(860, 780)
        try:
            self.icon_image = tk.PhotoImage(file=resource_path("assets/sunflower_seed.png"))
            self.iconphoto(True, self.icon_image)
        except tk.TclError:
            pass
        self.worker = None
        self.incoming, self.outgoing = queue.Queue(), queue.Queue()
        self.protocol_ok = False
        self.busy = True
        self.fault = False
        self.handshake_deadline = 0
        self.pending = None
        self.next_id = 1
        self.deadline = 0
        self.operation_deadline = 0
        self.logging = False
        self.file = None
        self.writer = None
        self.trial = 0
        self.seen = set()
        self.build_ui()
        self.refresh_ports()
        self.update_controls()
        self.after(30, self.poll)
        self.protocol("WM_DELETE_WINDOW", self.close)

    def build_ui(self):
        root = ttk.Frame(self, padding=12)
        root.pack(fill="both", expand=True)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(2, weight=1)
        self.notebook = ttk.Notebook(root)
        self.notebook.grid(row=0, column=0, sticky="ew")
        setup = ttk.Frame(self.notebook, padding=15)
        control = ttk.Frame(self.notebook, padding=10)
        self.notebook.add(setup, text="Session Setup")
        self.notebook.add(control, text="Feeder Control")
        self.control_tab = control
        setup.columnconfigure(1, weight=1)
        self.port_var = tk.StringVar()
        self.session_var = tk.StringVar(value=datetime.now().strftime("feeder_%Y%m%d_%H%M%S"))
        self.folder_var = tk.StringVar(value=str(Path.home() / "Documents" / "FeederData"))
        self.connection_var = tk.StringVar(value="Disconnected")
        ttk.Label(setup, text="Mega COM port").grid(row=0, column=0, sticky="w")
        self.port_box = ttk.Combobox(setup, textvariable=self.port_var, state="readonly")
        self.port_box.grid(row=0, column=1, sticky="ew", padx=10)
        ttk.Button(setup, text="Refresh", command=self.refresh_ports).grid(row=0, column=2)
        self.connect_button = ttk.Button(setup, text="Connect", command=self.connect)
        self.connect_button.grid(row=0, column=3, padx=8)
        ttk.Label(setup, textvariable=self.connection_var).grid(row=1, column=0, columnspan=4, sticky="w", pady=10)
        ttk.Label(setup, text="Session name").grid(row=2, column=0, sticky="w")
        ttk.Entry(setup, textvariable=self.session_var).grid(row=2, column=1, columnspan=3, sticky="ew", padx=10)
        ttk.Label(setup, text="Save folder").grid(row=3, column=0, sticky="w", pady=10)
        ttk.Entry(setup, textvariable=self.folder_var).grid(row=3, column=1, columnspan=2, sticky="ew", padx=10)
        ttk.Button(setup, text="Browse", command=self.browse).grid(row=3, column=3)
        ttk.Label(setup, text="Physical buttons: forward, 1 cycle. Hold 500 ms.\n"
                  "Cycle values represent motor time; no rotation/food sensor is connected.").grid(
                      row=4, column=0, columnspan=4, sticky="w", pady=15)

        control.columnconfigure(0, weight=1)
        arena = tk.Frame(control, width=780, height=370, background="#f7f7f5", borderwidth=3, relief="solid")
        arena.grid(row=0, column=0)
        arena.grid_propagate(False)
        self.amount_vars, self.direction_vars, self.selected_vars = {}, {}, {}
        self.action_buttons, self.setting_widgets = [], []
        for feeder, (x, y) in POSITIONS.items():
            card = ttk.LabelFrame(arena, text=f"Feeder {feeder}", padding=8)
            card.place(relx=x, rely=y, anchor="center", width=245, height=155)
            amount = tk.StringVar(value="1 cycle · 1200 ms")
            direction = tk.StringVar(value="Forward")
            selected = tk.BooleanVar(value=feeder in (2, 3))
            self.amount_vars[feeder], self.direction_vars[feeder], self.selected_vars[feeder] = amount, direction, selected
            for var, values in ((amount, list(CYCLES)), (direction, ["Forward", "Backward"])):
                widget = ttk.Combobox(card, textvariable=var, values=values, state="readonly", width=27)
                widget.pack(fill="x", pady=2)
                self.setting_widgets.append(widget)
            ttk.Checkbutton(card, text="Include in selected group", variable=selected).pack(anchor="w")
            button = ttk.Button(card, text=f"Operate {feeder}", command=lambda f=feeder: self.operate((f,)))
            button.pack(fill="x", pady=3)
            self.action_buttons.append(button)
        groups = ttk.Frame(control)
        groups.grid(row=1, column=0, pady=(8, 0))
        button = ttk.Button(groups, text="Operate Selected", command=self.operate_selected)
        button.pack(padx=6)
        self.action_buttons.append(button)

        session_bar = ttk.Frame(root, padding=(0, 8))
        session_bar.grid(row=1, column=0, sticky="ew")
        self.start_button = ttk.Button(session_bar, text="Start Session", command=self.start_session)
        self.start_button.pack(side="left")
        self.stop_button = ttk.Button(session_bar, text="Stop Session", command=self.stop_session)
        self.stop_button.pack(side="left", padx=8)
        self.status_var = tk.StringVar(value="Connect to protocol 5 Mega firmware.")
        ttk.Label(session_bar, textvariable=self.status_var, wraplength=610).pack(side="left")

        log = ttk.LabelFrame(root, text="Recorded Feeder Operations — shared session log", padding=8)
        log.grid(row=2, column=0, sticky="nsew")
        log.rowconfigure(0, weight=1)
        log.columnconfigure(0, weight=1)
        self.table = ttk.Treeview(log, columns=("trial", "feeders", "settings", "source", "time"), show="headings", height=8)
        for name, title, width in (("trial", "Trial", 50), ("feeders", "Feeders", 65),
                                  ("settings", "Cycle / direction", 245), ("source", "Source", 65),
                                  ("time", "Estimated start (PC receipt)", 260)):
            self.table.heading(name, text=title)
            self.table.column(name, width=width, minwidth=40)
        self.table.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(log, orient="vertical", command=self.table.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.table.configure(yscrollcommand=scroll.set)
        self.path_var = tk.StringVar(value="No session file")
        ttk.Label(root, textvariable=self.path_var, wraplength=900).grid(row=3, column=0, sticky="w", pady=5)

    def refresh_ports(self):
        ports = [p.device for p in list_ports.comports()] if list_ports else []
        self.port_box["values"] = ports
        if self.port_var.get() not in ports:
            self.port_var.set(ports[0] if ports else "")

    def browse(self):
        folder = filedialog.askdirectory()
        if folder:
            self.folder_var.set(folder)

    def update_controls(self):
        available = self.protocol_ok and not self.fault and not self.busy and self.pending is None
        for button in self.action_buttons:
            button.configure(state="normal" if available and self.logging else "disabled")
        self.start_button.configure(state="normal" if available and not self.logging else "disabled")
        self.stop_button.configure(state="normal" if self.logging and self.pending is None and (not self.busy or self.fault) else "disabled")
        for widget in self.setting_widgets:
            widget.configure(state="disabled" if self.busy or self.pending else "readonly")

    def connect(self):
        if self.worker:
            if self.logging and not self.stop_session():
                return
            self.worker.stop_event.set()
            self.protocol_ok = False
            self.connect_button.configure(state="disabled")
            self.update_controls()
            return
        if serial is None or not self.port_var.get():
            messagebox.showerror(APP_TITLE, "Select a serial port; PySerial must be installed.")
            return
        self.incoming, self.outgoing = queue.Queue(), queue.Queue()  # Never replay old queued commands.
        self.protocol_ok, self.busy, self.fault = False, True, False
        self.pending = None
        self.handshake_deadline = time.monotonic() + 8
        self.connection_var.set("Connecting / checking firmware...")
        self.worker = SerialWorker(self.port_var.get(), self.incoming, self.outgoing)
        self.worker.start()
        self.connect_button.configure(text="Disconnect")
        self.update_controls()

    def fail(self, reason):
        self.fault = True
        self.pending = None
        self.status_var.set(reason + " Reconnect before further GUI operation.")
        self.update_controls()

    def poll(self):
        for _ in range(100):
            try:
                kind, value, received = self.incoming.get_nowait()
            except queue.Empty:
                break
            if kind == "line":
                try:
                    self.handle_line(value, received)
                except (ValueError, IndexError):
                    self.fail("Malformed Mega response.")
                except OSError as exc:
                    self.fail(f"CSV write failed: {exc}.")
            elif kind == "error":
                self.fail(value)
            elif kind == "disconnected":
                self.protocol_ok, self.busy = False, False
                self.pending = None
                self.stop_session(force=True)
                self.worker = None
                self.connection_var.set("Disconnected")
                self.connect_button.configure(text="Connect", state="normal")
                self.update_controls()
        now = time.monotonic()
        if self.worker and not self.protocol_ok and not self.fault and now > self.handshake_deadline:
            self.fail("No compatible firmware response.")
        if self.pending and now > self.deadline:
            self.fail("Command response timed out; operation outcome is uncertain.")
        if self.protocol_ok and self.busy and not self.fault and self.operation_deadline and now > self.operation_deadline:
            self.fail("Mega completion timed out; operation outcome is uncertain.")
        self.after(30, self.poll)

    def handle_line(self, line, received):
        parts = line.split(",")
        if parts[0] == "FEEDER_MEGA":
            version = int(parts[1])
            if self.protocol_ok and self.logging:
                self.fail("Mega restarted during the session.")
            self.protocol_ok = version == PROTOCOL
            self.connection_var.set(f"Mega protocol {version}" + (" — connected" if self.protocol_ok else " — upload protocol 5"))
            if not self.protocol_ok:
                self.fail("Incompatible Mega firmware.")
        elif not self.protocol_ok:
            return
        elif parts[0] == "BUSY":
            self.busy = True
            self.operation_deadline = time.monotonic() + 5
            if self.pending is None:
                self.status_var.set("Physical operation in progress; waiting for completion.")
        elif parts[0] == "READY":
            if self.pending:
                self.fail("Unexpected READY during a command.")
            else:
                self.busy = False
                if not self.fault:
                    self.status_var.set("Ready. Start a session to enable GUI operation.")
        elif parts[0] == "START":
            row, values = event_row(line, received, self.trial + 1)
            key = (row["source"], row["request_id"], row["mega_start_ms"])
            if key in self.seen:
                return
            self.seen.add(key)
            self.busy = True
            self.operation_deadline = time.monotonic() + 5
            if row["source"] == "GUI":
                if self.pending != (row["request_id"], values):
                    self.fail("Unmatched GUI operation reported by Mega.")
                else:
                    self.pending_started = True
            if self.logging:
                self.writer.writerow(row)
                self.file.flush()
                os.fsync(self.file.fileno())
                self.trial += 1
                settings = "; ".join(f"{i}: {abs(v)/2:g} {'Fwd' if v > 0 else 'Bwd'}" for i, v in enumerate(values, 1) if v)
                self.table.insert("", "end", values=(self.trial, row["feeders"], settings, row["source"], received))
                self.table.yview_moveto(1)
                if not self.fault:
                    self.status_var.set(f"Trial {self.trial}: feeder {row['feeders']} — estimated start recorded.")
        elif parts[0] == "DONE":
            request = int(parts[1])
            if self.pending and request != self.pending[0]:
                self.fail("Completion identifier did not match the pending command.")
                return
            self.busy = False
            if self.pending and request == self.pending[0]:
                if not self.pending_started:
                    self.fail("DONE received without a START event.")
                self.pending = None
        elif parts[0] == "ERROR":
            request = int(parts[1])
            if self.pending and request == self.pending[0]:
                self.pending = None
            if parts[2] == "BUSY":
                self.busy = True
                self.operation_deadline = time.monotonic() + 5
                self.status_var.set("Mega busy; command rejected. Nothing queued.")
            else:
                self.fail("Mega rejected command: " + parts[2])
        self.update_controls()

    def start_session(self):
        if not self.protocol_ok or self.fault or self.busy or self.pending or self.logging:
            return
        if not self.session_var.get().strip() or not self.folder_var.get().strip():
            messagebox.showerror(APP_TITLE, "Enter a session name and save folder.")
            return
        path = Path(self.folder_var.get()).expanduser() / (safe_filename(self.session_var.get()) + ".csv")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            self.file = path.open("x", encoding="utf-8-sig", newline="")
            self.writer = csv.DictWriter(self.file, fieldnames=CSV_FIELDS)
            self.writer.writeheader()
            self.file.flush()
            os.fsync(self.file.fileno())
        except OSError as exc:
            if self.file:
                self.file.close()
            self.file = self.writer = None
            messagebox.showerror(APP_TITLE, f"Cannot create log (use a new session name if it exists):\n{exc}")
            return
        self.logging = True
        self.trial = 0
        self.table.delete(*self.table.get_children())
        self.path_var.set(str(path))
        self.status_var.set("Session active. Each operation produces one row.")
        self.notebook.select(self.control_tab)
        self.update_controls()

    def stop_session(self, force=False):
        if self.logging and (self.busy or self.pending) and not force and not self.fault:
            messagebox.showinfo(APP_TITLE, "Wait for the timed operation to finish. Stop Session does not stop a running motor.")
            return False
        self.logging = False
        if self.file:
            try:
                self.file.close()
            except OSError as exc:
                self.fail(f"Closing CSV failed: {exc}.")
        self.file = self.writer = None
        self.update_controls()
        return True

    def operate_selected(self):
        self.operate(tuple(i for i in (1, 2, 3) if self.selected_vars[i].get()))

    def operate(self, feeders):
        if not self.logging or not self.protocol_ok or self.fault or self.busy or self.pending:
            return
        if not feeders:
            messagebox.showinfo(APP_TITLE, "Select at least one feeder.")
            return
        values = tuple(CYCLES[self.amount_vars[i].get()] * (1 if self.direction_vars[i].get() == "Forward" else -1)
                       if i in feeders else 0 for i in (1, 2, 3))
        request = self.next_id
        self.next_id += 1
        self.pending = (request, values)
        self.pending_started = False
        self.deadline = time.monotonic() + 5
        self.status_var.set("Command sent; waiting for Mega start report...")
        self.outgoing.put((f"FEED,{request}," + ",".join(map(str, values)), time.monotonic() + 1))
        self.update_controls()

    def close(self):
        if self.logging and (self.busy or self.pending) and not self.fault:
            messagebox.showinfo(APP_TITLE, "Wait for the timed operation to finish before closing.")
            return
        self.stop_session(force=True)
        if self.worker:
            self.worker.stop_event.set()
        self.destroy()


if __name__ == "__main__":
    FeederController().mainloop()
