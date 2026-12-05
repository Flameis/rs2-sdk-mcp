"""Editor commands with no editor window: the RS2McpTools helper package's commandlet runs a command file through
the editor's command handler (EXECFILE via the Actor default object's ConsoleCommand), so imports and package
saves run as a plain commandlet job.

EXPERIMENTAL. The tested SDK build's launcher only runs native commandlets: UnrealScript commandlets, the stock
ROGame HelloWorld included, are treated as map names and the game starts (the runner detects this and stops it).
Kept for SDK installs whose launcher runs script commandlets."""
import os, re, shutil, time
from typing import Dict, List
from ..protocol import tool, ToolError
from .. import env, proc, convert
from . import config_tools as cfgt
from . import content_tools as ct

HELPER = 'RS2McpTools'
COMMANDLET = HELPER + '.RS2McpExecCommandlet'
HELPER_SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'helper', HELPER)


def _src_dir():
    d = env.cfg()['src_dir'] or (cfgt.ini_values(env.user('Config', 'ROEditor.ini'), 'ModPackages', 'ModPackagesInPath') or [''])[0]
    if not d or not os.path.isdir(d): raise ToolError('ModPackagesInPath is not set in ROEditor.ini')
    return d


def helper_state():
    d = _src_dir()
    listed = HELPER.lower() in [v.lower() for v in cfgt.ini_values(env.user('Config', 'ROEditor.ini'), 'ModPackages', 'ModPackages')]
    u = env.user('Unpublished', 'CookedPC', 'Script', HELPER + '.u')
    return {'source': os.path.join(d, HELPER), 'source_present': os.path.isdir(os.path.join(d, HELPER)),
            'in_mod_packages': listed, 'compiled': os.path.exists(u), 'compiled_file': u}


@tool()
def helper_install(compile: bool = True, wait_seconds: float = 600) -> dict:
    """EXPERIMENTAL (does not work on the tested SDK build: its launcher only runs native commandlets). Installs the RS2McpTools helper package that headless_exec and headless_import need: copies its source into
    ModPackagesInPath, adds it to ROEditor.ini ModPackages (backup kept) and compiles (make). It is a dev tool
    (ServerSideOnly, never cooked or shipped). Compiling rebuilds every package in ModPackages.

    Args:
      compile: run make afterwards.
      wait_seconds: wait this long for make before returning a job id.
    """
    st = helper_state()
    dst = st['source']
    if os.path.isdir(dst): shutil.rmtree(dst)
    shutil.copytree(HELPER_SRC, dst)
    mp = cfgt.mod_packages('add', HELPER)
    res = {'source': dst, 'mod_packages': mp['packages']}
    if compile:
        from .commandlet_tools import script_compile
        res['compile'] = script_compile(wait_seconds=wait_seconds)
    res['state'] = helper_state()
    return res


def _run_file(j, path, unattended, timeout):
    return proc.run_commandlet(j, COMMANDLET, '"%s"' % path, True, unattended, timeout, 600)


@tool()
def headless_exec(commands: List[str], unattended: bool = False, wait_seconds: float = 300, timeout_seconds: int = 1800) -> dict:
    """EXPERIMENTAL (see helper_install). Runs editor commands with no editor window, as a commandlet job: the commands are written to a file and run by
    RS2McpTools.RS2McpExecCommandlet through the editor's command handler. Useful for NEW <Factory> imports,
    SET <FactoryClass> <prop> <value> (factory defaults), OBJ SAVEPACKAGE and other non-viewport commands. Packages
    exist only for the run, so end with OBJ SAVEPACKAGE. Needs helper_install once.

    Args:
      commands: editor commands, one per item.
      unattended: add -unattended (fails if the start-up script check says scripts are outdated).
      wait_seconds: wait this long before returning a job id.
      timeout_seconds: stop the run after this long.
    """
    st = helper_state()
    if not st['compiled']: raise ToolError('The RS2McpTools helper is not compiled; run helper_install first. (%s)' % st)
    path = env.work('exec', 'exec-%s.txt' % time.strftime('%Y%m%d-%H%M%S'))
    open(path, 'w', encoding='utf-8', newline='\r\n').write('\n'.join(commands) + '\n')
    def run(j):
        r = _run_file(j, path, unattended, timeout_seconds)
        r['command_file'] = path
        r['executed'] = any('RS2MCP: returned' in l for l in r.get('output', []))
        return r
    return proc.wait_view(proc.start_job('headless', 'exec %d commands' % len(commands), run), wait_seconds)


@tool()
def headless_import(package: str, items: List[Dict[str, str]], save_file: str = '', overwrite: bool = False,
                    unattended: bool = False, wait_seconds: float = 600) -> dict:
    """EXPERIMENTAL (see helper_install). Imports several files into a new package and saves it, with no editor
    window (one commandlet run). Each item:
    {"file": path, "name": asset name, "group": group, "factory": optional, plus any factory option, e.g.
    "CompressionSettings": "TC_Normalmap", "LODGroup": "TEXTUREGROUP_WorldNormalMap"}. OBJ files are converted to
    ASE. Default save file: Unpublished\\CookedPC\\Packages\\<package>\\<package>.upk. Refuses a package name that
    already exists elsewhere on disk (the run starts empty, so saving would replace it with only these objects).

    Args:
      package: new package name.
      items: files to import, with names, groups and options.
      save_file: target .upk.
      overwrite: allow replacing save_file if it exists.
      unattended: add -unattended.
      wait_seconds: wait this long before returning a job id.
    """
    save = os.path.abspath(save_file or env.user('Unpublished', 'CookedPC', 'Packages', package, package + '.upk'))
    others = [p for p in ct.existing_package_files(package) if os.path.normcase(p) != os.path.normcase(save)]
    if others: raise ToolError('A package named %s already exists at %s; pick another name.' % (package, others[0]))
    if os.path.exists(save) and not overwrite: raise ToolError('%s exists; pass overwrite=true' % save)
    os.makedirs(os.path.dirname(save), exist_ok=True)
    cmds, notes = [], []
    for it in items:
        it = dict(it); src = os.path.abspath(it.pop('file')); ext = os.path.splitext(src)[1].lower()
        if not os.path.exists(src): raise ToolError('No such file: %s' % src)
        fac = it.pop('factory', '') or ct.FACTORY_BY_EXT.get('.ase' if ext == '.obj' else ext)
        if ext == '.obj':
            ase = env.work('convert', os.path.splitext(os.path.basename(src))[0] + '.ase')
            v, f, m = convert.obj_to_ase(src, ase); src = ase; notes.append('%s: OBJ -> ASE (%d tris)' % (ase, f))
        if not fac: raise ToolError('No factory for %s' % src)
        name = it.pop('name', '') or os.path.splitext(os.path.basename(src))[0]
        group = it.pop('group', '')
        c = 'NEW %s PACKAGE=%s%s NAME=%s FILE="%s"' % (fac, package, (' GROUP=%s' % group) if group else '', name, src)
        for k, v in it.items(): c += ' %s=%s' % (k, v)
        cmds.append(c)
    cmds.append('OBJ SAVEPACKAGE PACKAGE=%s FILE="%s"' % (package, save))
    before = os.path.getmtime(save) if os.path.exists(save) else 0
    v = headless_exec(cmds, unattended, wait_seconds)
    if v.get('status') == 'done':
        r = v.get('result', {})
        r['saved'] = os.path.exists(save) and os.path.getmtime(save) > before
        r['save_file'] = save; r['notes'] = notes
        r['failed_imports'] = [l for l in r.get('output', []) if re.search(r'Failed factoring|Unrecognized or missing factor', l)]
        ct._index['built'] = 0
    return v
