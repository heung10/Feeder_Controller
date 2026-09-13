"""No hardware writes: real GUI handlers fed synthetic Mega messages."""
import csv
import io
import queue
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import feeder_controller as app


class EventTests(unittest.TestCase):
    def test_group_row_and_invalid_messages(self):
        row, codes = app.event_row("START,7,GUI,12345,0,-1,4", "time", 1)
        self.assertEqual(codes, (0, -1, 4))
        self.assertEqual(row["feeders"], "2+3")
        self.assertEqual(row["feeder2_duration_ms"], 600)
        self.assertEqual(row["feeder3_cycles"], 2)
        self.assertEqual(row["feeder2_direction"], "backward")
        for message in ("START,1,GUI,5,0,0,0", "START,1,GUI,5,3,0,0", "START,1,unknown,5,2,0,0"):
            with self.assertRaises(ValueError):
                app.event_row(message, "time", 1)


class GUITests(unittest.TestCase):
    def setUp(self):
        self.gui = app.FeederController()
        self.gui.withdraw()
        self.gui.handle_line("FEEDER_MEGA,5", "time")
        self.gui.handle_line("READY,0", "time")
        self.log = io.StringIO()
        self.gui.file = self.log
        self.gui.writer = csv.DictWriter(self.log, fieldnames=app.CSV_FIELDS)
        self.gui.writer.writeheader()
        self.gui.logging = True
        self.gui.update_controls()
        self.sync_patch = patch.object(app.os, "fsync")
        self.sync_patch.start()
        # StringIO lacks fileno; use a minimal in-memory handle for flush/fsync.
        class Handle:
            def flush(self): pass
            def fileno(self): return -1
        self.gui.file = Handle()

    def tearDown(self):
        self.sync_patch.stop()
        self.gui.destroy()

    def test_pair_single_row_lockout_and_done(self):
        labels = [button.cget("text") for button in self.gui.action_buttons]
        self.assertNotIn("Operate 2 + 3", labels)
        self.assertEqual(labels.count("Operate Selected"), 1)
        self.gui.amount_vars[2].set("½ cycle · 600 ms")
        self.gui.direction_vars[2].set("Backward")
        self.gui.amount_vars[3].set("2 cycles · 2400 ms")
        self.gui.operate_selected()
        command, expires = self.gui.outgoing.get_nowait()
        self.assertEqual(command, "FEED,1,0,-1,4")
        self.assertGreater(expires, time.monotonic())
        self.gui.operate((1,))
        self.assertTrue(self.gui.outgoing.empty())
        self.assertEqual(len(self.gui.table.get_children()), 0)
        self.gui.handle_line("BUSY,1", "time")
        self.gui.handle_line("START,1,GUI,100,0,-1,4", "time")
        self.gui.handle_line("START,1,GUI,100,0,-1,4", "time")
        self.assertEqual(len(self.gui.table.get_children()), 1)
        self.assertTrue(self.gui.busy)
        self.gui.handle_line("DONE,1", "time")
        self.assertIsNone(self.gui.pending)
        self.assertFalse(self.gui.busy)
        rows = list(csv.DictReader(io.StringIO(self.log.getvalue())))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["feeders"], "2+3")

    def test_physical_and_tabs_share_table(self):
        table = self.gui.table
        self.gui.handle_line("BUSY,8", "time")
        self.gui.handle_line("START,8,physical,1000,2,0,0", "time")
        self.gui.notebook.select(self.gui.control_tab)
        self.assertIs(self.gui.table, table)
        self.assertEqual(len(table.get_children()), 1)
        self.gui.handle_line("DONE,8", "time")
        self.assertFalse(self.gui.busy)

    def test_wrong_version_disables_commands(self):
        self.gui.logging = False
        self.gui.handle_line("FEEDER_MEGA,4", "time")
        self.gui.logging = True
        self.gui.operate((1,))
        self.assertTrue(self.gui.outgoing.empty())
        self.assertTrue(self.gui.fault)

    def test_unmatched_completion_and_missing_start_fail_closed(self):
        self.gui.operate((1,))
        self.gui.outgoing.get_nowait()
        self.gui.handle_line("DONE,99", "time")
        self.assertTrue(self.gui.fault)
        self.assertEqual(len(self.gui.table.get_children()), 0)

    def test_busy_watchdog_disables_commands(self):
        self.gui.handle_line("BUSY,8", "time")
        self.gui.operation_deadline = time.monotonic() - 1
        self.gui.poll()
        self.assertTrue(self.gui.fault)
        self.gui.operate((1,))
        self.assertTrue(self.gui.outgoing.empty())

    def test_fault_blocks_retry_and_busy_rejection_does_not_queue(self):
        self.gui.operate((1,))
        self.gui.outgoing.get_nowait()
        self.gui.handle_line("ERROR,1,BUSY", "time")
        self.assertTrue(self.gui.busy)
        self.assertIsNone(self.gui.pending)
        self.gui.operate((2,))
        self.assertTrue(self.gui.outgoing.empty())
        self.gui.handle_line("DONE,9", "time")
        self.gui.fail("timeout")
        self.gui.operate((2,))
        self.assertTrue(self.gui.outgoing.empty())


if __name__ == "__main__":
    unittest.main()
