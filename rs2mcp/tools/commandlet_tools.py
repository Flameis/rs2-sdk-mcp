"""Commandlets (VNEditor.exe <name> ...), script compiling, cooking, and the job tools that follow long runs."""
import json, os, re, time
from typing import List
from ..protocol import tool, ToolError
from .. import env, proc


def _parse_help_list(lines):
    out = []
    for l in lines:
        m = re.match(r'^(?:\[[\d.]+\]\s*)?Log:\s+(\w+)\.(\w+)\s+-\s?(.*)$', l)
        if m: out.append({'package': m.group(1), 'name': m.group(2), 'description': m.group(3).strip()})
    return out


def _catalogue(refresh=False):
    cache = env.work('cache', 'commandlets.json')
    if not refresh and os.path.exists(cache) and os.path.getmtime(cache) > os.path.getmtime(env.EDITOR_EXE()):
        return json.load(open(cache, encoding='utf-8'))
    j = proc.Job('commandlet', 'help list')
    r = proc.run_commandlet(j, 'help', 'list', timeout=300)
    j.status = 'done'; j.result = r; j.ended = time.time(); j.done.set()
    lst = _parse_help_list(r.get('output', []))
    if not lst: raise ToolError('help list returned nothing; log: %s' % r.get('log'))
    json.dump(lst, open(cache, 'w', encoding='utf-8'), indent=1)
    return lst


@tool(read_only=True)
def commandlet_list(filter: str = '', refresh: bool = False) -> list:
    """Every commandlet the SDK registers, with its own one-line description, from the SDK's `help list` commandlet
    (cached until VNEditor.exe changes). Run any of them with commandlet_run.

    Args:
      filter: regex on name or description.
      refresh: run `help list` again.
    """
    rx = re.compile(filter, re.I) if filter else None
    return [c for c in _catalogue(refresh) if not rx or rx.search(c['name']) or rx.search(c['description'])]


@tool(read_only=True)
def commandlet_help(name: str) -> dict:
    """Usage text of one commandlet from the SDK's `help <name>` (the "view help online?" question is answered No).

    Args:
      name: commandlet name, e.g. BatchExport, ResavePackages, PkgInfo.
    """
    j = proc.Job('commandlet', 'help ' + name)
    r = proc.run_commandlet(j, 'help', name, timeout=180)
    j.status = 'done'; j.result = r; j.ended = time.time(); j.done.set()
    keep = [re.sub(r'^\[[\d.]+\]\s*Log:\s?', '', l) for l in r['output'] if 'Log:' in l and 'Initializing Editor' not in l
            and 'Encountered missing default brush' not in l and 'Executing Class' not in l]
    return {'commandlet': name, 'help': keep, 'log': r['log'], 'dialogs': r['dialogs']}


@tool()
def commandlet_run(name: str, args: str = '', wait_seconds: float = 300, timeout_seconds: int = 3600,
                   silence_seconds: int = 900, use_unpublished: bool = True, unattended: bool = True,
                   extra_switches: str = '') -> dict:
    """Runs any SDK commandlet (VNEditor.exe <name> <args> -nopause -useunpublished -abslog=<file>) as a background
    job with no window (not even the engine's console). It runs with -unattended; if the start-up script check fails
    ("Scripts are outdated", fatal then) it runs once more without, answering that question No. Any other dialog is
    reported, and the run stops if one stays open for 2 minutes. Stops on log silence or timeout. Returns the result if it ends
    within wait_seconds, otherwise a job id for job_wait. Packages are best given as full file paths (BatchExport
    silently finds nothing for a bare name). Note: commandlets that rewrite packages (ResavePackages, FixupRedirects,
    SetPackageFlags, MergePackages, Conform, StripSource, ...) change files.

    Args:
      name: commandlet name (see commandlet_list), e.g. PkgInfo, BatchExport, DiffPackages, PerformMapCheck.
      args: its arguments as one string.
      wait_seconds: wait this long for the result before returning a job id.
      timeout_seconds: stop the run after this long.
      silence_seconds: stop if the log does not grow for this long.
      use_unpublished: add -useunpublished (finds your Unpublished content and scripts).
      unattended: add -unattended (default; falls back to a run without it if the script check fails).
      extra_switches: more switches, e.g. -full.
    """
    j = proc.start_job('commandlet', '%s %s' % (name, args), lambda j: proc.run_commandlet(
        j, name, args, use_unpublished, unattended, timeout_seconds, silence_seconds, extra=extra_switches))
    return proc.wait_view(j, wait_seconds)


def _mod_packages():
    from .config_tools import ini_values
    return ini_values(env.user('Config', 'ROEditor.ini'), 'ModPackages', 'ModPackages')


SWAP_BACKUP = lambda: env.work('ini-swap', 'ROEditor.ini.swap-backup')


def restore_swapped_ini():
    """If a previous packages= compile was cut off (crash, killed server), put the original ROEditor.ini back."""
    b = SWAP_BACKUP()
    if os.path.exists(b):
        ini = env.user('Config', 'ROEditor.ini')
        with open(b, 'rb') as f: data = f.read()
        with open(ini, 'wb') as f: f.write(data)
        os.remove(b)
        return True
    return False


def _swap_mod_packages(packages):
    """Writes ROEditor.ini with [ModPackages] listing only `packages` (other keys and sections untouched). Keeps the
    original bytes in a backup file until restore. Returns the original bytes."""
    ini = env.user('Config', 'ROEditor.ini')
    with open(ini, 'rb') as f: original = f.read()
    with open(SWAP_BACKUP(), 'wb') as f: f.write(original)
    from .config_tools import _decode
    text, enc, bom = _decode(original)
    nl = '\r\n' if '\r\n' in text else '\n'
    lines = text.splitlines(keepends=True)
    out, sec, inserted = [], '', False
    for l in lines:
        s = l.strip()
        m = re.match(r'^\[(.+)\]$', s)
        if m: sec = m.group(1)
        if sec.lower() == 'modpackages' and re.match(r'^ModPackages\s*=', s, re.I):
            if not inserted:
                out += ['ModPackages=%s%s' % (p, nl) for p in packages]; inserted = True
            continue
        out.append(l)
    if not inserted: raise ToolError('ROEditor.ini has no ModPackages= lines to replace')
    with open(ini, 'wb') as f: f.write(bom + ''.join(out).encode(enc))
    return original


@tool()
def script_compile(full: bool = False, packages: List[str] = None, wait_seconds: float = 600, extra_switches: str = '') -> dict:
    """Compiles UnrealScript: the `make` commandlet with -useunpublished, building the ModPackages listed in
    ROEditor.ini [ModPackages] from ModPackagesInPath. With `packages`, only those are compiled: for the run,
    ROEditor.ini lists just them, and the file is restored byte for byte afterwards (also after a failure or timeout;
    a backup on disk repairs it on the next call if the server itself died). Returns the Success/Failure line and
    every source error and warning with file and line.

    Args:
      full: recompile everything listed (-full; note it deletes the listed packages' .u files first).
      packages: compile only these script packages (their source folders must be in ModPackagesInPath).
      wait_seconds: wait this long before returning a job id.
      extra_switches: more make switches (-debug, -warningsaserrors, ...).
    """
    restored = restore_swapped_ini()
    sw = ('-full ' if full else '') + extra_switches

    def run(j):
        if not packages:
            return proc.run_commandlet(j, 'make', '', True, True, 3600, 900, extra=sw)
        ini = env.user('Config', 'ROEditor.ini')
        original = _swap_mod_packages(packages)
        j.note('ROEditor.ini ModPackages temporarily: %s' % ', '.join(packages))
        try:
            r = proc.run_commandlet(j, 'make', '', True, True, 3600, 900, extra=sw)
        finally:
            with open(ini, 'wb') as f: f.write(original)
            same = open(ini, 'rb').read() == original
            if same and os.path.exists(SWAP_BACKUP()): os.remove(SWAP_BACKUP())
            j.note('ROEditor.ini restored byte for byte: %s' % same)
        r['ini_restored'] = same
        r['compiled_only'] = packages
        rx = re.compile(r'\\(%s)\\' % '|'.join(re.escape(p) for p in packages), re.I)
        r['package_messages'] = [m for m in r.get('source_messages', []) if rx.search(m['file'])]
        return r

    def with_real_paths(r):
        # the compiler names mod sources by a virtual ...\Development\Src\<Package>\... path
        try:
            from .config_tools import ini_values
            src = (ini_values(env.user('Config', 'ROEditor.ini'), 'ModPackages', 'ModPackagesInPath') or [''])[0]
        except Exception:
            src = ''
        for key in ('source_messages', 'package_messages'):
            for m in r.get(key, []) or []:
                mm = re.search(r'\\Development\\Src\\(.+)$', m['file'], re.I)
                if src and mm and os.path.exists(os.path.join(src, mm.group(1))): m['source_file'] = os.path.join(src, mm.group(1))
        return r

    inner = run
    run = lambda j: with_real_paths(inner(j))

    j = proc.start_job('make', 'make ' + (' '.join(packages) if packages else '') + ' ' + sw, run)
    v = proc.wait_view(j, wait_seconds)
    if restored: v['recovered'] = 'ROEditor.ini was restored from an interrupted packages= compile first'
    try: v['mod_packages'] = _mod_packages()
    except Exception: pass
    return v


@tool()
def cook_content(packages: List[str], maps: List[str] = None, wait_seconds: float = 900, extra_switches: str = '') -> dict:
    """Cooks (brews) mod content for release with the `brewcontent` commandlet, as the SDK frontend's Cook step does:
    script packages, content packages and maps, with -useunpublished. Output goes to
    Documents\\My Games\\Rising Storm 2\\ROGame\\Published\\CookedPC. Compile scripts first.

    Args:
      packages: script and content package names (e.g. ["MutExtras", "MutExtrasContent"]).
      maps: map names to cook as well.
      wait_seconds: wait this long before returning a job id.
      extra_switches: more switches.
    """
    args = ' '.join(list(packages) + list(maps or []))
    def run(j):
        r = proc.run_commandlet(j, 'brewcontent', args, True, True, 7200, 1200, extra=extra_switches)
        out = env.user('Published', 'CookedPC')
        files = []
        if os.path.isdir(out):
            for dp, _, fs in os.walk(out):
                for f in fs:
                    p = os.path.join(dp, f)
                    if os.path.getmtime(p) >= j.started - 5: files.append({'file': os.path.relpath(p, out), 'bytes': os.path.getsize(p)})
        r['published_dir'] = out; r['written'] = files
        return r
    return proc.wait_view(proc.start_job('cook', 'brewcontent ' + args, run), wait_seconds)


@tool(read_only=True)
def diff_packages(package_a: str, package_b: str, wait_seconds: float = 300) -> dict:
    """Compares the saved property values of two packages (DiffPackages commandlet).

    Args:
      package_a: first package file.
      package_b: second package file.
      wait_seconds: wait before returning a job id.
    """
    return commandlet_run('DiffPackages', '"%s" "%s"' % (package_a, package_b), wait_seconds)


@tool(read_only=True)
def tagged_props(package: str, object_path: str, properties: List[str] = None, wait_seconds: float = 300) -> dict:
    """Saved property values of an object in a package file, as the engine reads them (ShowTaggedProps commandlet).

    Args:
      package: package file.
      object_path: Class.Name or Package.Group.Name as the commandlet expects.
      properties: only these properties.
      wait_seconds: wait before returning a job id.
    """
    a = '"%s" %s' % (package, object_path) + ((' ' + ','.join(properties)) if properties else '')
    return commandlet_run('ShowTaggedProps', a, wait_seconds)


@tool()
def batch_export(package: str, class_name: str, extension: str, out_dir: str = '', wait_seconds: float = 300) -> dict:
    """Exports every object of a class from an (uncooked) package with the editor's exporters (BatchExport
    commandlet): Texture2D -> TGA/BMP/PCX, StaticMesh -> OBJ/T3D, SoundNodeWave -> WAV, ... Cooked stock packages
    export nothing this way (verified); use umodel_export for those.

    Args:
      package: package file path (a bare name finds nothing).
      class_name: class to export.
      extension: file extension picking the exporter (TGA, OBJ, T3D, WAV, ...).
      out_dir: output folder (default work/batchexport/<package>).
      wait_seconds: wait before returning a job id.
    """
    if not os.path.exists(package): raise ToolError('Give the package as a file path: %s' % package)
    out = os.path.abspath(out_dir or env.work('batchexport', os.path.splitext(os.path.basename(package))[0]))
    os.makedirs(out, exist_ok=True)
    v = commandlet_run('BatchExport', '"%s" %s %s "%s"' % (package, class_name, extension, out), wait_seconds)
    v['out_dir'] = out
    v['files'] = sorted(os.listdir(out))[:300]
    return v


# ---------------------------------------------------------------- jobs
@tool(read_only=True)
def job_status(job_id: str, log_tail_lines: int = 40) -> dict:
    """State of a background job (commandlet, compile, cook, ...), its notes, result when done and the tail of its log.

    Args:
      job_id: id returned by the tool that started it.
      log_tail_lines: lines of its log to include.
    """
    return proc.get_job(job_id).view(log_tail_lines)


@tool(read_only=True)
def job_wait(job_id: str, wait_seconds: float = 600) -> dict:
    """Waits for a background job to end (up to wait_seconds) and returns its result.

    Args:
      job_id: job id.
      wait_seconds: longest wait.
    """
    return proc.wait_view(proc.get_job(job_id), wait_seconds, 20)


@tool(read_only=True)
def job_list() -> list:
    """Background jobs started in this session."""
    return [{k: v for k, v in j.view().items() if k in ('id', 'kind', 'label', 'status', 'seconds')} for j in proc.all_jobs()]


@tool(destructive=True)
def job_cancel(job_id: str) -> dict:
    """Stops a running background job (kills its process).

    Args:
      job_id: job id.
    """
    j = proc.get_job(job_id); j._cancel.set(); j.done.wait(15)
    return j.view()
