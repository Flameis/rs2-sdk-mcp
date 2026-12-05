"""Where everything is. Each path can be set in rs2mcp.config.json (next to the rs2mcp folder) or by an environment
variable RS2MCP_<KEY> (upper case); otherwise it is discovered (Steam library folders, the Documents folder) or a
default is used. Paths are read once per call to cfg() so edits to the config file apply without a restart."""
import ctypes, json, os, re, uuid
from ctypes import wintypes

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_FILE = os.path.join(ROOT, 'rs2mcp.config.json')
APP_ID_GAME = '418460'


def _documents():
    try:
        class GUID(ctypes.Structure):
            _fields_ = [('a', wintypes.DWORD), ('b', wintypes.WORD), ('c', wintypes.WORD), ('d', ctypes.c_ubyte * 8)]
        u = uuid.UUID('{FDD39AD0-238F-46AF-ADB4-6C85480369C7}')   # FOLDERID_Documents
        g = GUID(u.fields[0], u.fields[1], u.fields[2], (ctypes.c_ubyte * 8)(*u.bytes[8:]))
        p = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(p)) == 0:
            s = p.value; ctypes.windll.ole32.CoTaskMemFree(p); return s
    except Exception:
        pass
    return os.path.join(os.path.expanduser('~'), 'Documents')


def _steam_libraries():
    libs = []
    try:
        import winreg
        for hive, key, val in ((winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam', 'SteamPath'),
                               (winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\WOW6432Node\Valve\Steam', 'InstallPath')):
            try:
                with winreg.OpenKey(hive, key) as k: steam = winreg.QueryValueEx(k, val)[0]
            except OSError:
                continue
            libs.append(steam)
            vdf = os.path.join(steam, 'steamapps', 'libraryfolders.vdf')
            if os.path.exists(vdf):
                libs += [p.replace('\\\\', '\\') for p in re.findall(r'"path"\s+"([^"]+)"', open(vdf, encoding='utf-8', errors='replace').read())]
    except Exception:
        pass
    seen, out = set(), []
    for l in libs:
        k = os.path.normcase(os.path.normpath(l))
        if k not in seen: seen.add(k); out.append(os.path.normpath(l))
    return out


def _find_game():
    for lib in _steam_libraries():
        p = os.path.join(lib, 'steamapps', 'common', 'Rising Storm 2')
        if os.path.exists(os.path.join(p, 'Binaries', 'Win64', 'VNEditor.exe')): return p
    return r'C:\Program Files (x86)\Steam\steamapps\common\Rising Storm 2'


_cache = {}


def cfg():
    """Resolved settings (dict). Keys: game_root, user_game, server_root, umodel, steamcmd, blender, steam_user,
    workshop_staging, src_dir (falls back to ROEditor.ini ModPackagesInPath)."""
    file_cfg = {}; error = ''
    if os.path.exists(CONFIG_FILE):
        try: file_cfg = json.load(open(CONFIG_FILE, encoding='utf-8-sig'))
        except Exception as e: error = '%s: %s' % (CONFIG_FILE, e)

    def get(key, default_fn):
        v = os.environ.get('RS2MCP_' + key.upper()) or file_cfg.get(key)
        if v: return os.path.normpath(v) if key not in ('steam_user',) else v
        if key not in _cache: _cache[key] = default_fn()
        return _cache[key]

    c = {}
    c['game_root'] = get('game_root', _find_game)
    c['user_game'] = get('user_game', lambda: os.path.join(_documents(), 'My Games', 'Rising Storm 2', 'ROGame'))
    c['server_root'] = get('server_root', lambda: '')
    c['umodel'] = get('umodel', lambda: '')
    c['steamcmd'] = get('steamcmd', lambda: '')
    c['blender'] = get('blender', lambda: '')
    c['steam_user'] = get('steam_user', lambda: '')
    c['workshop_staging'] = get('workshop_staging', lambda: os.path.join(ROOT, 'workshop-staging'))
    c['src_dir'] = get('src_dir', lambda: '')
    c['work_dir'] = get('work_dir', lambda: os.path.join(ROOT, 'work'))
    c['editor_mode'] = (os.environ.get('RS2MCP_EDITOR_MODE') or file_cfg.get('editor_mode') or 'hidden').lower()
    c['show_commandlet_console'] = str(os.environ.get('RS2MCP_SHOW_COMMANDLET_CONSOLE') or
                                       file_cfg.get('show_commandlet_console') or '').lower() in ('1', 'true', 'yes')
    try: c['editor_lease_minutes'] = float(os.environ.get('RS2MCP_EDITOR_LEASE_MINUTES') or file_cfg.get('editor_lease_minutes') or 15)
    except ValueError: c['editor_lease_minutes'] = 15.0
    c['config_error'] = error
    return c


def game(*p): return os.path.join(cfg()['game_root'], *p)
def user(*p): return os.path.join(cfg()['user_game'], *p)
def bin64(*p): return game('Binaries', 'Win64', *p)
def work(*p):
    d = os.path.join(cfg()['work_dir'], *p)
    os.makedirs(d if not os.path.splitext(d)[1] else os.path.dirname(d), exist_ok=True)
    return d


EDITOR_EXE = lambda: bin64('VNEditor.exe')
GAME_EXE = lambda: bin64('VNGame.exe')
LOGS = lambda: user('Logs')

# Package search roots, in the order the engine's own lookups make sense for a modder
def package_roots():
    return [user('Unpublished', 'CookedPC'), user('Published', 'CookedPC'), game('ROGame', 'BrewedPC'),
            game('ROGame', 'Content'), game('ROGame', 'Unpublished'),
            game('Binaries', 'Win64', 'steamapps', 'workshop', 'content', APP_ID_GAME),
            os.path.join(os.path.dirname(os.path.dirname(cfg()['game_root'])), 'workshop', 'content', APP_ID_GAME)]

PACKAGE_EXTS = ('.upk', '.u', '.roe', '.udk')
