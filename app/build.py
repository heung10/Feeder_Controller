"""Reproducible entry point used by build_exe.bat. Run with the build venv."""
from pathlib import Path
import os
import subprocess
import sys
import tkinter

root = Path(__file__).resolve().parent
os.chdir(root)
# Fail before packaging if Tk is unavailable; never ship an executable missing GUI.
probe = tkinter.Tcl()
print("Tcl:", probe.call("info", "patchlevel"))
subprocess.run([
    sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile", "--windowed",
    "--name", "FeederController_3Feeders", "--icon", "assets/sunflower_seed.ico",
    "--add-data", "assets/sunflower_seed.png;assets", "feeder_controller.py",
], check=True)
print("Executable:", root / "dist" / "FeederController_3Feeders.exe")
