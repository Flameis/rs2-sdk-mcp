"""Which windows does a commandlet run put on screen, for different ways of starting the process?"""
import os, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rs2mcp import env, win32


def hidden_si():
    si = subprocess.STARTUPINFO(); si.dwFlags |= subprocess.STARTF_USESHOWWINDOW; si.wShowWindow = 0  # SW_HIDE
    return si


VARIANTS = {
    'no_window_flag (current)': dict(creationflags=0x08000000),
    'no_window_flag + SW_HIDE': dict(creationflags=0x08000000, startupinfo=hidden_si()),
    'new_console + SW_HIDE': dict(creationflags=0x00000010, startupinfo=hidden_si()),
}
for label, kw in VARIANTS.items():
    log = env.work('logs', 'winseen.log')
    cl = '"%s" help list -nopause -forcelogflush -useunpublished -unattended -abslog="%s"' % (env.EDITOR_EXE(), log)
    p = subprocess.Popen(cl, cwd=env.bin64(), **kw)
    seen = {}; t0 = time.time()
    while p.poll() is None and time.time() - t0 < 120:
        hs = win32.top_windows(p.pid)
        # a console window belongs to conhost, not the process: also check consoles titled with the exe path
        for h in hs:
            k = (win32.cls(h), win32.text(h))
            if k not in seen: seen[k] = round(time.time() - t0, 1)
        for pid, _ in win32.processes('conhost.exe'):
            for h in win32.top_windows(pid):
                if 'VNEditor' in win32.text(h):
                    k = ('conhost', win32.text(h))
                    if k not in seen: seen[k] = round(time.time() - t0, 1)
        time.sleep(0.05)
    ok = 'Success -' in open(log, errors='replace').read()
    print('== %-26s exit=%s success=%s %.1fs  visible: %s' % (label, p.returncode, ok, time.time() - t0,
                                                               ['%s %r @%ss' % (k[0], k[1][-30:], v) for k, v in seen.items()] or 'none'))
