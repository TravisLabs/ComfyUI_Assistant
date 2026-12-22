import os
import tempfile
import threading
import unittest
from unittest.mock import patch

import console
import debug


class DebugLockingTest(unittest.TestCase):
    def test_concurrent_log_and_rotate_do_not_drop_or_corrupt(self):
        with tempfile.TemporaryDirectory() as tmp:
            log_path = os.path.join(tmp, "debug.log")
            with patch.object(debug, "LOG_PATH", log_path), \
                    patch.object(debug, "_enabled", return_value=True), \
                    patch.object(debug, "_limit", side_effect=lambda name, default=0: 200 if name == "debug_max_file_bytes" else default):
                errors = []

                def writer(worker_id):
                    try:
                        for i in range(40):
                            debug.log("cat", f"w{worker_id}-{i}")
                    except Exception as exc:
                        errors.append(exc)

                threads = [threading.Thread(target=writer, args=(w,)) for w in range(4)]
                for thread in threads:
                    thread.start()
                for thread in threads:
                    thread.join()

                self.assertEqual(errors, [])
                self.assertTrue(os.path.exists(log_path))
                import json
                parsed = []
                for path in (log_path + ".1", log_path):
                    if os.path.exists(path):
                        with open(path, "r", encoding="utf-8") as handle:
                            for line in handle:
                                parsed.append(json.loads(line))
                self.assertGreater(len(parsed), 0)
                self.assertTrue(all(item["category"] == "cat" for item in parsed))
                debug.clear()
                self.assertFalse(os.path.exists(log_path))
                self.assertFalse(os.path.exists(log_path + ".1"))


class ConsoleRecentTest(unittest.TestCase):
    def test_recent_reports_total_before_truncation(self):
        entries = [{"t": str(i), "m": f"line {i}"} for i in range(5)]
        result = console.recent(lines=2, entries=entries)
        self.assertEqual(result["total"], 5)
        self.assertEqual([line["m"] for line in result["lines"]], ["line 3", "line 4"])

    def test_ring_buffers_resize_on_limit_change(self):
        original_events = debug._events
        original_console = console._buffer
        try:
            debug._events = None
            with patch.object(debug, "_limit", return_value=5):
                buf = debug._buffer()
                buf.extend({"i": i} for i in range(5))
            with patch.object(debug, "_limit", return_value=2):
                resized = debug._buffer()
            self.assertEqual(resized.maxlen, 2)
            self.assertEqual([item["i"] for item in resized], [3, 4])
            with patch.object(debug, "_limit", return_value=0):
                unbounded = debug._buffer()
            self.assertIsNone(unbounded.maxlen)
            self.assertEqual([item["i"] for item in unbounded], [3, 4])

            console._buffer = None
            with patch.object(console, "_limit", return_value=4):
                cbuf = console._entries()
                cbuf.extend({"t": "", "m": str(i)} for i in range(4))
            with patch.object(console, "_limit", return_value=2):
                cresized = console._entries()
            self.assertEqual(cresized.maxlen, 2)
            self.assertEqual([item["m"] for item in cresized], ["2", "3"])
        finally:
            debug._events = original_events
            console._buffer = original_console


if __name__ == "__main__":
    unittest.main()
