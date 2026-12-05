"""Content: importing and creating assets in the editor, saving packages, reading packages offline, exporting with
umodel, PSK/PSA files and AnimSets from PSA."""
import contextlib, io, os, re, subprocess, time
from typing import Dict, List, Literal
from ..protocol import tool, ToolError
from .. import editor as ed, env, proc, convert
from ..vendor import upk, psk as pskmod, animset

# Verified on this SDK (2026-11-28): NEW <Factory> PACKAGE= GROUP= NAME= FILE= imports these; options on the same line
# set the factory's properties (e.g. CompressionSettings=TC_Normalmap LODGroup=TEXTUREGROUP_WorldNormalMap).
FACTORY_BY_EXT = {
    '.tga': 'TextureFactory', '.bmp': 'TextureFactory', '.pcx': 'TextureFactory', '.psd': 'TextureFactory',
    '.float': 'TextureFactory', '.dds': 'TextureFactory', '.png': 'TextureFactory',
    '.wav': 'SoundFactory', '.psk': 'SkeletalMeshFactory', '.ase': 'StaticMeshFactory',
    '.fbx': 'FbxFactory', '.dae': 'ColladaFactory', '.ttf': 'TrueTypeFontFactory', '.bik': 'TextureMovieFactory',
    '.swf': 'GFxMovieFactory', '.txt': 'TextBufferFactory',
}
VERIFIED = {'.tga': 'verified', '.png': 'verified', '.wav': 'verified', '.psk': 'verified', '.ase': 'verified',
            '.obj': 'verified (converted to ASE)',
            '.fbx': 'FAILED through the editor command box ("Failed factoring") with Blender FBX 7.4 files, also with '
                    'common export settings; use PSK (skeletal) or OBJ/ASE (static)'}
_session_packages = set()
_index = {'built': 0, 'map': {}}


def _pkg_index(refresh=False):
    if refresh or not _index['map'] or time.time() - _index['built'] > 600:
        m = {}
        for root in env.package_roots():
            if not os.path.isdir(root): continue
            for dp, _, fs in os.walk(root):
                for f in fs:
                    b, e = os.path.splitext(f)
                    if e.lower() in env.PACKAGE_EXTS: m.setdefault(b.lower(), []).append(os.path.join(dp, f))
        _index.update(map=m, built=time.time())
    return _index['map']


def existing_package_files(name):
    return _pkg_index().get(name.lower(), [])


def _resolve_pkg(path_or_name):
    if os.path.exists(path_or_name): return path_or_name
    hits = existing_package_files(os.path.splitext(os.path.basename(path_or_name))[0])
    if not hits: raise ToolError('Package not found: %s (search roots: %s)' % (path_or_name, env.package_roots()))
    return hits[0]


# ---------------------------------------------------------------- editor-side
def _check_package_name(package, allow_existing):
    files = existing_package_files(package)
    if files and package.lower() not in _session_packages and not allow_existing:
        raise ToolError('A package named %s already exists on disk (%s). The editor cannot load packages by command, so '
                        'NEW would create a second, empty package with that name, and saving it would replace the file '
                        'with only the new objects. Use a new package name, or pass allow_existing_package=true if %s is '
                        'already fully loaded in the editor (opened in the Content Browser).' % (package, files[0], package))


@tool()
def asset_import(file: str, package: str, name: str = '', group: str = '', factory: str = '',
                 options: Dict[str, str] = None, if_exists: Literal['fail', 'replace', 'replace_keep_settings'] = 'fail',
                 allow_existing_package: bool = False, wait_seconds: float = 60) -> dict:
    """Imports a file as an asset in the running editor with UE3's factory import command
    (NEW <Factory> PACKAGE= GROUP= NAME= FILE= [options]). Then save with package_save.
    Verified here: textures from TGA and PNG (TextureFactory), sounds from WAV (SoundFactory), skeletal meshes from
    PSK (SkeletalMeshFactory), static meshes from ASE (StaticMeshFactory) and from OBJ (converted to ASE first).
    FBX fails through this path (Blender FBX 7.4). Animations (PSA) have no factory: use anim_set_from_psa.
    options set factory properties on the same line, e.g. textures: CompressionSettings=TC_Normalmap,
    LODGroup=TEXTUREGROUP_WorldNormalMap, CompressionNoAlpha=True, DeferCompression=True, SRGB=False.

    Args:
      file: source file.
      package: target package name (created in memory if not loaded).
      name: asset name (default: file name).
      group: optional group inside the package (e.g. Textures, Meshes).
      factory: factory class to force (default by extension; see asset_factories).
      options: factory property overrides as Name: Value.
      if_exists: when the object already exists in the editor: fail, replace (new settings), or
        replace_keep_settings (the editor's "Keep": new data, old texture settings).
      allow_existing_package: allow a package name that exists on disk (only if it is fully loaded in the editor).
      wait_seconds: longest wait for the import.
    """
    if not os.path.exists(file): raise ToolError('No such file: %s' % file)
    _check_package_name(package, allow_existing_package)
    src = os.path.abspath(file); ext = os.path.splitext(src)[1].lower(); notes = []
    if ext == '.obj' and not factory:
        ase = env.work('convert', os.path.splitext(os.path.basename(src))[0] + '.ase')
        nv, nf, mats = convert.obj_to_ase(src, ase); src = ase; ext = '.ase'
        notes.append('converted OBJ to ASE: %d vertices, %d triangles, material slots %s' % (nv, nf, mats))
    fac = factory or FACTORY_BY_EXT.get(ext)
    if not fac: raise ToolError('No factory known for %s; pass factory= (see asset_factories)' % ext)
    nm = name or os.path.splitext(os.path.basename(file))[0]
    cmd = 'NEW %s PACKAGE=%s%s NAME=%s FILE="%s"' % (fac, package, (' GROUP=%s' % group) if group else '', nm, src)
    for k, v in (options or {}).items(): cmd += ' %s=%s' % (k, v)
    full = '%s.%s%s' % (package, group + '.' if group else '', nm)
    if any(o['object'].lower() == full.lower() for o in object_list(package)['objects']):
        if if_exists == 'fail':
            raise ToolError('%s already exists in the editor; pass if_exists="replace" or "replace_keep_settings".' % full)
    # Re-importing over an object opens "Overwrite existing file? ... Replace | Replace All | Keep | Keep All | Cancel"
    answers = [('Overwrite existing', 'Keep' if if_exists == 'replace_keep_settings' else 'Replace')]
    r = ed.run_commands([cmd], wait_seconds=wait_seconds, settle=2, answers=answers)[0]
    lines = r.get('lines', [])
    failed = any(re.search(r'Failed factoring|Unrecognized or missing factor', l) for l in lines)
    if not failed:
        _session_packages.add(package.lower())
        chk = ed.run_commands(['OBJ LIST PACKAGE=%s' % package], wait_seconds=10)[0].get('lines', [])
        failed = not any(full.lower() in l.lower() for l in chk)
        if failed: notes.append('the object is not in OBJ LIST after the import')
    return {'imported': not failed, 'object': full, 'factory': fac, 'command': cmd, 'notes': notes,
            'log': [l for l in lines if 'FLUSHLOG' not in l][-40:], 'dialogs': r.get('dialogs', []),
            'verified_format': VERIFIED.get(os.path.splitext(file)[1].lower(), 'not tested here')}


@tool()
def asset_create(factory: str, package: str, name: str, group: str = '', options: Dict[str, str] = None,
                 allow_existing_package: bool = False) -> dict:
    """Creates a new empty asset with a *FactoryNew factory (NEW <Factory> PACKAGE= GROUP= NAME=). Verified:
    MaterialInstanceConstantFactoryNew, AnimSetFactoryNew, PhysicalMaterialFactoryNew. Others listed by
    asset_factories: MaterialFactoryNew, SoundCueFactoryNew, ParticleSystemFactoryNew, AnimTreeFactoryNew,
    PostProcessFactoryNew, TextureCubeFactoryNew, TerrainLayerSetupFactoryNew, TerrainMaterialFactoryNew,
    LensFlareFactoryNew, DecalMaterialFactoryNew, AkEventFactoryNew, ... Their properties are edited in the editor's
    own windows (SET is not allowed in the editor).

    Args:
      factory: factory class name.
      package: package name.
      name: asset name.
      group: optional group.
      options: factory property overrides.
      allow_existing_package: see asset_import.
    """
    _check_package_name(package, allow_existing_package)
    cmd = 'NEW %s PACKAGE=%s%s NAME=%s' % (factory, package, (' GROUP=%s' % group) if group else '', name)
    for k, v in (options or {}).items(): cmd += ' %s=%s' % (k, v)
    r = ed.run_commands([cmd], wait_seconds=30, settle=1.5)[0]
    lines = r.get('lines', [])
    ok = any('FactoryCreateNew' in l for l in lines) and not any('Failed factoring' in l or 'Unrecognized' in l for l in lines)
    if ok: _session_packages.add(package.lower())
    return {'created': ok, 'object': '%s.%s%s' % (package, group + '.' if group else '', name), 'command': cmd,
            'log': [l for l in lines if 'FLUSHLOG' not in l][-20:]}


@tool()
def package_save(package: str, file: str = '', overwrite: bool = False) -> dict:
    """Saves a package held in the editor (OBJ SAVEPACKAGE). Default file:
    Documents\\My Games\\Rising Storm 2\\ROGame\\Unpublished\\CookedPC\\Packages\\<package>\\<package>.upk, where
    -useunpublished compiles and cooks find it. Refuses to replace an existing file unless overwrite is true, and
    refuses a package this session did not create unless overwrite is true (it may be only partly loaded).

    Args:
      package: package name.
      file: target file (.upk).
      overwrite: allow replacing an existing file.
    """
    file = os.path.abspath(file or env.user('Unpublished', 'CookedPC', 'Packages', package, package + '.upk'))
    if os.path.exists(file) and not overwrite:
        raise ToolError('%s exists; pass overwrite=true to replace it.' % file)
    if package.lower() not in _session_packages and not overwrite:
        raise ToolError('%s was not created in this session; saving a partly loaded package loses its other objects. '
                        'Pass overwrite=true only if it is fully loaded in the editor.' % package)
    os.makedirs(os.path.dirname(file), exist_ok=True)
    before = os.path.getmtime(file) if os.path.exists(file) else 0
    # The save pumps window messages while it serializes; something delivered then can make the engine abort with
    # "Illegal call to StaticFindObject() while serializing object data" (seen here). So: start from an idle editor,
    # post the command, and during the save only watch the file and the log, sending the editor nothing.
    from .. import win32
    p = ed.guard('package save')
    idle = ed.wait_idle(60, 3)
    if ed.modal_open(p): raise ToolError('A modal dialog is open: %s' % ed.open_dialogs(p))
    cur = proc.LogCursor(ed.log_path())
    ed._state['busy'] = True                     # the hider in this process sends nothing meanwhile
    try:
        ed._send_line(ed.command_box(p), 'OBJ SAVEPACKAGE PACKAGE=%s FILE="%s"' % (package, file))
        t0 = time.time(); lines = []; moved = None; last_line = None
        while time.time() - t0 < 300:
            time.sleep(0.5)
            if not win32.pid_alive(p): break
            new = cur.read(); lines += new
            if any('Critical' in l for l in lines): break
            if moved is None and any('Moving' in l and os.path.basename(file).lower() in l.lower() for l in lines):
                moved = time.time()
            # After the file is moved into place the command is still running: the editor collects garbage, and a
            # message delivered then aborts it ("Illegal call to StaticFindObject() while ... garbage collecting",
            # seen with a 124 MB map loaded). Wait at least 3 s, then for 2 s of log silence, sending nothing.
            if moved:
                if new: last_line = time.time()
                elif time.time() - moved >= 3 and time.time() - (last_line or moved) >= 2: break
        time.sleep(0.5); lines += cur.read()
    finally:
        ed._state['busy'] = False
    ok = os.path.exists(file) and os.path.getmtime(file) > before
    if ok: _index['built'] = 0
    res = {'saved': ok, 'file': file, 'bytes': os.path.getsize(file) if ok else 0,
           'idle_before_save': idle.get('idle'), 'log': [l for l in lines if 'FLUSHLOG' not in l][-20:]}
    if not win32.pid_alive(p): res['editor_exited'] = True
    return res


@tool(read_only=True)
def object_list(package: str = '', class_name: str = '', limit: int = 300) -> dict:
    """Objects loaded in the editor (OBJ LIST), filtered by package and/or class.

    Args:
      package: package name (OBJ LIST PACKAGE=).
      class_name: class (OBJ LIST CLASS=), e.g. StaticMesh, Texture2D, Class, Factory.
      limit: most lines to return.
    """
    cmd = 'OBJ LIST' + (' CLASS=%s' % class_name if class_name else '') + (' PACKAGE=%s' % package if package else '')
    lines = ed.run_commands([cmd], wait_seconds=30, settle=2)[0].get('lines', [])
    objs = []
    for l in lines:
        m = re.match(r'^\[[\d.]+\] Log:\s+(\S+)\s+(\S+\.\S+)\s+\d+\s+\d+', l)
        if m: objs.append({'class': m.group(1), 'object': m.group(2)})
    tot = next((l.split('Log:')[-1].strip() for l in lines if 'Objects (' in l), '')
    return {'command': cmd, 'objects': objs[:limit], 'total': tot, 'truncated': len(objs) > limit}


@tool(read_only=True)
def object_dump(object_path: str) -> dict:
    """Property values of a loaded object (OBJ DUMP <Package.Group.Name>), e.g. a texture's CompressionSettings.

    Args:
      object_path: full object path.
    """
    lines = ed.run_commands(['OBJ DUMP %s' % object_path], wait_seconds=20, settle=1.5)[0].get('lines', [])
    props = {}
    for l in lines:
        m = re.match(r'^\[[\d.]+\] Log:\s{2,}(\w+(?:\[\d+\])?)=(.*)$', l)
        if m: props[m.group(1)] = m.group(2)
    return {'object': object_path, 'properties': props, 'found': bool(props) or any('Property dump' in l for l in lines)}


@tool()
def object_export(object_path: str, file: str, type: str = '') -> dict:
    """Exports a loaded object with the editor's exporters (OBJ EXPORT): textures to .tga/.bmp/.pcx, static meshes to
    .obj, sounds to .wav, others to .t3d. Stock cooked content is better exported with umodel_export.

    Args:
      object_path: Package.Group.Name of a loaded object.
      file: output file; the extension picks the exporter.
      type: class (default guessed from OBJ LIST).
    """
    parts = object_path.split('.')
    pkg, nm = parts[0], parts[-1]
    if not type:
        hit = [o for o in object_list(pkg)['objects'] if o['object'].lower() == object_path.lower()]
        if not hit: raise ToolError('%s is not loaded' % object_path)
        type = hit[0]['class']
    file = os.path.abspath(file); os.makedirs(os.path.dirname(file), exist_ok=True)
    cmd = 'OBJ EXPORT TYPE=%s PACKAGE=%s NAME=%s FILE="%s"' % (type, pkg, nm, file)
    r = ed.run_commands([cmd], wait_seconds=60, settle=1.5)[0]
    return {'file': file, 'exists': os.path.exists(file), 'bytes': os.path.getsize(file) if os.path.exists(file) else 0,
            'command': cmd, 'log': r.get('lines', [])[-10:]}


@tool(read_only=True)
def asset_factories() -> dict:
    """Import/create factories and exporters loaded in the running editor (OBJ LIST CLASS=Class, filtered), with the
    file extensions this server maps to them and which were verified on this SDK."""
    lines = ed.run_commands(['OBJ LIST CLASS=Class'], wait_seconds=30, settle=2.5)[0].get('lines', [])
    names = sorted({m.group(1) for l in lines for m in [re.search(r'Log:\s+Class\s+(\S+)', l)] if m})
    fac = [n for n in names if re.search(r'\.\w*Factory\w*$', n) and 'ActorFactory' not in n and 'VehicleFactory' not in n
           and 'PickupFactory' not in n and not re.search(r'Seq(Act|Event)_', n)]
    exp = [n for n in names if re.search(r'Exporter', n)]
    return {'factories': fac, 'exporters': exp, 'extension_map': FACTORY_BY_EXT, 'verified': VERIFIED,
            'notes': ['NEW takes the factory class as a bare word: NEW TextureFactory PACKAGE=P NAME=N FILE=F',
                      'OBJ IMPORT is accepted but does nothing in this build', 'OBJ LOAD does not load packages']}


# ---------------------------------------------------------------- offline packages
@tool(read_only=True)
def package_find(pattern: str, refresh: bool = False, limit: int = 100) -> list:
    """Finds package files (.upk .u .roe) by name across the game's BrewedPC/Content, your Unpublished and Published
    folders and the workshop cache.

    Args:
      pattern: name or regex (case-insensitive).
      refresh: rebuild the file index.
      limit: most results.
    """
    rx = re.compile(pattern, re.I); out = []
    for k, paths in sorted(_pkg_index(refresh).items()):
        if rx.search(k):
            out += [{'name': os.path.splitext(os.path.basename(p))[0], 'path': p, 'bytes': os.path.getsize(p)} for p in paths]
        if len(out) >= limit: break
    return out[:limit]


@tool(read_only=True)
def package_info(package: str, filter: str = '', limit: int = 400) -> dict:
    """Reads a package file directly (no editor): version, flags, imports and exports with classes and sizes.
    Works for editor-saved and uncompressed cooked packages; compressed ones need umodel_list or the PkgInfo
    commandlet.

    Args:
      package: file path or package name.
      filter: regex on export class or name.
      limit: most exports listed.
    """
    path = _resolve_pkg(package)
    try:
        p = upk.Package.load(path, lazy=True)
    except AssertionError as e:
        raise ToolError('%s: %s (use umodel_list or commandlet_run PkgInfo)' % (path, e))
    rx = re.compile(filter, re.I) if filter else None
    ex = []
    for i, e in enumerate(p.exports):
        c = p.class_of(e); full = p.obj_name(i + 1)
        if rx and not (rx.search(c) or rx.search(full)): continue
        ex.append({'index': i + 1, 'class': c, 'object': full, 'size': e.size})
    classes = {}
    for e in p.exports: classes[p.class_of(e)] = classes.get(p.class_of(e), 0) + 1
    return {'file': path, 'version': '%d/%d' % (p.ver, p.lic), 'engine': p.engine_ver, 'cooker': p.cooker_ver,
            'flags': '%08X' % p.flags, 'names': len(p.names), 'imports': len(p.imports), 'exports': len(p.exports),
            'export_classes': dict(sorted(classes.items(), key=lambda x: -x[1])),
            'imported_packages': sorted({p.obj_name(-i - 1).split('.')[0] for i in range(len(p.imports))}),
            'export_list': ex[:limit], 'truncated': len(ex) > limit}


@tool(read_only=True)
def package_object(package: str, export: str) -> dict:
    """Decodes one export's saved properties from a package file (no editor): tagged properties with nested structs
    and arrays where they parse, plus where native data starts.

    Args:
      package: file path or package name.
      export: export name or index (from package_info).
    """
    path = _resolve_pkg(package)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        try: upk.show(path, export)
        except KeyError: raise ToolError('No export %r in %s' % (export, path))
    return {'file': path, 'text': buf.getvalue()}


def _umodel():
    u = env.cfg()['umodel']
    if not u or not os.path.exists(u): raise ToolError('umodel not configured: set "umodel" in rs2mcp.config.json')
    return u


@tool(read_only=True)
def umodel_list(package: str) -> dict:
    """Lists a package's objects with umodel (works on cooked and compressed packages).

    Args:
      package: file path or package name.
    """
    path = _resolve_pkg(package)
    r = subprocess.run([_umodel(), '-game=ue3', '-path=' + env.game('ROGame', 'BrewedPC'), '-list', path],
                       capture_output=True, text=True, timeout=300, creationflags=0x08000000)
    objs = []
    for l in r.stdout.splitlines():
        m = re.match(r'^\s*\d+\s+[0-9A-F]+\s+[0-9A-F]+\s+(\S+)\s+(.+)$', l)
        if m: objs.append({'class': m.group(1), 'name': m.group(2).strip()})
    return {'file': path, 'count': len(objs), 'objects': objs, 'stderr': r.stderr[-1000:]}


@tool()
def umodel_export(package: str, out_dir: str = '', objects: List[str] = None, class_name: str = '',
                  mesh_format: Literal['psk', 'gltf', 'md5'] = 'psk', texture_format: Literal['tga', 'png', 'dds'] = 'tga',
                  sounds: bool = False, lods: bool = False, uncook: bool = False, groups: bool = False,
                  skip_skeletal_meshes: bool = False, skip_animations: bool = False, skip_textures: bool = False,
                  skip_static_meshes: bool = False, extra_args: List[str] = None) -> dict:
    """Exports content from any package (stock cooked ones included) with umodel: skeletal meshes (.psk/.gltf/.md5),
    static meshes (.pskx/.gltf), animations (AnimSet -> .psa), textures (.tga/.png/.dds), materials (.mat and
    .props.txt), sounds (.wav/.ogg with sounds=true). Exported .psk/.psa reimport with asset_import / anim_set_from_psa.

    Args:
      package: file path or package name.
      out_dir: output folder (default work/export/<package>).
      objects: only these object names (default the whole package).
      class_name: with one object name, its class to disambiguate.
      mesh_format: psk, gltf or md5.
      texture_format: tga, png or dds.
      sounds: also export sounds.
      lods: export all mesh LODs.
      uncook: use original package names for folders.
      groups: use group names for folders.
      skip_skeletal_meshes: umodel -nomesh (do not load skeletal meshes).
      skip_animations: umodel -noanim.
      skip_textures: umodel -notex (also skips materials).
      skip_static_meshes: umodel -nostat.
      extra_args: more umodel switches, e.g. ["-nolightmap"].
    """
    path = _resolve_pkg(package)
    out = os.path.abspath(out_dir or env.work('export', os.path.splitext(os.path.basename(path))[0]))
    os.makedirs(out, exist_ok=True)
    args = [_umodel(), '-game=ue3', '-path=' + env.game('ROGame', 'BrewedPC'), '-export', '-out=' + out]
    if mesh_format != 'psk': args.append('-' + mesh_format)
    if texture_format != 'tga': args.append('-' + texture_format)
    for flag, on in (('-sounds', sounds), ('-lods', lods), ('-uncook', uncook), ('-groups', groups),
                     ('-nomesh', skip_skeletal_meshes), ('-noanim', skip_animations), ('-notex', skip_textures),
                     ('-nostat', skip_static_meshes)):
        if on: args.append(flag)
    args += list(extra_args or [])
    results = []
    targets = objects or [None]
    for o in targets:
        a = args + [path] + ([o] if o else []) + ([class_name] if o and class_name else [])
        r = subprocess.run(a, capture_output=True, text=True, timeout=1800, creationflags=0x08000000)
        results.append({'object': o or '(all)', 'exit_code': r.returncode, 'command': ' '.join(a[1:]),
                        'tail': r.stdout.splitlines()[-8:] + r.stderr.splitlines()[-4:]})
    files = []
    for dp, _, fs in os.walk(out):
        for f in fs: files.append(os.path.relpath(os.path.join(dp, f), out))
    return {'out_dir': out, 'files': sorted(files)[:500], 'file_count': len(files), 'runs': results}


@tool(read_only=True)
def mesh_file_info(path: str) -> dict:
    """Reads a .psk/.pskx (mesh) or .psa (animation) file: bones, materials, counts and bounds, or the sequences
    with frame counts and rates.

    Args:
      path: file path.
    """
    if path.lower().endswith('.psa'):
        bones, seqs = animset.read_psa(path)
        return {'file': path, 'bones': bones, 'sequences': [{'name': n, 'frames': s['frames'], 'rate': s['rate'],
                'length_seconds': round((s['track_time'] or s['frames']) / s['rate'], 3) if s['rate'] else None} for n, s in seqs.items()]}
    m = pskmod.Psk(path)
    pts = m.points
    lo = [min(p[i] for p in pts) for i in range(3)] if pts else None
    hi = [max(p[i] for p in pts) for i in range(3)] if pts else None
    return {'file': path, 'points': len(pts), 'wedges': len(m.wedges), 'faces': len(m.faces), 'materials': m.materials,
            'bones': [{'name': b['name'], 'parent': b['parent'], 'pos': b['pos']} if isinstance(b, dict) else str(b) for b in m.bones],
            'weights': len(m.weights), 'bounds_min': lo, 'bounds_max': hi}


@tool()
def anim_set_from_psa(psa: str, set_name: str, out_package: str = '', group: str = 'Anim', sequences: List[str] = None,
                      preview_mesh: str = '', overwrite: bool = False) -> dict:
    """Builds a content package holding an AnimSet from a .psa (Blender PSK/PSA add-on or umodel export), written
    directly as a package file: the editor has no command for PSA import (only its AnimSet window). Keys are stored
    as the cooker leaves them (float translations, Float96NoW rotations, constant key spacing); bone names must
    match the skeletal mesh's. Reference it from script as AnimSet'<Package>.<Group>.<SetName>'.

    Args:
      psa: source .psa file.
      set_name: AnimSet name.
      out_package: output .upk (default Unpublished\\CookedPC\\Packages\\<set_name>Pkg\\<set_name>Pkg.upk).
      group: group inside the package.
      sequences: only these sequences (default all).
      preview_mesh: optional PreviewSkelMeshName.
      overwrite: allow replacing an existing file.
    """
    out = os.path.abspath(out_package or env.user('Unpublished', 'CookedPC', 'Packages', set_name + 'Pkg', set_name + 'Pkg.upk'))
    if os.path.exists(out) and not overwrite: raise ToolError('%s exists; pass overwrite=true' % out)
    name = os.path.splitext(os.path.basename(out))[0]
    others = [p for p in existing_package_files(name) if os.path.normcase(p) != os.path.normcase(out)]
    if others: raise ToolError('Another package named %s exists (%s); pick another file name.' % (name, others[0]))
    r = animset.psa_to_package(psa, out, set_name, group, sequences, preview_mesh or None)
    _index['built'] = 0
    r['check'] = 'umodel_list or package_info on the file confirms it loads; play-test in game to see the motion.'
    return r


@tool()
def obj_to_ase(obj: str, ase: str = '') -> dict:
    """Converts a Wavefront OBJ to ASE, the static mesh format the editor's StaticMeshFactory imports (asset_import
    does this by itself for .obj files).

    Args:
      obj: input .obj.
      ase: output .ase (default next to the input).
    """
    ase = ase or os.path.splitext(obj)[0] + '.ase'
    v, f, m = convert.obj_to_ase(obj, ase)
    return {'ase': ase, 'vertices': v, 'triangles': f, 'materials': m}
