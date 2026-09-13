# Three-feeder controller — protocol 5

Manual Windows GUI and Mega/Nano firmware for three feeders. One cycle means
1,200 ms of motor drive, not a sensor-measured revolution. Options are half
(600 ms), one (1,200 ms), and two cycles (2,400 ms), forward or backward.
Each GUI operation can activate one feeder, the 2+3 pair, or any selected group.
Physical switches remain available: hold 500 ms for forward, one cycle.

## Wiring

| Feeder | Mega physical switch | Mega command → Nano D6 | Mega direction → Nano D7 |
|---|---:|---:|---:|
| 1 | 2 | 8 | 9 |
| 2 | 3 | 10 | 11 |
| 3 | 4 | 12 | 13 |

Switches connect their input to GND. All controllers share a ground.
The shared 100 ms TTL output is now **Mega pin 7**.
Nano motor driver outputs remain **D3 (IN1)** and **D2 (IN2)**.
The second feeder wire is now a direction input, not feedback.

Mega command and direction pins only drive LOW or become high impedance.
No Mega 5V pull-ups are enabled on these six lines. Each Nano uses its own
INPUT_PULLUP voltage. This permits the intended 5V Every / 3.3V ESP32 mix
without Mega actively driving 5V onto ESP32 inputs, provided no other 5V source
is connected to those lines. A shared-ground connection is still required.
Internal pull-ups and 5–10 m cables have not been validated electrically; test
the actual cable and powered motor environment before experiments.

## Upload all firmware before using the new GUI

This protocol is incompatible with the former 500 ms trigger firmware.
Disconnect motor power while uploading and rewiring. Update all boards before
performing a powered feeder test; do not mix old Mega/new Nano or vice versa.

1. Mega: open `Arduino/feeder_host_mega/feeder_host_mega.ino`, select Mega 2560,
   and upload through Arduino IDE.
2. Every: open `Arduino/feeder_node_nano/feeder_node_nano.ino`, select Nano Every
   from Arduino megaAVR Boards, and upload to each Every.
3. ESP32: use that **same Nano sketch**, select Arduino Nano ESP32. The code uses
   the board's `D2`, `D3`, `D6`, `D7` aliases, preserving physical pins for either
   supported IDE pin-numbering mode.
4. If a feeder's motor polarity is reversed, change `INVERT_MOTOR` in its Nano
   sketch to `true` and upload to that feeder. Default forward is D3 HIGH/D2 LOW.
5. Leave the separate `feeder_node_nano_test` sketch alone: it is an old startup
   motor test, not the firmware for this controller.

## Windows application

Run `app/dist/FeederController_3Feeders.exe`, the only current GUI executable.

In Session Setup, select the Mega COM port, Connect, then choose a new session
name and save folder. The application requires protocol 5 and an idle Mega.
Start Session opens Feeder Control. The table and Start/Stop Session controls
remain visible below both tabs.

```text
┌───────────────────────────────────┐
│    Feeder 3          Feeder 2      │
│                                   │
│             Feeder 1              │
└───────────────────────────────────┘
```

Each card has cycle, direction, selection, and individual operation controls.
**Operate Selected** operates the checked feeders using each feeder's current settings.
Feeders 2 and 3 are selected by default. There is no automatic schedule.
Changes to dropdowns are local until Operate is clicked.

The GUI and Mega reject overlapping operations until the longest commanded run
plus 200 ms cooldown finishes. Physical presses while busy are consumed rather
than queued. Hold/release a physical switch again to request another operation.
Stop Session closes the log; it does not interrupt a motor already running.
There is no remote emergency-stop command in this pulse protocol. Nano stops
itself after its selected duration (at most 2,400 ms). A disconnected/failed
driver or hardware fault is not covered by that software limit.

## Pulse protocol / timing

| Command LOW width | Accepted width at Nano | Motor drive time |
|---|---|---|
| 50 ms | 40–60 ms | 600 ms |
| 100 ms | 90–110 ms | 1,200 ms |
| 150 ms | 140–160 ms | 2,400 ms |

Direction HIGH/released = forward; LOW = backward. Mega sets direction before
the command pulse. For a group it starts different-width pulses at different
times so they **end together**. The longest pulse plus 10 ms direction setup
sets the nominal preparation delay (60/110/160 ms).

Nano checks for 50 ms idle HIGH before arming. It measures LOW width and requires
3 ms stable HIGH at the end before driving the motor. Invalid widths, direction
changes during reception, interrupted releases, and LOW longer than 170 ms are
discarded. All commands during rotation are ignored; a new stable idle period
is required afterward. These filters do not prove noise immunity on long cables.

Mega releases the group command lines, captures millis(), and emits TTL before
serial reporting. Nano motor drive starts nominally about 3 ms later, plus loop
and electrical delays. There is no feeder feedback: TTL, START, and DONE are
**command/estimated events**, not proof of motion or food delivery. Reverse
rotation is not guaranteed to be a food-free or acoustically identical control;
check the particular screw mechanism before using it experimentally.

## CSV

One Mega START event = one row, including a simultaneous group. Clicking a GUI
button, rejected commands, BUSY and DONE do not create rows. CSV stores:

- Trial index, request ID, source (GUI/physical), and feeders (e.g. `2+3`).
- `estimated_start_time`: PC wall-clock at serial event receipt, including USB
  transport delay; local ISO timestamp with UTC offset.
- `mega_start_ms`: Mega clock at command release; resets when Mega resets.
- `timing_basis`, and each feeder's cycles, direction, duration_ms (blank if inactive).

Settings in the row come from the Mega event, not current GUI dropdown values.
The CSV is flushed and synchronized after each row. Existing session files are
never overwritten. Keep the CSV closed in Excel while logging. Disk write errors
disable GUI commands; a fault may leave the latest event absent from the file.
Timeouts do not trigger retries; reconnect and inspect the system before reuse.

## PC ↔ Mega serial protocol (115200 baud, newline terminated)

```text
HELLO
FEEDER_MEGA,5
READY,0

FEED,1,0,-1,4
BUSY,1
START,1,GUI,12345,0,-1,4
DONE,1
```

FEED fields: request ID (1–1,000,000,000), f1, f2, f3.
Amount codes: 0=off, ±1=half, ±2=one, ±4=two; sign sets direction.
Physical events have `physical` source and their own request counter.
`ERROR,<request id>,<reason>` rejects a command. STATUS returns READY or BUSY.
Only HELLO, STATUS, and FEED are supported; original `FEED,1` commands are invalid.

## Build and verification

Install Python 3.12 (including Tk), then run `app/build_exe.bat`. Dependencies
are installed in `app/.venv312`. The new exe name is fixed to
`FeederController_3Feeders.exe`; the sunflower icon is bundled. Build fails early
if Tcl cannot initialize instead of silently packaging an unusable GUI.

GUI handler tests (no serial connection or motor activation):

```powershell
app/.venv312/Scripts/python.exe -m unittest discover -s tests -p test_controller.py -v
```

`tests/run_firmware_tests.bat` uses installed Visual Studio 18 C++ tools and runs
the actual Mega and Nano source with a host Arduino shim. It tests mixed simultaneous
durations/directions, TTL timing, busy rejection, held buttons, invalid/noisy pulses,
and clock rollover. Installed Arduino cores are also used to compile Mega, Every,
and ESP32 firmware. These checks do not replace measuring actual trigger pulses
and testing motors on the installed wiring.
