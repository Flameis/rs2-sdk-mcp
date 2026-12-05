"""UnrealScript source (the SDK's Development\\Src and your mod folders), the SDK reference tables parsed live from
those sources, the shipped inis and the running editor, and mod projects."""
import os, re, time
from typing import List, Literal
from ..protocol import tool, resource, ToolError
from .. import env
from . import config_tools as cfgt

CLASS_RX = re.compile(r'^\s*class\s+(\w+)\s+extends\s+([\w.]+)(.*?);', re.S | re.M | re.I)
EXEC_RX = re.compile(r'\bexec\s+(?:(?:simulated|final|reliable|server|client|unreliable|static|native|event)\s+)*function\s+(?:[\w<>]+\s+)?(\w+)\s*\(([^)]*)\)', re.I)
FUNC_RX = re.compile(r'^\s*((?:\w+\s+)*?)(function|event)\s+(?:[\w<>]+\s+)?(\w+)\s*\(([^)]*)\)', re.M | re.I)
CONFIG_RX = re.compile(r'^\s*var\s*(?:\([\w,\s]*\))?\s*((?:\w+\s+)*?)config(?:\s*\(\s*(\w+)\s*\))?\s+((?:\w+\s+)*?)([\w<>,\s.]+?)\s+([\w, \[\]]+);', re.M | re.I)
_cache = {}


def src_roots(scope='all'):
    roots = []
    if scope in ('sdk', 'all'): roots.append(('sdk', env.game('Development', 'Src')))
    if scope in ('mods', 'all'):
        d = env.cfg()['src_dir']
        if not d:
            try: d = (cfgt.ini_values(env.user('Config', 'ROEditor.ini'), 'ModPackages', 'ModPackagesInPath') or [''])[0]
            except Exception: d = ''
        if d and os.path.isdir(d): roots.append(('mods', d))
    return roots


def _strip(t):
    t = re.sub(r'/\*.*?\*/', '', t, flags=re.S)
    return re.sub(r'//[^\n]*', '', t)


def index(scope='all'):
    key = scope
    roots = src_roots(scope)
    stamp = tuple((r, os.path.getmtime(r)) for _, r in roots if os.path.exists(r))
    if key in _cache and _cache[key][0] == stamp and time.time() - _cache[key][2] < 300: return _cache[key][1]
    classes = {}
    for origin, root in roots:
        for dp, dn, fs in os.walk(root):
            dn[:] = [d for d in dn if not d.startswith('.')]
            if os.path.basename(dp).lower() != 'classes': continue
            pkg = os.path.basename(os.path.dirname(dp))
            for f in fs:
                if not f.lower().endswith('.uc'): continue
                path = os.path.join(dp, f)
                try: text = open(path, encoding='latin-1').read()
                except OSError: continue
                body = _strip(text)
                m = CLASS_RX.search(body)
                if not m: continue
                dpm = re.search(r'defaultproperties\s*\{(.*)\}', body, re.S | re.I)
                classes[m.group(1).lower()] = {'name': m.group(1), 'parent': m.group(2).split('.')[-1], 'mods': ' '.join(m.group(3).split()),
                                               'package': pkg, 'file': path, 'origin': origin, 'body': body,
                                               'defaults': dpm.group(1) if dpm else ''}
    _cache[key] = (stamp, classes, time.time())
    return classes


def ancestors(C, name):
    out = []; n = name.lower()
    while n in C and len(out) < 60:
        n = C[n]['parent'].lower(); out.append(C[n]['name'] if n in C else n)
    return out


def default(c, prop):
    m = re.search(r'^\s*%s\s*=\s*"?([^"\n]*?)"?\s*$' % prop, c['defaults'], re.M | re.I)
    return m.group(1).strip() if m else ''


@tool(read_only=True)
def source_search(pattern: str, scope: Literal['sdk', 'mods', 'all'] = 'all', path_filter: str = '', context: int = 0,
                  max_results: int = 80) -> dict:
    """Regex search over UnrealScript source: the SDK's Development\\Src (Core, Engine, GameFramework, UnrealEd,
    ROGame, ROGameContent, WebAdmin, ...) and/or your mod folders (ROEditor.ini ModPackagesInPath).

    Args:
      pattern: regex (case-insensitive).
      scope: sdk, mods or all.
      path_filter: regex on the file path (e.g. ROGame\\\\Classes\\\\ROWeap).
      context: lines of context around each hit.
      max_results: most hits.
    """
    rx = re.compile(pattern, re.I); pf = re.compile(path_filter, re.I) if path_filter else None
    hits = []; files = 0
    for origin, root in src_roots(scope):
        for dp, dn, fs in os.walk(root):
            dn[:] = [d for d in dn if not d.startswith('.')]
            for f in fs:
                if not f.lower().endswith(('.uc', '.uci', '.int', '.ini')): continue
                p = os.path.join(dp, f)
                if pf and not pf.search(p): continue
                try: lines = open(p, encoding='latin-1').read().splitlines()
                except OSError: continue
                files += 1
                for i, l in enumerate(lines):
                    if rx.search(l):
                        h = {'file': p, 'line': i + 1, 'text': l.strip()[:300]}
                        if context: h['context'] = lines[max(0, i - context):i + context + 1]
                        hits.append(h)
                        if len(hits) >= max_results: return {'hits': hits, 'truncated': True, 'files_searched': files}
    return {'hits': hits, 'truncated': False, 'files_searched': files}


@tool(read_only=True)
def source_class(name: str, show: Literal['summary', 'source'] = 'summary', start_line: int = 1, max_lines: int = 400) -> dict:
    """A class from the SDK or mod source: package, file, parent chain, modifiers, functions (exec marked), config
    variables, direct subclasses and its default properties; or its source text.

    Args:
      name: class name.
      show: summary or source.
      start_line: first line for show=source.
      max_lines: lines for show=source.
    """
    C = index('all'); c = C.get(name.lower())
    if not c: raise ToolError('No class %s in the SDK or mod sources' % name)
    if show == 'source':
        lines = open(c['file'], encoding='latin-1').read().splitlines()
        return {'file': c['file'], 'lines': len(lines), 'from': start_line,
                'text': '\n'.join('%5d  %s' % (i + start_line, l) for i, l in enumerate(lines[start_line - 1:start_line - 1 + max_lines]))}
    funcs = []
    for m in FUNC_RX.finditer(c['body']):
        mods = m.group(1).split()
        funcs.append(('exec ' if 'exec' in [x.lower() for x in mods] else '') + '%s(%s)' % (m.group(3), ' '.join(m.group(4).split())))
    cfgv = [{'name': m.group(5).strip(), 'type': ' '.join(m.group(4).split()), 'file': m.group(2) or ''} for m in CONFIG_RX.finditer(c['body'])]
    kids = sorted(x['name'] for x in C.values() if x['parent'].lower() == c['name'].lower())
    cm = re.search(r'config\((\w+)\)', c['mods'], re.I)
    return {'name': c['name'], 'package': c['package'], 'origin': c['origin'], 'file': c['file'], 'parents': ancestors(C, name),
            'modifiers': c['mods'], 'config_file': cm.group(1) if cm else '', 'functions': funcs, 'config_vars': cfgv,
            'subclasses': kids, 'defaultproperties': c['defaults'].strip()[:6000]}


@tool(read_only=True)
def source_subclasses(name: str, recursive: bool = True, placeable_only: bool = False) -> list:
    """Classes that extend a class (directly or all the way down), from SDK and mod sources.

    Args:
      name: base class.
      recursive: include indirect subclasses.
      placeable_only: only classes the editor can place.
    """
    C = index('all'); want = name.lower(); out = []
    for c in C.values():
        chain = [c['parent'].lower()] if not recursive else [a.lower() for a in ancestors(C, c['name'])]
        if want in chain and (not placeable_only or _placeable(C, c)):
            out.append({'name': c['name'], 'package': c['package'], 'parent': c['parent']})
    return sorted(out, key=lambda x: (x['package'], x['name']))


def _placeable(C, c):
    n = c['name'].lower()
    while n in C:
        mods = C[n]['mods'].lower()
        if n == c['name'].lower() and re.search(r'\babstract\b', mods): return False
        if re.search(r'\bnotplaceable\b', mods): return False
        if re.search(r'\bplaceable\b', mods): return True
        n = C[n]['parent'].lower()
    return False


def _ref_exec(C, flt):
    out = []
    for c in C.values():
        for m in EXEC_RX.finditer(c['body']):
            out.append({'command': m.group(1), 'params': ' '.join(m.group(2).split()), 'class': c['name'], 'package': c['package']})
    return out


def _ref_kismet(C, flt):
    out = []
    bases = {'sequenceaction': 'Action', 'sequenceevent': 'Event', 'sequencecondition': 'Condition', 'sequencevariable': 'Variable'}
    for c in C.values():
        if re.search(r'\babstract\b', c['mods'], re.I): continue
        kind = next((bases[a.lower()] for a in ancestors(C, c['name']) if a.lower() in bases), None)
        if kind: out.append({'name': default(c, 'ObjName') or c['name'], 'category': default(c, 'ObjCategory'), 'kind': kind,
                             'class': c['name'], 'package': c['package']})
    return out


def _ref_placeable(C, flt):
    return [{'class': c['name'], 'parent': c['parent'], 'package': c['package'], 'group': (re.search(r'ClassGroup\(([^)]*)\)', c['mods'], re.I) or [None, ''])[1]}
            for c in C.values() if _placeable(C, c)]


def _ref_config(C, flt):
    out = []
    for c in C.values():
        cm = re.search(r'config\((\w+)\)', c['mods'], re.I)
        for m in CONFIG_RX.finditer(c['body']):
            out.append({'class': c['name'], 'package': c['package'], 'section': '%s.%s' % (c['package'], c['name']),
                        'file': m.group(2) or (cm.group(1) if cm else '(inherited)'), 'var': m.group(5).strip(),
                        'type': ' '.join(m.group(4).split())})
    return out


def _ref_commandlets(C, flt):
    from .commandlet_tools import commandlet_list
    return commandlet_list()


def _ref_editor_commands(C, flt):
    out = []
    for f in (env.game('Engine', 'Config', 'BaseEditor.ini'), env.game('ROGame', 'Config', 'DefaultEditor.ini')):
        if not os.path.exists(f): continue
        for s, k, v, _ in cfgt.parse(cfgt.read_ini(f)[0]):
            if k.lstrip('+.') == 'EditorCommands':
                d = dict(re.findall(r'(\w+)="([^"]*)"', v))
                out.append({'set': d.get('Parent'), 'command': d.get('CommandName'), 'exec': d.get('ExecCommand'), 'source': os.path.basename(f)})
    return out


def _ref_key_bindings(C, flt):
    out = []
    for f in (env.game('Engine', 'Config', 'BaseEditorKeyBindings.ini'), env.game('ROGame', 'Config', 'DefaultEditorKeyBindings.ini')):
        if not os.path.exists(f): continue
        for s, k, v, _ in cfgt.parse(cfgt.read_ini(f)[0]):
            if 'KeyBindings' in k:
                d = {a: c for a, _, c in re.findall(r'(\w+)=("?)([^,")]*)\2', v)}
                out.append({'section': s, **d, 'source': os.path.basename(f)})
    return out


def _ref_menus(C, flt):
    from .editor_tools import editor_menu
    return editor_menu()


def _ref_factories(C, flt):
    from .content_tools import asset_factories
    r = asset_factories(); return [{'class': x, 'kind': 'factory'} for x in r['factories']] + [{'class': x, 'kind': 'exporter'} for x in r['exporters']]


REF = {'exec': _ref_exec, 'kismet': _ref_kismet, 'placeable': _ref_placeable, 'config': _ref_config,
       'commandlets': _ref_commandlets, 'editor_commands': _ref_editor_commands, 'key_bindings': _ref_key_bindings,
       'menus': _ref_menus, 'factories': _ref_factories}


@tool(read_only=True)
def sdk_reference(topic: Literal['exec', 'kismet', 'placeable', 'config', 'commandlets', 'editor_commands', 'key_bindings',
                                 'menus', 'factories'],
                  filter: str = '', package: str = '', scope: Literal['sdk', 'mods', 'all'] = 'sdk', limit: int = 300) -> dict:
    """SDK reference tables built live from the SDK itself:
    exec = console commands (exec functions) by class; kismet = Kismet actions/events/conditions/variables with their
    editor names and categories; placeable = actor classes the editor can place; config = config variables with the
    ini file and section; commandlets = the `help list` catalogue; editor_commands = EditorCommands in BaseEditor.ini
    (Matinee, Curve Editor); key_bindings = editor key bindings; menus = the running editor's main menu with ids;
    factories = import/create factories and exporters loaded in the running editor.

    Args:
      topic: which table.
      filter: regex over each row.
      package: only rows of this script package (ROGame, Engine, ...).
      scope: sources for the script-based topics (sdk, mods or all).
      limit: most rows.
    """
    C = index(scope) if topic in ('exec', 'kismet', 'placeable', 'config') else None
    rows = REF[topic](C, filter)
    rx = re.compile(filter, re.I) if filter else None
    rows = [r for r in rows if (not rx or rx.search(' '.join(str(v) for v in r.values())))
            and (not package or str(r.get('package', '')).lower() == package.lower())]
    rows.sort(key=lambda r: tuple(str(r.get(k, '')) for k in ('package', 'class', 'category', 'name', 'command', 'id')))
    return {'topic': topic, 'count': len(rows), 'rows': rows[:limit], 'truncated': len(rows) > limit}


# ---------------------------------------------------------------- mods
@tool(read_only=True)
def mod_list() -> list:
    """Your script package folders (ROEditor.ini ModPackagesInPath): classes, whether make builds them (ModPackages),
    the compiled .u and its age, and whether the folder is a git repository."""
    d = (src_roots('mods') or [(None, '')])[0][1]
    if not d: raise ToolError('ModPackagesInPath is not set in ROEditor.ini')
    built = [x.lower() for x in cfgt.ini_values(env.user('Config', 'ROEditor.ini'), 'ModPackages', 'ModPackages')]
    out_dir = env.user('Unpublished', 'CookedPC', 'Script')
    out = []
    for n in sorted(os.listdir(d)):
        cdir = os.path.join(d, n, 'Classes')
        if not os.path.isdir(cdir): continue
        u = os.path.join(out_dir, n + '.u')
        newest = max((os.path.getmtime(os.path.join(cdir, f)) for f in os.listdir(cdir)), default=0)
        out.append({'package': n, 'classes': len([f for f in os.listdir(cdir) if f.lower().endswith('.uc')]),
                    'in_mod_packages': n.lower() in built, 'compiled': os.path.exists(u),
                    'compiled_is_stale': os.path.exists(u) and os.path.getmtime(u) < newest,
                    'git': os.path.isdir(os.path.join(d, n, '.git'))})
    return out


@tool()
def mod_create(name: str, kind: Literal['mutator', 'empty'] = 'mutator', friendly_name: str = '', description: str = '',
               add_to_mod_packages: bool = True) -> dict:
    """Creates a new script package folder in ModPackagesInPath. 'mutator' writes Classes\\<Name>.uc extending
    ROMutator and the mutator-list entry Config\\RO<Name>.ini ([<Name> ROUIDataProvider_Mutator] with ClassName,
    FriendlyName, Description) so the game lists it; optionally adds it to ROEditor.ini ModPackages so make builds it.
    Refuses an existing folder.

    Args:
      name: package and class name (letters, digits, underscore).
      kind: mutator or empty.
      friendly_name: name shown in the game's mutator list.
      description: description shown there.
      add_to_mod_packages: add to ModPackages.
    """
    if not re.match(r'^[A-Za-z_]\w*$', name): raise ToolError('Bad package name')
    d = (src_roots('mods') or [(None, '')])[0][1]
    if not d: raise ToolError('ModPackagesInPath is not set in ROEditor.ini')
    root = os.path.join(d, name)
    if os.path.exists(root): raise ToolError('%s already exists' % root)
    os.makedirs(os.path.join(root, 'Classes'))
    files = []
    if kind == 'mutator':
        uc = os.path.join(root, 'Classes', name + '.uc')
        open(uc, 'w', newline='\r\n').write(
            'class %s extends ROMutator\n    config(%s);\n\n'
            'function PostBeginPlay()\n{\n    super.PostBeginPlay();\n    `log("%s loaded");\n}\n\n'
            'function NotifyLogin(Controller NewPlayer)\n{\n    super.NotifyLogin(NewPlayer);\n}\n\n'
            'function Mutate(string MutateString, PlayerController Sender)\n{\n    super.Mutate(MutateString, Sender);\n}\n\n'
            'defaultproperties\n{\n}\n' % (name, name, name))
        files.append(uc)
        ini = env.user('Config', 'RO%s.ini' % name)
        if not os.path.exists(ini):
            open(ini, 'w', newline='\r\n').write('[%s ROUIDataProvider_Mutator]\nClassName=%s.%s\nFriendlyName=%s\nDescription=%s\n'
                                                % (name, name, name, friendly_name or name, description))
            files.append(ini)
    mp = None
    if add_to_mod_packages:
        from .config_tools import mod_packages
        mp = mod_packages('add', name)['packages']
    return {'folder': root, 'files': files, 'mod_packages': mp, 'next': 'script_compile, then launch with ?mutator=%s.%s' % (name, name)}


# ---------------------------------------------------------------- resources
@resource('rs2sdk://findings', 'Verified SDK findings', 'What was tested on this SDK install and how it behaved.')
def findings_resource():
    p = os.path.join(env.ROOT, 'docs', 'findings.md')
    if not os.path.exists(p): return 'No findings file on this install (docs/findings.md is not distributed).'
    return open(p, encoding='utf-8').read()


def _table_resource(topic):
    def f():
        r = sdk_reference(topic, limit=100000)
        rows = r['rows']
        if not rows: return '(empty)'
        keys = list(rows[0].keys())
        return '| ' + ' | '.join(keys) + ' |\n|' + '---|' * len(keys) + '\n' + '\n'.join(
            '| ' + ' | '.join(str(x.get(k, '')).replace('|', '\\|') for k in keys) + ' |' for x in rows)
    return f


for _t, _d in (('exec', 'Console commands (exec functions) by class'), ('kismet', 'Kismet nodes'),
               ('placeable', 'Placeable actor classes'), ('config', 'Config variables'),
               ('editor_commands', 'Editor commands from BaseEditor.ini')):
    resource('rs2sdk://reference/' + _t, 'SDK reference: ' + _t, _d + ', parsed from the SDK.')(_table_resource(_t))
