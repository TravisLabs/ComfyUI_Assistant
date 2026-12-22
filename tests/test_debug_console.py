import os
import tempfile
import threading
import unittest
from unittest.mock import patch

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
                debug.clear()
                self.assertFalse(os.path.exists(log_path))
                self.assertFalse(os.path.exists(log_path + ".1"))


if __name__ == "__main__":
    unittest.main()
