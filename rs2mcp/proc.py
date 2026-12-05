"""Background jobs, the commandlet runner, detached launches and log reading."""
import itertools, os, re, subprocess, threading, time
from . import env, win32

# ---------------------------------------------------------------- jobs
_jobs = {}
_ids = itertools.count(1)


class Job:
    def __init__(self, kind, label):
        self.id = 'job%d' % next(_ids); self.kind = kind; self.label = label
        self.status = 'running'; self.started = time.time(); self.ended = None
        self.result = None; self.error = None; self.notes = []; self.pid = None; self.log = None
        self._cancel = threading.Event(); self.done = threading.Event()
        _jobs[self.id] = self

    def note(self, s): self.notes.append('[%5.1fs] %s' % (time.time() - self.started, s))
    def cancelled(self): return self._cancel.is_set()

    def view(self, tail=0):
        v = {'id': self.id, 'kind': self.kind, 'label': self.label, 'status': self.status,
             'seconds': round((self.ended or time.time()) - self.started, 1), 'pid': self.pid, 'log': self.log,
             'notes': self.notes[-20:]}
        if self.result is not None: v['result'] = self.result
        if self.error: v['error'] = self.error
        if tail and self.log and os.path.exists(self.log): v['log_tail'] = tail_lines(self.log, tail)
        return v


def start_job(kind, label, fn):
    """Runs fn(job) in a thread; fn returns the result dict."""
    j = Job(kind, label)
    def run():
        try:
            j.result = fn(j); j.status = 'cancelled' if j.cancelled() else 'done'
        except Exception as e:
            j.error = '%s: %s' % (type(e).__name__, e); j.status = 'failed'
        j.ended = time.time(); j.done.set()
    threading.Thread(target=run, daemon=True).start()
    return j


def get_job(jid):
    if jid not in _jobs: raise KeyError('no job %s (known: %s)' % (jid, ', '.join(_jobs) or 'none'))
    return _jobs[jid]


def all_jobs(): return list(_jobs.values())


def wait_view(j, wait_seconds, tail=0):
    j.done.wait(max(0, wait_seconds))
    v = j.view(tail)
    if j.status == 'running':
        v['hint'] = 'Still running. Use job_wait("%s") or job_status to follow it.' % j.id
    return v


# ---------------------------------------------------------------- logs
def tail_lines(path, n=200, grep=None):
    try:
        with open(path, 'rb') as f:
            f.seek(0, 2); size = f.tell(); f.seek(max(0, size - max(n, 1) * 400 - 65536))
            lines = f.read().decode('utf-8', 'replace').splitlines()
    except OSError:
        return []
    if grep:
        rx = re.compile(grep, re.I); lines = [l for l in lines if rx.search(l)]
    return lines[-n:]


class LogCursor:
    """Reads what a log file gained since the cursor was made (by byte offset)."""
    def __init__(self, path):
        self.path = path
        self.pos = os.path.getsize(path) if os.path.exists(path) else 0
    def read(self):
        if not os.path.exists(self.path): return []
        size = os.path.getsize(self.path)
        if size < self.pos: self.pos = 0
        with open(self.path, 'rb') as f:
            f.seek(self.pos); data = f.read(); self.pos += len(data)
        return data.decode('utf-8', 'replace').splitlines()


NOISE = re.compile(r'Error reading attributes for|DevConfig: GConfig::Find|^\s*$')
SUMMARY = re.compile(r'(Success|Failure) - (\d+) error\(s\), (\d+) warning\(s\)')
SRCMSG = re.compile(r'^(?:\[[\d.]+\]\s*)?(?:(?:Log|Error|Warning):\s*)?(.+?\.uc)\((\d+)\)\s*:\s*(Error|Warning),?\s*(.*)$', re.I)


def summarize(lines, max_items=60):
    """Errors, warnings and the commandlet summary from log lines; drops known start-up noise."""
    errors, warnings, src = [], [], []
    summary = None
    for l in lines:
        m = SUMMARY.search(l)
        if m: summary = {'result': m.group(1), 'errors': int(m.group(2)), 'warnings': int(m.group(3))}
        m = SRCMSG.match(l.strip())
        if m:
            item = {'file': m.group(1), 'line': int(m.group(2)), 'kind': m.group(3).lower(), 'message': m.group(4)}
            if item not in src: src.append(item)            # the compiler logs each message twice
            continue
        if NOISE.search(l): continue
        if re.search(r'\b(Error|Critical|Fatal)\b', l): errors.append(l.strip())
        elif re.search(r'\bWarning\b', l): warnings.append(l.strip())
    return {'summary': summary, 'source_messages': src[:max_items], 'errors': errors[:max_items],
            'warnings': warnings[:max_items], 'counts': {'errors': len(errors), 'warnings': len(warnings), 'source': len(src)}}


def newest_log(pattern=r'^Launch.*\.log$', since=0):
    d = env.LOGS()
    if not os.path.isdir(d): return None
    c = [os.path.join(d, f) for f in os.listdir(d) if re.match(pattern, f, re.I)]
    c = [p for p in c if os.path.getmtime(p) >= since]
    return max(c, key=os.path.getmtime) if c else None


# ---------------------------------------------------------------- commandlets
DEFAULT_ANSWERS = [('Scripts are outdated', 'No'), ('help information online', 'No'),
                   ('Do you wish to view it', 'No')]


def commandlet_cmdline(name, args, use_unpublished=True, unattended=False, log=None, extra=''):
    parts = [name] + ([args] if isinstance(args, str) else list(args or []))
    cl = ' '.join(p for p in parts if p)
    cl += ' -nopause -forcelogflush'
    if use_unpublished: cl += ' -useunpublished'
    if unattended: cl += ' -unattended'
    if log: cl += ' -abslog="%s"' % log
    if extra: cl += ' ' + extra
    return cl


def hidden_startupinfo():
    """Start hidden: the engine opens its own console for commandlet output, which CREATE_NO_WINDOW does not stop,
    but it takes the process's SW_HIDE show state (verified: no window at all during a run)."""
    si = subprocess.STARTUPINFO(); si.dwFlags |= subprocess.STARTF_USESHOWWINDOW; si.wShowWindow = 0
    return si


def run_commandlet(j, name, args='', use_unpublished=True, unattended=True, timeout=1800, silence=600,
                   answers=None, cwd=None, extra='', visible=None):
    """Runs VNEditor.exe <commandlet> as a job step, windowless. With unattended (default) no question can stop it;
    if the start-up check fails ("Scripts are outdated", fatal with -unattended) it runs once more without, and that
    question is answered No. Dialogs matching `answers` (substring -> button) are answered; others are reported, and
    the run is stopped if one stays open for 120 s (nobody can answer it). The engine's console window is shown only
    if show_commandlet_console is set in the config."""
    if visible is None: visible = env.cfg()['show_commandlet_console']
    r = _run_commandlet(j, name, args, use_unpublished, unattended, timeout, silence, answers, cwd, extra, visible)
    if unattended and r.get('outdated_fatal'):
        j.note('-unattended stopped at "Scripts are outdated"; running again without it')
        r2 = _run_commandlet(j, name, args, use_unpublished, False, timeout, silence, answers, cwd, extra, visible)
        r2['note'] = ('the start-up script check failed, so this ran without -unattended (the question was answered No). '
                      'It fails when a ModPackage\'s compiled .u is missing or clashes with a same-named package.')
        return r2
    return r


def _run_commandlet(j, name, args, use_unpublished, unattended, timeout, silence, answers, cwd, extra, visible):
    exe = env.EDITOR_EXE()
    if not os.path.exists(exe): raise FileNotFoundError(exe)
    log = env.work('logs', '%s-%s.log' % (re.sub(r'\W+', '_', name), time.strftime('%Y%m%d-%H%M%S')))
    j.log = log
    cl = commandlet_cmdline(name, args, use_unpublished, unattended, log, extra)
    j.note('VNEditor.exe ' + cl)
    p = subprocess.Popen('"%s" %s' % (exe, cl), cwd=cwd or env.bin64(), creationflags=0x08000000,
                         startupinfo=None if visible else hidden_startupinfo())
    j.pid = p.pid
    rules = list(answers or []) + DEFAULT_ANSWERS
    seen, stuck = {}, {}
    t0 = time.time(); last_size = -1; last_change = t0; outcome = None
    while p.poll() is None:
        time.sleep(0.4)
        now = time.time()
        if j.cancelled(): outcome = 'cancelled'; break
        for h in win32.dialogs(p.pid):
            d = win32.dialog_text(h)
            rule = next((b for m, b in rules if m.lower() in d.lower()), None)
            if 'could not be found. Would you like to load the default map' in d:
                win32.answer(h, 'Cancel')
                outcome = ('stopped: the engine did not find commandlet %r and tried to start the game with it as a '
                           'map (is its script package compiled and loadable?)' % name); break
            if rule:
                win32.answer(h, rule)
                if d not in seen: seen[d] = rule; j.note('answered %s: %s' % (rule, d[:160]))
            else:
                stuck.setdefault(d, now)
                if d not in seen: seen[d] = None; j.note('DIALOG (unanswered): %s' % d[:200])
                if now - stuck[d] > 120: outcome = 'stopped: dialog left open 120 s: %s' % d[:200]
        if outcome: break
        # (A window check is not used: commandlets show the same window class as the game while they load, for
        # 10+ s. With -forcelogflush the log's "LoadMap:" line below is a reliable sign of the game starting.)
        size = os.path.getsize(log) if os.path.exists(log) else 0
        if size != last_size:
            last_size = size; last_change = now
            # An unknown commandlet name is not an error: the engine treats it as a map URL and starts the game.
            try:
                with open(log, 'rb') as fh: tail = fh.read()[-20000:].decode('utf-8', 'replace')
            except OSError:
                tail = ''
            if re.search(r'\] Log: LoadMap: |Game class is ', tail):
                outcome = ('stopped: the engine did not find commandlet %r and started the game instead (is its script '
                           'package compiled and loadable?)' % name); break
        if silence and now - last_change > silence: outcome = 'stopped: log silent for %d s' % silence; break
        if timeout and now - t0 > timeout: outcome = 'stopped: timeout %d s' % timeout; break
    if p.poll() is None:
        p.kill(); p.wait(10)
    lines = []
    if os.path.exists(log):
        lines = open(log, encoding='utf-8', errors='replace').read().splitlines()
    start = next((i for i, l in enumerate(lines) if 'Executing Class' in l or 'Executing ' in l and 'Commandlet' in l), 0)
    body = lines[start:]
    res = {'commandlet': name, 'command_line': cl, 'exit_code': p.returncode, 'seconds': round(time.time() - t0, 1),
           'outcome': outcome or 'exited', 'log': log, 'dialogs': [{'text': k, 'answered': v} for k, v in seen.items()]}
    res.update(summarize(body))
    out = [l for l in body if not re.search(r'\] (Exit|DevMemory|Init):|USteamWorkshopDownload|Log file closed', l)]
    res['output'] = out[:400]
    if len(out) > 400: res['output_truncated'] = len(out)
    if unattended and any('Scripts are outdated. Please build them' in l for l in lines):
        res['outdated_fatal'] = True
    return res


# ---------------------------------------------------------------- detached launches
def spawn_detached(exe, args, cwd):
    """Starts a process outside this server's job object (WMI Win32_Process.Create), so it keeps running if the MCP
    server stops. Returns the pid."""
    cl = '"%s" %s' % (exe, args)
    q = lambda s: "'" + s.replace("'", "''") + "'"
    ps = ('$r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{CommandLine=%s; CurrentDirectory=%s};'
          ' "$($r.ReturnValue) $($r.ProcessId)"' % (q(cl), q(cwd)))
    out = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', ps], capture_output=True, text=True,
                         timeout=60, creationflags=0x08000000).stdout.strip().split()
    if len(out) != 2 or out[0] != '0':
        raise OSError('could not start %s (%s)' % (exe, ' '.join(out)))
    return int(out[1])
