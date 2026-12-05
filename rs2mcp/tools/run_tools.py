"""Running the game and the dedicated server, logs, the environment, and the SDK's other programs."""
import os, re, time
from typing import List, Literal
from ..protocol import tool, ToolError
from .. import env, proc, win32
from . import config_tools as cfgt

_launched = {}


def _url(map, game_type, mutators, options):
    u = map
    if game_type: u += '?game=' + game_type
    if mutators: u += '?mutator=' + ','.join(mutators)
    for k, v in (options or {}).items(): u += '?%s=%s' % (k, v) if v != '' else '?' + k
    return u


def _procs_under(root, exe='VNGame.exe'):
    root = os.path.normcase(os.path.abspath(root))
    return [p for p, _ in win32.processes(exe) if os.path.normcase(win32.exe_path(p)).startswith(root)]


def _hide_game_windows(started):
    """Makes game windows (VNGame.exe under the game install) invisible and click-through as they appear, until no
    game is left running. They stay shown, because the game shows its window again when it is hidden; a question
    dialog is left as it is."""
    import threading
    def loop():
        seen = False
        while time.time() - started < 7200:
            pids = _procs_under(env.cfg()['game_root'])
            if pids: seen = True
            elif seen: return
            for p in pids:
                for h in win32.top_windows(p, visible=False):
                    if not win32.is_dialog(h) and win32.text(h): win32.make_invisible(h)
            time.sleep(0.02 if time.time() - started < 90 else 0.3)   # windows appear during start-up
    threading.Thread(target=loop, daemon=True).start()


@tool()
def game_launch(map: str = '', game_type: str = '', mutators: List[str] = None, options: dict = None,
                windowed: bool = True, resx: int = 1280, resy: int = 720, extra_args: str = '',
                launcher: Literal['vngame', 'protected'] = 'vngame', hidden: bool = None, log_name: str = '') -> dict:
    """Starts the game client with -useunpublished (your Unpublished scripts and content load) on an optional map
    URL: <map>?game=<GameInfo class>?mutator=<Pkg.Class,...>?<key>=<value>. launcher 'vngame' runs
    Binaries\\Win64\\VNGame.exe; 'protected' runs start_protected_game.exe (the Steam launcher). Follow it with
    game_wait. hidden (default: editor_mode from the config) keeps the game window hidden while it runs. Steam must be
    running; a second copy on the same account is refused. Never use `addbots ... true true` (froze this machine).

    Args:
      map: map name, e.g. VNTE-CuChi (empty: main menu).
      game_type: GameInfo class, e.g. ROGameContent.ROGameInfoTerritories, WW2.WW2GameInfoTE.
      mutators: mutator classes, e.g. ["MutExtras.MutExtras"].
      options: more URL options, e.g. {"MaxPlayers": "64"}.
      windowed: windowed mode.
      resx: width.
      resy: height.
      extra_args: more switches (e.g. -nosound).
      launcher: vngame or protected.
      hidden: hide the game window (default from editor_mode).
      log_name: log file name in Documents\\...\\ROGame\\Logs (default: game-<time>.log there).
    """
    if _procs_under(env.cfg()['game_root']): raise ToolError('The game is already running; game_stop first.')
    if hidden is None: hidden = env.cfg()['editor_mode'] != 'visible'
    name = log_name or 'game-%s.log' % time.strftime('%Y%m%d-%H%M%S')
    log = os.path.join(env.LOGS(), name)
    if os.path.exists(log): os.remove(log)
    url = _url(map, game_type, mutators, options) if map else ''
    args = '%s -useunpublished -nostartupmovies -forcelogflush -log=%s %s %s' % (
        url, name, ('-windowed -resx=%d -resy=%d' % (resx, resy)) if windowed else '', extra_args)
    args = ' '.join(args.split())
    t0 = time.time()
    if launcher == 'protected':
        exe = env.game('start_protected_game.exe'); cwd = env.cfg()['game_root']
    else:
        exe = env.GAME_EXE(); cwd = env.bin64()
    pid = proc.spawn_detached(exe, args, cwd)
    if hidden: _hide_game_windows(t0)
    _launched['game'] = {'launcher_pid': pid, 'log': log, 't0': t0}
    return {'launcher_pid': pid, 'url': url, 'log': log, 'hidden': hidden, 'command_line': '"%s" %s' % (exe, args)}


@tool(read_only=True)
def game_wait(until: str, collect: str = '', silence_seconds: int = 90, timeout_seconds: int = 600, log: str = '',
              stop_game: bool = False) -> dict:
    """Waits on the game's log (default: the last game_launch) until a line matches `until`, the log stays silent for
    silence_seconds (a hung game; counted only once the log exists and 120 s have passed), the game exits, or
    timeout_seconds pass. Returns why it stopped, the matching line, lines matching `collect` (default: `until`),
    errors, and whether the game is still running.

    Args:
      until: regex, e.g. "\\[DRMercury\\] TEST DONE".
      collect: regex for lines to return as well, e.g. "\\[DRMercury\\]".
      silence_seconds: log-silence watchdog.
      timeout_seconds: overall limit.
      log: log path (default: the last game_launch's).
      stop_game: close the game afterwards.
    """
    info = _launched.get('game') or {}
    path = log or info.get('log')
    if not path: raise ToolError('No log: pass log= or start the game with game_launch')
    t0 = info.get('t0', time.time()) if not log else time.time()
    rx = re.compile(until); crx = re.compile(collect or until)
    last_size = -1; last_change = time.time(); reason = 'timeout'; hit = None; seen_game = False
    while time.time() - t0 < timeout_seconds:
        time.sleep(2)
        alive = bool(_procs_under(env.cfg()['game_root']))
        seen_game = seen_game or alive
        if os.path.exists(path):
            size = os.path.getsize(path)
            if size != last_size: last_size = size; last_change = time.time()
            text = open(path, encoding='utf-8', errors='replace').read()
            m = next((l for l in text.splitlines() if rx.search(l)), None)
            if m: hit = m; reason = 'matched'; break
        else:
            last_change = time.time()
        if time.time() - last_change > silence_seconds and time.time() - t0 > 120: reason = 'log silent %d s' % silence_seconds; break
        if seen_game and not alive: reason = 'game exited'; break
        if not seen_game and time.time() - t0 > 90: reason = 'no game process appeared'; break
    lines = open(path, encoding='utf-8', errors='replace').read().splitlines() if os.path.exists(path) else []
    res = {'reason': reason, 'match': hit, 'seconds': round(time.time() - t0, 1), 'log': path,
           'lines': [l for l in lines if crx.search(l)][:300],
           'errors': [l for l in lines if re.search(r'Critical|Error, |Fatal', l) and 'reading attributes' not in l][:40],
           'game_running': bool(_procs_under(env.cfg()['game_root']))}
    if stop_game: res['stopped'] = game_stop()
    return res


@tool(destructive=True)
def game_stop() -> dict:
    """Closes the game client(s) started from the game install (WM_CLOSE, then kill after 20 s)."""
    pids = _procs_under(env.cfg()['game_root'])
    for p in pids:
        for h in win32.top_windows(p): win32.post(h, win32.WM_CLOSE)
    t0 = time.time()
    while any(win32.pid_alive(p) for p in pids) and time.time() - t0 < 20: time.sleep(1)
    killed = [p for p in pids if win32.pid_alive(p) and win32.kill(p)]
    return {'stopped': pids, 'killed': killed}


@tool()
def server_launch(map: str, game_type: str = '', mutators: List[str] = None, options: dict = None, port: int = 0,
                  query_port: int = 0, webadmin_port: int = 0, extra_args: str = '') -> dict:
    """Starts the dedicated server (server_root in rs2mcp.config.json, steamcmd app 418480) on a map URL. Mod
    scripts must be copied into the server for it to load them; WebAdmin is http://127.0.0.1:<webadmin port>.
    Never use the `addbots ... true true` overflow form on it (it froze this machine once).

    Args:
      map: map name.
      game_type: GameInfo class.
      mutators: mutator classes.
      options: more URL options.
      port: game port (-port=).
      query_port: Steam query port.
      webadmin_port: WebAdmin port.
      extra_args: more switches.
    """
    root = env.cfg()['server_root']
    exe = os.path.join(root, 'Binaries', 'Win64', 'VNGame.exe') if root else ''
    if not exe or not os.path.exists(exe): raise ToolError('Dedicated server not configured: set "server_root" in rs2mcp.config.json')
    log = env.work('logs', 'server-%s.log' % time.strftime('%Y%m%d-%H%M%S'))
    sw = ''.join(' -%s=%d' % (k, v) for k, v in (('port', port), ('queryport', query_port), ('webadminport', webadmin_port)) if v)
    args = 'server %s%s -forcelogflush -abslog="%s" %s' % (_url(map, game_type, mutators, options), sw, log, extra_args)
    pid = proc.spawn_detached(exe, ' '.join(args.split()), os.path.dirname(exe))
    _launched['server'] = pid
    return {'pid': pid, 'log': log, 'command_line': args.strip()}


@tool(destructive=True)
def server_stop() -> dict:
    """Stops the dedicated server process(es) started from server_root."""
    root = env.cfg()['server_root']
    if not root: raise ToolError('server_root is not configured')
    pids = _procs_under(root)
    return {'killed': [p for p in pids if win32.kill(p)]}


@tool(read_only=True)
def sdk_processes() -> list:
    """Running SDK programs: editor windows and commandlet runs (VNEditor), game clients and servers (VNGame), the
    SDK frontend, Swarm, Lightmass, steamcmd, with their paths."""
    names = ('VNEditor.exe', 'VNGame.exe', 'SDKFrontend.exe', 'UnrealFrontend.exe', 'SwarmAgent.exe', 'UnrealLightmass.exe',
             'steamcmd.exe', 'CookerSync.exe', 'umodel_64.exe', 'WorkshopUserTool.exe')
    out = []
    for pid, n in win32.processes():
        if n in names:
            tops = [win32.text(h) for h in win32.top_windows(pid) if win32.text(h)]
            out.append({'pid': pid, 'exe': n, 'path': win32.exe_path(pid), 'windows': tops[:6]})
    return out


@tool(read_only=True)
def log_list(limit: int = 20) -> list:
    """Recent logs: the game/editor logs in Documents\\...\\ROGame\\Logs and this server's commandlet, game and server
    logs in work\\logs, newest first.

    Args:
      limit: most files.
    """
    files = []
    for d in (env.LOGS(), env.work('logs')):
        if os.path.isdir(d):
            files += [os.path.join(d, f) for f in os.listdir(d) if f.lower().endswith(('.log', '.txt'))]
    files.sort(key=os.path.getmtime, reverse=True)
    return [{'file': f, 'bytes': os.path.getsize(f), 'modified': time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(os.path.getmtime(f)))} for f in files[:limit]]


@tool(read_only=True)
def log_read(file: str = '', tail: int = 200, grep: str = '', summarize: bool = False) -> dict:
    """Reads a log (default: the newest Launch*.log): its tail, optionally only lines matching grep, or a summary of
    errors, warnings, UnrealScript file(line) messages and the Success/Failure line.

    Args:
      file: log path or name in the Logs folder (default newest Launch*.log).
      tail: last N lines.
      grep: regex filter.
      summarize: return the error/warning summary of the whole log instead.
    """
    path = file if os.path.isabs(file) else (os.path.join(env.LOGS(), file) if file else proc.newest_log())
    if not path or not os.path.exists(path): raise ToolError('No log %s' % (file or 'Launch*.log'))
    if summarize:
        return {'file': path, **proc.summarize(open(path, encoding='utf-8', errors='replace').read().splitlines())}
    lines = [l for l in proc.tail_lines(path, tail * 4 + 200, grep or None) if 'Cmd: FLUSHLOG' not in l]
    return {'file': path, 'lines': lines[-tail:]}


TOOLS = {'SDKFrontend': 'SDKFrontend.exe', 'UnrealFrontend': 'UnrealFrontend.exe', 'CookerSync': 'CookerSync.exe',
         'PackageDiffFrontEnd': 'PackageDiffFrontEnd.exe', 'UnrealConsole': 'UnrealConsole.exe', 'UnrealLoc': 'UnrealLoc.exe',
         'StatsViewer': 'StatsViewer.exe', 'StatsComparison': 'StatsComparison.exe', 'StatsThreshold': 'StatsThreshold.exe',
         'SwarmAgent': 'SwarmAgent.exe', 'SwarmCoordinator': 'SwarmCoordinator.exe', 'WorkshopUserTool': 'WorkshopUserTool.exe',
         'WorkshopServerTool': 'WorkshopServerTool.exe', 'WorkshopProc': 'WorkshopProc.exe',
         'WinterWarLauncher': os.path.join('Win64', 'LaunchWinterWar.exe')}


@tool()
def sdk_tool_launch(tool: Literal['SDKFrontend', 'UnrealFrontend', 'CookerSync', 'PackageDiffFrontEnd', 'UnrealConsole',
                                  'UnrealLoc', 'StatsViewer', 'StatsComparison', 'StatsThreshold', 'SwarmAgent',
                                  'SwarmCoordinator', 'WorkshopUserTool', 'WorkshopServerTool', 'WorkshopProc',
                                  'WinterWarLauncher'], args: str = '') -> dict:
    """Starts one of the SDK's other programs from Binaries (most are windowed tools: the SDK frontend for cooking
    and Workshop publishing by profile, UnrealFrontend, the package diff viewer, the localization tool, stats viewers,
    the Swarm agent that Lightmass builds need, the Workshop tools).

    Args:
      tool: which program.
      args: command-line arguments.
    """
    exe = env.game('Binaries', TOOLS[tool])
    if not os.path.exists(exe): raise ToolError('Not found: %s' % exe)
    pid = proc.spawn_detached(exe, args, os.path.dirname(exe))
    return {'pid': pid, 'exe': exe, 'args': args}


@tool(read_only=True)
def sdk_environment() -> dict:
    """Paths this server uses and whether each exists (game install, Documents game folder, dedicated server, umodel,
    steamcmd, Blender), the engine version from the last log, the ModPackages setup and the config file to change
    them in."""
    c = env.cfg()
    chk = lambda p: {'path': p, 'exists': bool(p) and os.path.exists(p)}
    ver = ''
    lg = proc.newest_log()
    if lg:
        m = re.search(r'Init: Version: (\d+).*?Changelist: (\d+)', open(lg, errors='replace').read(20000), re.S)
        if m: ver = 'engine %s, changelist %s' % m.groups()
    try:
        mp = cfgt.mod_packages()
    except Exception as e:
        mp = str(e)
    return {'config_file': env.CONFIG_FILE, 'config_error': c['config_error'], 'game_root': chk(c['game_root']), 'editor': chk(env.EDITOR_EXE()),
            'game_exe': chk(env.GAME_EXE()), 'user_game': chk(c['user_game']), 'sdk_source': chk(env.game('Development', 'Src')),
            'server_root': chk(c['server_root']), 'umodel': chk(c['umodel']), 'steamcmd': chk(c['steamcmd']),
            'blender': chk(c['blender']), 'workshop_staging': c['workshop_staging'], 'work_dir': c['work_dir'],
            'version': ver, 'mod_packages': mp}
