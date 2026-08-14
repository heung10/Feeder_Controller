"""Passive Windows logger for physical Arduino Mega feeder activations."""

from __future__ import annotations

import csv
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


APP_TITLE = "Feeder Event Logger"
BAUD_RATE = 115200
CSV_FIELDS = ["trial_index", "feeder", "estimated_operating_time", "mega_millis"]


def timestamp() -> str:
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def safe_filename(value: str) -> str:
    cleaned = "".join(c if c.isalnum() or c in "-_" else "_" for c in value.strip())
    return cleaned.strip("_") or "feeder_session"


def resource_path(relative_path: str) -> Path:
    """Locate bundled assets both in source and in a PyInstaller executable."""
    bundle_root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return bundle_root / relative_path


class SerialWorker(threading.Thread):
    def __init__(self, port: str, incoming: queue.Queue):
        super().__init__(daemon=True)
        self.port = port
        self.incoming = incoming
        self.stop_event = threading.Event()

    def run(self) -> None:
        connection = None
        try:
            connection = serial.Serial(self.port, BAUD_RATE, timeout=0.1, write_timeout=1)
            time.sleep(2.0)  # Mega usually resets when its serial port opens.
            self.incoming.put(("connected", self.port))

            while not self.stop_event.is_set():
                line = connection.readline()
                if line:
                    self.incoming.put(("line", line.decode("ascii", errors="replace").strip()))
        except Exception as exc:
            self.incoming.put(("serial_error", str(exc)))
        finally:
            if connection is not None and connection.is_open:
                connection.close()
            self.incoming.put(("disconnected", self.port))

    def stop(self) -> None:
        self.stop_event.set()


class FeederLogger(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(APP_TITLE)
        try:
            self._window_icon = tk.PhotoImage(file=resource_path("assets/sunflower_seed.png"))
            self.iconphoto(True, self._window_icon)
        except tk.TclError:
            self._window_icon = None
        self.geometry("700x520")
        self.minsize(640, 460)

        self.incoming: queue.Queue = queue.Queue()
        self.worker: SerialWorker | None = None
        self.device_ready = False
        self.logging = False
        self.csv_file = None
        self.csv_writer: csv.DictWriter | None = None
        self.csv_path: Path | None = None
        self.trial_index = 0

        self._build_ui()
        self.refresh_ports()
        self.after(50, self._poll_messages)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_ui(self) -> None:
        root = ttk.Frame(self, padding=12)
        root.pack(fill="both", expand=True)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(3, weight=1)

        connection = ttk.LabelFrame(root, text="Arduino Mega", padding=10)
        connection.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        connection.columnconfigure(1, weight=1)

        ttk.Label(connection, text="Serial port").grid(row=0, column=0, sticky="w")
        self.port_var = tk.StringVar()
        self.port_box = ttk.Combobox(connection, textvariable=self.port_var, state="readonly")
        self.port_box.grid(row=0, column=1, sticky="ew", padx=8)
        ttk.Button(connection, text="Refresh", command=self.refresh_ports).grid(row=0, column=2)
        self.connect_button = ttk.Button(connection, text="Connect", command=self.toggle_connection)
        self.connect_button.grid(row=0, column=3, padx=(8, 0))
        self.connection_var = tk.StringVar(value="Disconnected")
        ttk.Label(connection, textvariable=self.connection_var).grid(
            row=1, column=0, columnspan=4, sticky="w", pady=(8, 0)
        )

        session = ttk.LabelFrame(root, text="Log file", padding=10)
        session.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        session.columnconfigure(1, weight=1)

        self.session_var = tk.StringVar(value=datetime.now().strftime("feeder_%Y%m%d_%H%M%S"))
        self.output_var = tk.StringVar(value=str(Path.home() / "Documents" / "FeederData"))
        ttk.Label(session, text="Session name").grid(row=0, column=0, sticky="w")
        ttk.Entry(session, textvariable=self.session_var).grid(row=0, column=1, columnspan=2, sticky="ew", padx=(8, 0))
        ttk.Label(session, text="Save folder").grid(row=1, column=0, sticky="w", pady=(8, 0))
        ttk.Entry(session, textvariable=self.output_var).grid(row=1, column=1, sticky="ew", padx=8, pady=(8, 0))
        ttk.Button(session, text="Browse", command=self.choose_output).grid(row=1, column=2, pady=(8, 0))

        controls = ttk.Frame(root)
        controls.grid(row=2, column=0, sticky="ew", pady=(0, 8))
        self.start_button = ttk.Button(controls, text="Start logging", command=self.start_logging)
        self.start_button.pack(side="left")
        self.stop_button = ttk.Button(controls, text="Stop logging", command=self.stop_logging, state="disabled")
        self.stop_button.pack(side="left", padx=8)
        self.status_var = tk.StringVar(value="Connect the Mega, then start logging.")
        ttk.Label(controls, textvariable=self.status_var).pack(side="left", padx=12)

        events = ttk.LabelFrame(root, text="Recorded feeder operations", padding=10)
        events.grid(row=3, column=0, sticky="nsew")
        events.columnconfigure(0, weight=1)
        events.rowconfigure(0, weight=1)

        self.table = ttk.Treeview(
            events,
            columns=("trial", "feeder", "time"),
            show="headings",
            height=12,
        )
        self.table.heading("trial", text="Trial")
        self.table.heading("feeder", text="Feeder")
        self.table.heading("time", text="Estimated operating time")
        self.table.column("trial", width=80, anchor="center")
        self.table.column("feeder", width=80, anchor="center")
        self.table.column("time", width=400)
        self.table.grid(row=0, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(events, orient="vertical", command=self.table.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.table.configure(yscrollcommand=scrollbar.set)

        ttk.Label(
            root,
            text="One row is saved when the Nano is expected to begin running its motor.",
        ).grid(row=4, column=0, sticky="w", pady=(8, 0))

    def refresh_ports(self) -> None:
        if list_ports is None:
            self.connection_var.set("PySerial is not installed")
            return
        ports = [port.device for port in list_ports.comports()]
        self.port_box["values"] = ports
        if ports and self.port_var.get() not in ports:
            self.port_var.set(ports[0])
        elif not ports:
            self.port_var.set("")

    def choose_output(self) -> None:
        folder = filedialog.askdirectory(initialdir=self.output_var.get() or str(Path.home()))
        if folder:
            self.output_var.set(folder)

    def toggle_connection(self) -> None:
        if self.worker is not None:
            if self.logging:
                self.stop_logging()
            self.worker.stop()
            self.device_ready = False
            self.connection_var.set("Disconnecting...")
            return
        if serial is None:
            messagebox.showerror(APP_TITLE, "PySerial is missing. Use the packaged executable.")
            return
        port = self.port_var.get()
        if not port:
            messagebox.showerror(APP_TITLE, "Select the Mega's serial port.")
            return
        self.connect_button.configure(state="disabled")
        self.connection_var.set(f"Opening {port}...")
        self.worker = SerialWorker(port, self.incoming)
        self.worker.start()

    def _poll_messages(self) -> None:
        while True:
            try:
                kind, value = self.incoming.get_nowait()
            except queue.Empty:
                break
            if kind == "connected":
                self.connection_var.set(f"Connected to {value}; checking firmware...")
                self.connect_button.configure(text="Disconnect", state="normal")
            elif kind == "line":
                self._handle_line(value)
            elif kind == "serial_error":
                messagebox.showerror(APP_TITLE, f"Serial error:\n{value}")
            elif kind == "disconnected":
                if self.logging:
                    self.stop_logging(reason="Connection lost")
                self.worker = None
                self.device_ready = False
                self.connection_var.set("Disconnected")
                self.connect_button.configure(text="Connect", state="normal")
        self.after(50, self._poll_messages)

    def _handle_line(self, line: str) -> None:
        parts = line.split(",")
        if parts[0] == "FEEDER_MEGA" and len(parts) >= 3:
            self.device_ready = True
            self.connection_var.set(f"Mega ready (protocol {parts[1]})")
            self.status_var.set("Ready to start logging.")
            return

        if parts[0] != "FEEDER_OPERATE" or len(parts) != 3:
            return
        try:
            feeder = int(parts[1])
            mega_millis = int(parts[2])
        except ValueError:
            return
        if feeder not in (1, 2) or not self.logging:
            return

        self.trial_index += 1
        operating_time = timestamp()
        row = {
            "trial_index": self.trial_index,
            "feeder": feeder,
            "estimated_operating_time": operating_time,
            "mega_millis": mega_millis,
        }
        self.csv_writer.writerow(row)
        self.csv_file.flush()
        self.table.insert("", "end", values=(self.trial_index, feeder, operating_time))
        self.table.yview_moveto(1.0)
        self.status_var.set(f"Recorded trial {self.trial_index}: feeder {feeder}")

    def start_logging(self) -> None:
        if not self.device_ready:
            messagebox.showerror(APP_TITLE, "Connect to the updated Mega firmware first.")
            return
        if not self.session_var.get().strip():
            messagebox.showerror(APP_TITLE, "Enter a session name.")
            return
        folder = Path(self.output_var.get()).expanduser()
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            messagebox.showerror(APP_TITLE, f"Cannot create the save folder:\n{exc}")
            return
        path = folder / f"{safe_filename(self.session_var.get())}.csv"
        if path.exists() and not messagebox.askyesno(APP_TITLE, f"Replace this existing log?\n\n{path}"):
            return
        try:
            self.csv_file = path.open("w", newline="", encoding="utf-8-sig")
            self.csv_writer = csv.DictWriter(self.csv_file, fieldnames=CSV_FIELDS)
            self.csv_writer.writeheader()
            self.csv_file.flush()
        except OSError as exc:
            messagebox.showerror(APP_TITLE, f"Cannot create the CSV file:\n{exc}")
            self.csv_file = None
            self.csv_writer = None
            return

        self.csv_path = path
        self.trial_index = 0
        for item in self.table.get_children():
            self.table.delete(item)
        self.logging = True
        self.start_button.configure(state="disabled")
        self.stop_button.configure(state="normal")
        self.status_var.set("Logging—operate the physical feeder buttons.")

    def stop_logging(self, reason: str = "Logging stopped") -> None:
        if not self.logging:
            return
        self.logging = False
        if self.csv_file is not None:
            self.csv_file.close()
        self.csv_file = None
        self.csv_writer = None
        self.start_button.configure(state="normal")
        self.stop_button.configure(state="disabled")
        self.status_var.set(f"{reason}. Saved {self.trial_index} trials to {self.csv_path}")

    def _on_close(self) -> None:
        if self.logging:
            self.stop_logging()
        if self.worker is not None:
            self.worker.stop()
        self.destroy()


if __name__ == "__main__":
    FeederLogger().mainloop()
