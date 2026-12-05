"""Hidden mode belongs to one editor process: the hider never touches an editor the user launched, and hidden mode
ends when its editor exits or is stopped. Offline (no editor; win32 and the lock are stubbed).

    python -I tests/test_hider.py
"""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rs2mcp import editor as ed


class HiderTests(unittest.TestCase):
    def setUp(self):
        self.pids = [100]; self.hidden = []
        self.saved = (ed.editor_pids, ed.hide_windows, ed.lock.held_by_other, dict(ed._state), dict(ed._hider))
        ed.editor_pids = lambda: list(self.pids)
        ed.hide_windows = lambda p: self.hidden.append(p) or ['window of %d' % p]
        ed.lock.held_by_other = lambda: False

    def tearDown(self):
        ed.editor_pids, ed.hide_windows, ed.lock.held_by_other, st, hd = self.saved
        ed._state.clear(); ed._state.update(st); ed._hider.clear(); ed._hider.update(hd)

    def test_only_the_hidden_editor_is_hidden(self):
        ed.set_hidden(100, True)
        self.pids = [100, 200]                     # the user launches a second editor from the SDK frontend
        ed.hider_tick(); ed.hider_tick()
        self.assertEqual(self.hidden, [100, 100])
        self.assertTrue(ed.hiding(100)); self.assertFalse(ed.hiding(200))
        self.assertEqual(ed.rehide(200), [])

    def test_hidden_mode_ends_when_its_editor_exits(self):
        ed.set_hidden(100, True)
        self.pids = [200]                          # ours exited; the user's editor is running
        self.assertEqual(ed.hider_tick(), [])
        self.assertFalse(ed._state['hidden']); self.assertIsNone(ed._state['hidden_pid'])
        self.pids = [200, 300]
        ed.hider_tick()
        self.assertEqual(self.hidden, [])

    def test_off_and_paused_and_driven_elsewhere_hide_nothing(self):
        ed.hider_tick(); self.assertEqual(self.hidden, [])
        ed.set_hidden(100, True)
        ed._hider['paused'] = 1; ed.hider_tick(); ed._hider['paused'] = 0
        ed.lock.held_by_other = lambda: True; ed.hider_tick()
        self.assertEqual(self.hidden, [])
        self.assertTrue(ed.hiding(100))            # still on: the other process may let go

    def test_set_hidden_without_a_process_is_off(self):
        ed.set_hidden(None, True)
        self.assertFalse(ed._state['hidden']); self.assertFalse(ed.hiding(None))


if __name__ == '__main__':
    unittest.main()
