"""The editor lease: one process at a time drives the SDK editor.

A lease file in %LOCALAPPDATA%\\rs2mcp\\editor-lock.json (machine-wide, so every process sees it whichever copy of
rs2mcp it loads: Claude sessions' MCP servers, scripts that import rs2mcp, tests) records the owning process and
the editor's pid. The process that starts or first drives an editor takes the lease; every other process's
editor-driving tools refuse while it is held. It is free again when the owner releases it (editor_stop), the owner
process is gone, the editor it covers has exited, or it has not been used for editor_lease_minutes (config,
default 15). Long jobs (lighting) keep it fresh while they run. Reading (status, dialogs, windows, menus, logs) needs
no lease."""
import json, msvcrt, os, sys, time
from . import env, win32
from .protocol import ToolError

DIR = os.path.join(os.environ.get('LOCALAPPDATA') or os.path.expanduser('~'), 'rs2mcp')
PATH = os.path.join(DIR, 'editor-lock.json')
MUTEX = os.path.join(DIR, 'editor-lock.mutex')
ME = os.getpid()


def _label():
    lbl = os.environ.get('RS2MCP_OWNER')
    if lbl: return lbl
    return '%s (pid %d, folder %s)' % (os.path.basename(sys.argv[0] or 'python'), ME, os.getcwd())


def _lease_minutes():
    try: return float(env.cfg().get('editor_lease_minutes') or 15)
    except Exception: return 15.0


class _mutex:
    """Short critical section across processes (byte lock on a side file)."""
    def __enter__(self):
        os.makedirs(DIR, exist_ok=True)
        self.f = open(MUTEX, 'a+b')
        for _ in range(200):
            try:
                self.f.seek(0); msvcrt.locking(self.f.fileno(), msvcrt.LK_NBLCK, 1); return self
            except OSError:
                time.sleep(0.05)
        raise ToolError('Could not get the editor lock file (%s); try again.' % MUTEX)

    def __exit__(self, *a):
        try:
            self.f.seek(0); msvcrt.locking(self.f.fileno(), msvcrt.LK_UNLCK, 1)
        finally:
            self.f.close()


def _retry(fn, tries=40, wait=0.05):
    """Runs fn, retrying while Windows refuses it because another process has the file open for a moment (a reader
    outside the mutex, such as a hider thread's held_by_other, blocks os.replace and os.remove: PermissionError)."""
    for i in range(tries):
        try: return fn()
        except PermissionError:
            if i == tries - 1: raise
            time.sleep(wait)


def _read():
    def once():
        with open(PATH, encoding='utf-8') as f: return f.read()
    try: text = _retry(once)
    except FileNotFoundError: return None
    except OSError: return None
    try: return json.loads(text)
    except ValueError: return None


def _write(d):
    tmp = PATH + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f: json.dump(d, f, indent=1)
    _retry(lambda: os.replace(tmp, PATH))


def _clear():
    def once():
        try: os.remove(PATH)
        except FileNotFoundError: pass
    _retry(once)


def _free_reason(d):
    """Why a lease no longer holds (None if it does)."""
    if not d: return 'no lease'
    if not win32.pid_alive(d.get('owner_pid', 0)): return 'owner process gone'
    if d.get('editor_pid') and not win32.pid_alive(d['editor_pid']): return 'its editor has exited'
    if time.time() - d.get('last_used', 0) > _lease_minutes() * 60: return 'unused for over %g min' % _lease_minutes()
    return None


def status():
    d = _read(); why = _free_reason(d)
    if why: return {'held': False, 'reason': why, 'stale_lease': d if d else None}
    return {'held': True, 'mine': d['owner_pid'] == ME, 'owner': d.get('owner'), 'owner_pid': d['owner_pid'],
            'editor_pid': d.get('editor_pid'), 'since': time.strftime('%H:%M:%S', time.localtime(d['since'])),
            'idle_seconds': round(time.time() - d['last_used']), 'expires_after_idle_minutes': _lease_minutes()}


def claim(editor_pid=None, purpose=''):
    """Takes or refreshes the lease for this process, or raises if another live process holds it."""
    with _mutex():
        d = _read()
        if _free_reason(d) is None and d['owner_pid'] != ME:
            raise ToolError('The SDK editor is in use by %s since %s (last used %d s ago). Wait for it to finish, or '
                            'ask that session to release it (editor_stop or editor_lock release). editor_lock take '
                            'overrides it, only with the user\'s say-so.' % (
                                d.get('owner'), time.strftime('%H:%M:%S', time.localtime(d['since'])),
                                time.time() - d['last_used']))
        now = time.time()
        if not d or _free_reason(d) is not None or d['owner_pid'] != ME:
            d = {'owner_pid': ME, 'owner': _label(), 'since': now}
        if editor_pid: d['editor_pid'] = editor_pid
        d['last_used'] = now
        if purpose: d['purpose'] = purpose
        _write(d)
        return d


def release(force=False):
    with _mutex():
        d = _read()
        if not d: return {'released': False, 'reason': 'no lease'}
        if d['owner_pid'] != ME and not force and _free_reason(d) is None:
            return {'released': False, 'reason': 'held by %s' % d.get('owner')}
        _clear()
        return {'released': True, 'was': d.get('owner')}


def take():
    """Takes the lease from whoever holds it (an explicit override)."""
    with _mutex():
        d = _read(); prev = d.get('owner') if d else None
        _write({'owner_pid': ME, 'owner': _label(), 'since': time.time(), 'last_used': time.time(),
                'editor_pid': (d or {}).get('editor_pid')})
        return {'taken_from': prev}


def held_by_other():
    d = _read()
    return bool(d) and _free_reason(d) is None and d['owner_pid'] != ME
