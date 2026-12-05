"""The running SDK editor (VNEditor.exe editor): finding it, typing into its command box, dialogs, menus, waiting."""
import os, re, time
from . import env, proc, win32, lock
from .protocol import ToolError

MAIN_TITLE = 'Unreal Editor for Rising Storm 2'
COMMAND_COMBO_ID = 18248
# hidden / hidden_pid: hidden mode belongs to one editor process, the one this server started or was told to hide.
# The hider never touches any other editor (one the user launched from the SDK frontend stays as it is) and hidden
# mode ends when that process exits or is stopped.
_state = {'log': None, 'pid': None, 'hidden': False, 'hidden_pid': None}


def set_hidden(p, on):
    """Turns hidden mode on for editor process p, or off."""
    _state['hidden'] = bool(on and p)
    _state['hidden_pid'] = p if _state['hidden'] else None


def hiding(p):
    """True if hidden mode is on for editor process p."""
    return bool(_state['hidden'] and p and _state.get('hidden_pid') == p)


def editor_pids():
    """Editor processes with a main window (commandlet runs have none)."""
    out = []
    for pid, _ in win32.processes('VNEditor.exe'):
        if main_window(pid): out.append(pid)
    return out


def main_window(pid):
    """The editor's main window, shown or hidden."""
    for h in win32.top_windows(pid, visible=False):
        if MAIN_TITLE in win32.text(h): return h
    return None


QUESTION_BUTTONS = {'yes', 'no', 'ok', 'replace', 'replace all', 'keep', 'keep all', 'retry', 'ignore', 'abort', 'save', "don't save"}


def is_question(h):
    """A dialog someone has to answer (has Yes/No/OK/Replace/... buttons). Progress windows ("Please Wait...",
    "Building Map...") and result windows (Map Check) are not."""
    if not win32.is_dialog(h): return False
    t = win32.text(h)
    if t.startswith(('Please Wait', 'Building')) or t in ('Map Check', 'Lighting Results', 'Lighting Build Info'): return False
    labels = {win32.text(c).replace('&', '').strip().lower() for c in win32.children(h) if win32.cls(c) == 'Button'}
    return bool(labels & QUESTION_BUTTONS)


def hide_windows(p):
    """Hides the editor's visible top-level windows except dialogs waiting for an answer (hiding one of those would
    leave the editor stuck with nothing on screen). Returns the titles hidden."""
    out = []
    if _state.get('busy'): return out                  # a save or its garbage collection is running: send nothing
    for h in win32.top_windows(p):                     # visible ones
        if is_question(h): continue
        # Progress windows appear while the editor pumps messages inside a long operation; hiding one sends it
        # messages that would run inside that operation, so leave them (they close by themselves).
        if win32.text(h).startswith(('Please Wait', 'Saving', 'Loading', 'Building')): continue
        # A window shown invisibly for a capture (by this or another process) must stay shown; it cannot be seen.
        if win32.is_capture_window(h) or win32.offscreen(h): continue
        win32.hide(h); out.append(win32.text(h))
    return out


def viewport(p):
    """The largest visible leaf child of the main window: the perspective viewport (with the default layout)."""
    m = main_window(p); best, area = None, 0
    for c in win32.children(m):
        if not win32.u32.IsWindowVisible(c) or win32.children(c): continue
        _, _, w, h = win32.rect(c)
        if w * h > area: best, area = c, w * h
    return best


def rehide(p):
    """In hidden mode, hide windows a command opened (Kismet, result windows)."""
    if hiding(p): time.sleep(0.3); return hide_windows(p)
    return []


_hider = {'thread': None, 'paused': 0}


def hider_tick():
    """One pass of the hider: hide the hidden editor's new windows; end hidden mode once that editor is gone."""
    if not _state['hidden'] or _hider['paused']: return []
    p = _state.get('hidden_pid')
    if not p or p not in editor_pids():
        set_hidden(None, False); return []
    if lock.held_by_other(): return []              # another process drives this editor
    return hide_windows(p)


def start_hider():
    """While hidden mode is on, hide the windows of the hidden editor as they appear (progress, Kismet, result
    windows), every 0.3 s. Other editor processes are never touched; once the hidden one exits, hidden mode ends."""
    import threading
    if _hider['thread'] and _hider['thread'].is_alive(): return
    def loop():
        while True:
            time.sleep(0.3)
            try: hider_tick()
            except Exception: pass
    _hider['thread'] = threading.Thread(target=loop, daemon=True); _hider['thread'].start()


class paused_hider:
    """with paused_hider(): ...  (lets a window be shown, e.g. off-screen for a capture)"""
    def __enter__(self): _hider['paused'] += 1
    def __exit__(self, *a): _hider['paused'] -= 1


def guard(purpose=''):
    """The running editor's pid, after taking (or refreshing) the editor lease for this process. Raises if another
    process holds the lease. Every tool that sends the editor input goes through this."""
    p = pid()
    lock.claim(p, purpose)
    return p


def pid(required=True):
    ps = editor_pids()
    if not ps:
        if required: raise ToolError('The SDK editor is not running. Start it with editor_start.')
        return None
    if _state['pid'] in ps: return _state['pid']
    return ps[0]


LOG_NAME = re.compile(r'^Launch(_\d+)?\.log$', re.I)


def log_path():
    """The log the running editor writes. Usually Launch.log; when that is still locked (an editor killed by a forced
    stop, a game client) the next one writes Launch_2.log and so on, so take the newest of those."""
    if _state['log'] and _state['pid'] in editor_pids() and os.path.exists(_state['log']): return _state['log']
    d = env.LOGS()
    try: names = [n for n in os.listdir(d) if LOG_NAME.match(n)]
    except OSError: names = []
    if not names: return os.path.join(d, 'Launch.log')
    newest = max((os.path.join(d, n) for n in names), key=os.path.getmtime)
    if _state['pid'] and _state['pid'] in editor_pids(): _state['log'] = newest
    return newest


def command_box(p):
    m = main_window(p)
    if not m: raise ToolError('No editor main window')
    for c in win32.children(m):
        if win32.cls(c) == 'ComboBox' and win32.u32.GetDlgCtrlID(c) == COMMAND_COMBO_ID:
            for e in win32.children(c):
                if win32.cls(e) == 'Edit': return e
    raise ToolError('Editor command box not found (combo id %d)' % COMMAND_COMBO_ID)


def open_dialogs(p):
    return [win32.dialog_text(h) for h in win32.dialogs(p)]


def modal_open(p):
    """A modal dialog disables the main window; result windows such as Map Check do not."""
    m = main_window(p)
    return bool(m) and not win32.u32.IsWindowEnabled(m)


def _send_line(edit, s):
    win32.set_text(edit, s)
    win32.post(edit, win32.WM_KEYDOWN, 0x0D, 0x001C0001)
    win32.post(edit, win32.WM_KEYUP, 0x0D, 0xC01C0001)   # posted Enter as KEYDOWN+KEYUP only (WM_CHAR repeats it)


_cmdlines = {}


def command_line(p):
    """The process's command line (WMI), cached per pid."""
    if p not in _cmdlines:
        import subprocess
        r = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command',
                            '(Get-CimInstance Win32_Process -Filter "ProcessId=%d").CommandLine' % p],
                           capture_output=True, text=True, timeout=30, creationflags=0x08000000)
        _cmdlines[p] = r.stdout.strip()
    return _cmdlines[p]


def flushes_itself(p):
    return '-forcelogflush' in command_line(p).lower()


# Read-only queries. Only after these may FLUSHLOG be posted to an editor that buffers its log: a FLUSHLOG queued
# behind a command that pumps messages (OBJ SAVEPACKAGE, MAP LOAD, imports, builds) runs inside it and the engine
# aborts with "Illegal call to StaticFindObject() while serializing object data" (seen 2026-11-28).
SAFE_TO_FLUSH = re.compile(r'^\s*(OBJ\s+(LIST|DUMP|REFS)|GAMEVER|GETALL|GET\s|DISPLAYALL|LISTLOADEDPACKAGES|LOGACTORCOUNTS|'
                           r'DUMPSELECTION|SHOW\s|VIEWMODE|STAT\s|NAVOCTREE|KISMETLOG|LISTTEXTURES|MESHSCALES)', re.I)


def run_commands(commands, wait_seconds=30.0, until='', settle=1.5, allow_with_dialog=False, flush=None,
                 answers=None):
    """Types each command into the command box and collects the log lines it produced. A command is done when its
    'Cmd:' echo is in the log, the log has been quiet for `settle` seconds and the editor responds, or when `until`
    matches, or after wait_seconds. Dialogs that open are answered by `answers` [(substring, button)] or reported.
    An editor started with -forcelogflush (editor_start does this) writes its log as it goes; for one started without
    it, FLUSHLOG is posted only after read-only query commands (see SAFE_TO_FLUSH)."""
    p = guard('commands'); edit = command_box(p); log = log_path()
    self_flush = flushes_itself(p)
    out = []
    for c in commands:
        if not c.strip() or c.strip().startswith('//'): continue
        if not allow_with_dialog and modal_open(p):
            out.append({'command': c, 'sent': False, 'blocked_by_modal_dialog': open_dialogs(p),
                        'hint': 'answer it with editor_answer_dialog'}); break
        before_dialogs = set(open_dialogs(p))
        cur = proc.LogCursor(log)
        _send_line(edit, c)
        do_flush = (not self_flush) and (flush if flush is not None else bool(SAFE_TO_FLUSH.match(c)))
        t0 = time.time(); lines = []; echoed = False; quiet_since = time.time(); dialogs = []; flushed = False
        rx = re.compile(until, re.I) if until else None
        while time.time() - t0 < wait_seconds:
            time.sleep(0.35)
            if not win32.pid_alive(p): out.append({'command': c, 'lines': lines, 'editor_exited': True}); return out
            for h in win32.dialogs(p):
                dt = win32.dialog_text(h)
                if dt in before_dialogs: continue          # result windows already open before this command
                rule = next((b for m, b in (answers or []) if m.lower() in dt.lower()), None)
                if rule: win32.answer(h, rule); dt += '  -> answered ' + rule
                if dt not in dialogs: dialogs.append(dt)
            if dialogs and not answers and modal_open(p): break
            if do_flush and not flushed: _send_line(edit, 'FLUSHLOG'); flushed = True   # once, queued behind the query
            new = [l for l in cur.read() if 'Cmd: FLUSHLOG' not in l]
            if new: lines += new; quiet_since = time.time()
            if any(('Cmd: ' + c.strip()[:60]).lower() in l.lower() for l in lines): echoed = True
            if rx and any(rx.search(l) for l in lines): break
            m = main_window(p)
            if echoed and not rx and time.time() - quiet_since >= settle and m and win32.responding(m, 1000): break
            if not self_flush and not do_flush and time.time() - t0 >= settle + 1 and m and win32.responding(m, 1000):
                break      # buffered log: nothing more will show up; return what is there
        time.sleep(0.2)
        lines += [l for l in cur.read() if 'Cmd: FLUSHLOG' not in l]
        rehide(p)
        r = {'command': c, 'lines': lines, 'seconds': round(time.time() - t0, 1)}
        if not echoed:
            r['note'] = ('no Cmd: echo seen in the log (the command may be unknown, or still running)' if self_flush else
                         'this editor was started without -forcelogflush, so its log is buffered and the output may be '
                         'missing; restart it with editor_start (which adds -forcelogflush) to see command output')
        if dialogs: r['dialogs'] = dialogs
        out.append(r)
    return out


def wait_idle(timeout=600, log_quiet=8):
    """Waits until no progress dialog is open, the editor responds and its log has been quiet for log_quiet s."""
    p = pid(); log = log_path(); t0 = time.time(); last = -1; quiet = time.time()
    while time.time() - t0 < timeout:
        if not win32.pid_alive(p): return {'idle': False, 'editor_exited': True}
        size = os.path.getsize(log) if os.path.exists(log) else 0
        if size != last: last = size; quiet = time.time()
        busy_titles = [win32.text(h) for h in win32.top_windows(p) if win32.text(h).startswith('Please Wait')]
        d = open_dialogs(p)
        busy = busy_titles or any(re.search(r'Please Wait|Building|Stop Build', x) for x in d)
        m = main_window(p)
        if not busy and m and win32.responding(m, 1500) and time.time() - quiet >= log_quiet:
            return {'idle': True, 'seconds': round(time.time() - t0, 1), 'dialogs': d}
        time.sleep(1.5)
    return {'idle': False, 'timeout': timeout, 'dialogs': open_dialogs(p)}


def find_top(p, title_part):
    """A top-level window by title part; visible ones first, then hidden ones."""
    for vis in (True, False):
        for h in win32.top_windows(p, visible=vis):
            if title_part.lower() in win32.text(h).lower(): return h
    return None


def menu_invoke(item, window=MAIN_TITLE):
    p = guard('menu'); w = find_top(p, window)
    if not w: raise ToolError('No editor window titled like %r' % window)
    if modal_open(p):
        raise ToolError('A modal dialog is open; answer it first (editor_answer_dialog): %s' % open_dialogs(p))
    if isinstance(item, int) or str(item).isdigit():
        mid = int(item); label = str(item)
    else:
        items = win32.menu_items(w)
        want = re.sub(r'\s*>\s*', ' > ', str(item)).strip().lower()
        hits = [x for x in items if x[1].lower() == want] or [x for x in items if x[1].lower().endswith(want)]
        if not hits: raise ToolError('No menu item %r in %r' % (item, win32.text(w)))
        mid, label = hits[0][0], hits[0][1]
    if mid in (6185, 6186, 6045) or 'autosave' in label.lower():
        raise ToolError('Autosave menu items are blocked: autosave stays off (it crashed the editor mid-save)')
    win32.post(w, win32.WM_COMMAND, mid, 0)
    rehide(p)
    return {'window': win32.text(w), 'id': mid, 'item': label}


def close_kismet(p):
    """Kismet open on the current map crashes MAP LOAD/IMPORT, so close it first."""
    closed = 0
    for h in win32.top_windows(p, visible=False):
        if win32.text(h).startswith('UnrealKismet'):
            win32.post(h, win32.WM_CLOSE); closed += 1
    if closed: time.sleep(1.0)
    return closed
