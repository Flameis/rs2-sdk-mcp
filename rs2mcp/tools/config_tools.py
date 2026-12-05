"""Ini files (user RO*.ini, game Default*.ini, engine Base*.ini, localization .int): read and edit, keeping the
file's encoding, line endings and layout. UE3 inis allow repeated keys (ModPackages=, EditPackages=)."""
import os, re, shutil, time
from typing import List, Literal
from ..protocol import tool, ToolError
from .. import env


def _decode(raw):
    if raw.startswith(b'\xff\xfe'): return raw[2:].decode('utf-16-le'), 'utf-16-le', b'\xff\xfe'
    if raw.startswith(b'\xef\xbb\xbf'): return raw[3:].decode('utf-8'), 'utf-8', b'\xef\xbb\xbf'
    return raw.decode('utf-8', 'replace') if _is_utf8(raw) else raw.decode('latin-1'), 'utf-8' if _is_utf8(raw) else 'latin-1', b''


def _is_utf8(raw):
    try: raw.decode('utf-8'); return True
    except UnicodeDecodeError: return False


def resolve(file):
    if os.path.isabs(file) and os.path.exists(file): return file
    for d in (env.user('Config'), env.game('ROGame', 'Config'), env.game('Engine', 'Config'),
              env.user('Localization', 'INT'), env.game('ROGame', 'Localization', 'INT')):
        p = os.path.join(d, file)
        if os.path.exists(p): return p
    raise ToolError('Ini not found: %s' % file)


def read_ini(path):
    """-> (lines without endings, encoding, bom, endings per line, newline for added lines). Files can mix CRLF
    and LF (ROEditor.ini does), so each line keeps its own ending."""
    text, enc, bom = _decode(open(path, 'rb').read())
    raw = text.splitlines(keepends=True)
    lines = [l.rstrip('\r\n') for l in raw]
    ends = [l[len(s):] for l, s in zip(raw, lines)]
    nl = '\r\n' if text.count('\r\n') * 2 >= text.count('\n') else '\n'
    return lines, enc, bom, (ends, nl)




def parse(lines):
    """-> [(section, key, value, line index)]"""
    out, sec = [], ''
    for i, l in enumerate(lines):
        s = l.strip()
        if not s or s.startswith(';'): continue
        m = re.match(r'^\[(.+)\]$', s)
        if m: sec = m.group(1); continue
        if '=' in s:
            k, v = s.split('=', 1); out.append((sec, k.strip(), v, i))
    return out


def ini_values(path, section, key):
    lines, *_ = read_ini(path)
    return [v for s, k, v, _ in parse(lines) if s.lower() == section.lower() and k.lower() == key.lower()]


@tool(read_only=True)
def config_files() -> dict:
    """Ini and localization files: your user configs (Documents\\...\\ROGame\\Config, the ones the game and editor
    use), the game's Default*.ini and the engine's Base*.ini they are built from, and localization .int files."""
    def ls(d, ext=('.ini',)):
        return sorted(f for f in os.listdir(d) if f.lower().endswith(ext)) if os.path.isdir(d) else []
    return {'user_config': {'dir': env.user('Config'), 'files': ls(env.user('Config'))},
            'game_defaults': {'dir': env.game('ROGame', 'Config'), 'files': ls(env.game('ROGame', 'Config'))},
            'engine_base': {'dir': env.game('Engine', 'Config'), 'files': ls(env.game('Engine', 'Config'))},
            'user_localization': {'dir': env.user('Localization', 'INT'), 'files': ls(env.user('Localization', 'INT'), ('.int',))}}


@tool(read_only=True)
def config_read(file: str, section: str = '', key: str = '', list_sections: bool = False) -> dict:
    """Reads an ini or .int: one section (all keys, repeated keys kept in order), one key's values, or the section
    list. file may be a bare name (searched in user Config, game Config, engine Config, Localization\\INT) or a path.

    Args:
      file: e.g. ROEditor.ini, ROEngine.ini, DefaultGame.ini, BaseEditor.ini, MutExtras.int.
      section: section name, e.g. ModPackages, Engine.GameEngine, ROGame.ROGameInfo.
      key: only this key.
      list_sections: return the section names with key counts.
    """
    path = resolve(file); lines, enc, _, _ = read_ini(path); items = parse(lines)
    if list_sections or not section:
        secs = {}
        for s, *_ in items: secs[s] = secs.get(s, 0) + 1
        return {'file': path, 'encoding': enc, 'sections': secs}
    sel = [(k, v) for s, k, v, _ in items if s.lower() == section.lower() and (not key or k.lower() == key.lower())]
    return {'file': path, 'section': section, 'entries': [{'key': k, 'value': v} for k, v in sel]}


@tool(destructive=True)
def config_set(file: str, section: str, key: str, value: str = '', mode: Literal['replace', 'add', 'remove', 'remove_all'] = 'replace',
               allow_game_install: bool = False) -> dict:
    """Edits an ini key, keeping the file's encoding and line endings; a timestamped backup is written next to it.
    replace: set the single value (all repeats of the key become one line); add: append another line with this key
    (repeated-key lists like ModPackages); remove: delete lines with this key and value; remove_all: delete every
    line with this key. Files in the game install are refused unless allow_game_install (edit the user copies).

    Args:
      file: ini name or path.
      section: section name (created if missing).
      key: key.
      value: value.
      mode: replace, add, remove or remove_all.
      allow_game_install: allow editing files under the game install.
    """
    path = resolve(file)
    if os.path.normcase(path).startswith(os.path.normcase(env.cfg()['game_root'])) and not allow_game_install:
        raise ToolError('%s is in the game install; edit the user copy, or pass allow_game_install=true.' % path)
    lines, enc, bom, (ends, nl) = read_ini(path)
    rows = [[l, e] for l, e in zip(lines, ends)]          # each line keeps its own ending
    if rows and not rows[-1][1]: rows[-1][1] = nl          # so appended lines start on a new line
    items = parse(lines)
    hits = [i for s, k, v, i in items if s.lower() == section.lower() and k.lower() == key.lower()
            and (mode != 'remove' or v.strip() == value.strip())]
    sec_lines = [i for i, l in enumerate(lines) if l.strip().lower() == '[%s]' % section.lower()]
    before = [lines[i] for i in hits] if mode != 'add' else []
    if mode in ('remove', 'remove_all'):
        for i in sorted(hits, reverse=True): del rows[i]
    elif mode == 'replace' and hits:
        rows[hits[0]][0] = '%s=%s' % (key, value)
        for i in sorted(hits[1:], reverse=True): del rows[i]
    else:
        if not sec_lines:
            if rows and rows[-1][0].strip(): rows.append(['', nl])
            rows += [['[%s]' % section, nl], ['%s=%s' % (key, value), nl]]
        else:
            start = sec_lines[0]; end = start              # after the last entry of the section
            for j in range(start + 1, len(rows)):
                if re.match(r'^\s*\[.+\]\s*$', rows[j][0]): break
                if rows[j][0].strip(): end = j
            rows.insert(end + 1, ['%s=%s' % (key, value), nl])
    bak = '%s.rs2mcp-%s.bak' % (path, time.strftime('%Y%m%d-%H%M%S'))
    shutil.copy2(path, bak)
    open(path, 'wb').write(bom + ''.join(l + e for l, e in rows).encode(enc))
    return {'file': path, 'backup': bak, 'mode': mode, 'removed_or_replaced': before,
            'now': ini_values(path, section, key)}


@tool()
def mod_packages(action: Literal['list', 'add', 'remove'] = 'list', name: str = '') -> dict:
    """The script packages `make` compiles: ROEditor.ini [ModPackages] (ModPackagesInPath = where their source
    folders are, ModOutputDir = where the .u files go, ModPackages= one line per package, compiled in order).

    Args:
      action: list, add or remove.
      name: package name for add/remove.
    """
    path = env.user('Config', 'ROEditor.ini')
    if action != 'list':
        if not name: raise ToolError('name is required')
        cur = [v.lower() for v in ini_values(path, 'ModPackages', 'ModPackages')]
        if action == 'add' and name.lower() in cur: return {'unchanged': True, 'packages': ini_values(path, 'ModPackages', 'ModPackages')}
        config_set(path, 'ModPackages', 'ModPackages', name, 'add' if action == 'add' else 'remove')
    return {'file': path, 'source_dir': (ini_values(path, 'ModPackages', 'ModPackagesInPath') or [''])[0],
            'output_dir': (ini_values(path, 'ModPackages', 'ModOutputDir') or [''])[0],
            'packages': ini_values(path, 'ModPackages', 'ModPackages')}
