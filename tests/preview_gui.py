"""Render the control tab for visual review without connecting any hardware."""
import sys
from pathlib import Path
from PIL import ImageGrab

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "app"))
from feeder_controller import FeederController

gui = FeederController()
gui.notebook.select(gui.control_tab)
gui.update()
gui.lift()
gui.update()
def capture():
    box = (gui.winfo_rootx(), gui.winfo_rooty(),
           gui.winfo_rootx() + gui.winfo_width(), gui.winfo_rooty() + gui.winfo_height())
    (root / "build").mkdir(exist_ok=True)
    ImageGrab.grab(bbox=box).save(root / "build" / "gui_preview.png")
    gui.destroy()
gui.after(700, capture)
gui.mainloop()
