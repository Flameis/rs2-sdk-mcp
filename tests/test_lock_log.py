"""Lease file writes survive a reader holding the file open (PermissionError on os.replace), and the editor log
follows Launch_2.log when Launch.log was still locked at start. Offline.

    python -I tests/test_lock_log.py
"""
import os, shutil, sys, tempfile, time, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rs2mcp import editor as ed, lock


class RetryTests(unittest.TestCase):
    def test_permission_errors_are_retried(self):
        calls = []
        def flaky():
            calls.append(1)
            if len(calls) < 3: raise PermissionError(5, 'Access is denied')
            return 'done'
        self.assertEqual(lock._retry(flaky, wait=0), 'done'); self.assertEqual(len(calls), 3)

    def test_the_last_failure_is_raised(self):
        def never(): raise PermissionError(5, 'Access is denied')
        with self.assertRaises(PermissionError): lock._retry(never, tries=3, wait=0)

    def test_write_read_clear_round_trip(self):
        tmp = tempfile.mkdtemp(); saved = lock.PATH
        try:
            lock.PATH = os.path.join(tmp, 'editor-lock.json')
            self.assertIsNone(lock._read())
            lock._write({'owner_pid': 1}); self.assertEqual(lock._read(), {'owner_pid': 1})
            lock._clear(); self.assertIsNone(lock._read()); lock._clear()
        finally:
            lock.PATH = saved; shutil.rmtree(tmp, ignore_errors=True)


class LogPathTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.saved = (ed.env.LOGS, ed.editor_pids, dict(ed._state))
        ed.env.LOGS = lambda: self.tmp; ed.editor_pids = lambda: []
        ed._state.update(log=None, pid=None)

    def tearDown(self):
        ed.env.LOGS, ed.editor_pids, st = self.saved; ed._state.clear(); ed._state.update(st)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def touch(self, name, age):
        p = os.path.join(self.tmp, name)
        open(p, 'w').close(); t = time.time() - age; os.utime(p, (t, t)); return p

    def test_no_log_yet_names_launch_log(self):
        self.assertEqual(ed.log_path(), os.path.join(self.tmp, 'Launch.log'))

    def test_the_newest_launch_log_is_taken(self):
        self.touch('Launch.log', 600); new = self.touch('Launch_2.log', 5)
        self.touch('Launch-backup-2026.11.30-01.00.00.log', 0)       # backups are never the live log
        self.assertEqual(ed.log_path(), new)

    def test_a_cached_log_of_the_running_editor_wins(self):
        old = self.touch('Launch.log', 600); self.touch('Launch_2.log', 5)
        ed._state.update(log=old, pid=7); ed.editor_pids = lambda: [7]
        self.assertEqual(ed.log_path(), old)


if __name__ == '__main__':
    unittest.main()
