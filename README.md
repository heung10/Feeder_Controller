# Feeder Event Logger

This application passively records operation of the two physical feeder buttons
connected to the Arduino Mega. It does not schedule trials or activate feeders
from the computer.

The Mega feeder-driving code retains the original blocking structure. Serial
logging is added only after the original 500 ms feeder trigger delay.

Each physical feeder activation creates exactly one CSV row:

```csv
trial_index,feeder,estimated_operating_time,mega_millis
1,2,2026-08-04T15:20:31.425-04:00,18243
2,1,2026-08-04T15:20:48.117-04:00,34935
```

## Meaning of operating time

The Nano has no feedback wire. The Mega therefore reports the time when it has
held the Nano trigger low for 500 ms. Based on the Nano firmware, this is when
the Nano is expected to start its motor. It does not prove that the motor moved
or that a pellet was delivered.

`estimated_operating_time` is the Windows timestamp when the application receives
this event. `mega_millis` is the same event measured using the Mega's internal
clock. The Mega clock resets whenever the Mega resets.

## Install the firmware

1. Connect the Arduino Mega by USB.
2. Open `Arduino/feeder_host_mega/feeder_host_mega.ino` in Arduino IDE.
3. Select **Arduino Mega or Mega 2560** and the Mega's COM port.
4. Upload the firmware.
5. Close Arduino IDE's Serial Monitor.

The existing Nano firmware does not need to change.

## Run the logger

1. Open `app/dist/FeederController.exe`.
2. Select the Mega's COM port and click **Connect**.
3. Wait for **Mega ready (protocol 2)**.
4. Enter a session name and select the save folder.
5. Click **Start logging**.
6. Operate either physical feeder button normally.
7. Click **Stop logging** when the session is finished.

Do not open the CSV in Excel while logging because Excel may lock the file.

## Build the executable again

Install Python 3.12, then double-click `app/build_exe.bat`. The build script
creates `app/dist/FeederController.exe`.

The application and executable icon use `app/assets/sunflower_seed.png` and
`app/assets/sunflower_seed.ico`.
