"""SDK frontend profiles (Binaries\\SDKFrontend.Profiles, UTF-16 XML) and Steam Workshop staging and upload."""
import os, re, shutil, subprocess, time
import xml.etree.ElementTree as ET
from typing import Dict, List, Literal
from ..protocol import tool, ToolError
from .. import env

SIMPLE = {'title': 'mWorkshop_Title', 'description': 'mWorkshop_Description', 'image_path': 'mWorkshop_ImagePath',
          'package_guid': 'mSDK_PackageGuid', 'mod_name': 'mCooking_ModName', 'additional_options': 'mCooking_AdditionalOptions',
          'fast_cook': 'mCooking_UseFastCook', 'launch_default_map': 'mLaunchDefaultMap'}
LISTS = {'maps': ('mCooking_MapsToCook', 'UnrealMap'), 'scripts': ('mCooking_ScriptsToCook', 'UnrealScriptPackage'),
         'inis': ('mCooking_InisToCook', 'UnrealIniPackage'), 'ints': ('mCooking_IntsToCook', 'UnrealIntPackage')}


def _pdir(): return env.game('Binaries', 'SDKFrontend.Profiles')


def _ppath(name):
    p = os.path.join(_pdir(), name if name.lower().endswith('.xml') else name + '.xml')
    return p


def _read(path):
    raw = open(path, 'rb').read()
    return raw.decode('utf-16') if raw[:2] in (b'\xff\xfe', b'\xfe\xff') else raw.decode('utf-8')


def _write(path, text):
    open(path, 'wb').write(text.encode('utf-16'))   # BOM + UTF-16 LE, like the frontend writes


def _esc(s): return s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def _parse(text):
    root = ET.fromstring(text.encode('utf-16'))
    d = {}
    for k, tag in SIMPLE.items():
        e = root.find(tag); d[k] = (e.text or '') if e is not None else None
    for k, (tag, item) in LISTS.items():
        e = root.find(tag); d[k] = [x.findtext('Name') for x in e.findall(item)] if e is not None else []
    e = root.find('mSteamTags'); d['steam_tags'] = [x.text for x in e] if e is not None else []
    xsi = '{http://www.w3.org/2001/XMLSchema-instance}type'
    d['pipeline'] = [{'step': s.get(xsi), 'skip': s.findtext('ShouldSkipThisStep') == 'true'}
                     for s in root.findall('./mPipeline/Steps/Step')]
    langs = root.findall('./mCooking_LanguagesToCookAndSync/Content/LangOption')
    d['languages'] = [l.findtext('Name') for l in langs if l.findtext('IsEnabled') == 'true']
    return d


@tool(read_only=True)
def frontend_profiles() -> dict:
    """SDK frontend (SDKFrontend.exe) profiles: each is a cook/publish recipe (pipeline steps Make Script, Cook,
    Workshop Upload; maps, script packages, inis and .int files to cook; Workshop title, description, image, tags and
    the linked item's package GUID)."""
    d = _pdir()
    names = sorted(os.path.splitext(f)[0] for f in os.listdir(d) if f.lower().endswith('.xml')) if os.path.isdir(d) else []
    last = ''
    s = env.game('Binaries', 'SDKFrontend.Settings.xml')
    if os.path.exists(s):
        m = re.search(r'<LastActiveProfile>(.*?)</LastActiveProfile>', _read(s)); last = m.group(1) if m else ''
    out = []
    for n in names:
        try:
            p = _parse(_read(_ppath(n)))
            out.append({'name': n, 'title': p['title'], 'scripts': p['scripts'], 'maps': p['maps'],
                        'linked_to_item': bool(p['package_guid'])})
        except Exception as e:
            out.append({'name': n, 'error': str(e)})
    return {'dir': d, 'last_active': last, 'profiles': out,
            'note': 'An empty package GUID means a Workshop upload from that profile creates a NEW item.'}


@tool(read_only=True)
def frontend_profile(name: str) -> dict:
    """One SDK frontend profile, decoded.

    Args:
      name: profile name (file name without .xml).
    """
    p = _ppath(name)
    if not os.path.exists(p): raise ToolError('No profile %s' % p)
    return {'file': p, **_parse(_read(p))}


@tool(destructive=True)
def frontend_profile_set(name: str, title: str = None, description: str = None, image_path: str = None,
                         package_guid: str = None, mod_name: str = None, additional_options: str = None,
                         fast_cook: bool = None, maps: List[str] = None, scripts: List[str] = None, inis: List[str] = None,
                         ints: List[str] = None, skip_steps: Dict[str, bool] = None, create_from: str = '') -> dict:
    """Creates or edits an SDK frontend profile (written as UTF-16 like the frontend; backup kept). Only the given
    fields change. Close the frontend first or it may overwrite the file. Uploading from a profile with an empty
    package_guid creates a new Workshop item.

    Args:
      name: profile name.
      title: Workshop title.
      description: Workshop description.
      image_path: preview image path.
      package_guid: GUID of the linked Workshop item.
      mod_name: cooking mod name.
      additional_options: extra cook options.
      fast_cook: use fast cook.
      maps: maps to cook (file names, e.g. VNTE-MyMap.roe).
      scripts: script packages to cook.
      inis: ini files to cook (e.g. ROMutExtras.ini).
      ints: localization files (e.g. MutExtras.int).
      skip_steps: {step type: skip}, step types MakeScript, Cook, WorkshopUpload.
      create_from: when the profile does not exist, copy this profile (default "Default Profile").
    """
    p = _ppath(name)
    if not os.path.exists(p):
        src = _ppath(create_from or 'Default Profile')
        if not os.path.exists(src): raise ToolError('No template profile %s' % src)
        _write(p, _read(src)); created = True
    else:
        created = False
        shutil.copy2(p, p + '.rs2mcp-%s.bak' % time.strftime('%Y%m%d-%H%M%S'))
    t = _read(p)
    vals = {'title': title, 'description': description, 'image_path': image_path, 'package_guid': package_guid,
            'mod_name': mod_name, 'additional_options': additional_options,
            'fast_cook': None if fast_cook is None else ('true' if fast_cook else 'false')}
    for k, v in vals.items():
        if v is None: continue
        tag = SIMPLE[k]
        new = '<%s>%s</%s>' % (tag, _esc(v), tag) if v != '' else '<%s />' % tag
        t, n = re.subn(r'<%s\s*/>|<%s>.*?</%s>' % (tag, tag, tag), new, t, count=1, flags=re.S)
        if not n: t = t.replace('</ProfileData>', '  %s\r\n</ProfileData>' % new)
    for k, lst in (('maps', maps), ('scripts', scripts), ('inis', inis), ('ints', ints)):
        if lst is None: continue
        tag, item = LISTS[k]
        if lst:
            body = ''.join('\r\n    <%s>\r\n      <Name>%s</Name>\r\n    </%s>' % (item, _esc(x), item) for x in lst)
            new = '<%s>%s\r\n  </%s>' % (tag, body, tag)
        else:
            new = '<%s />' % tag
        t, n = re.subn(r'<%s\s*/>|<%s>.*?</%s>' % (tag, tag, tag), new, t, count=1, flags=re.S)
        if not n: t = t.replace('</ProfileData>', '  %s\r\n</ProfileData>' % new)
    for step, skip in (skip_steps or {}).items():
        t, n = re.subn(r'(<Step d4p1:type="%s"[^>]*>\s*<ShouldSkipThisStep>)(true|false)' % re.escape(step),
                       r'\g<1>' + ('true' if skip else 'false'), t)
        if not n: raise ToolError('No pipeline step %s in the profile' % step)
    ET.fromstring(t.encode('utf-16'))   # still well-formed
    _write(p, t)
    return {'file': p, 'created': created, **_parse(t)}


# ---------------------------------------------------------------- workshop
def _vdf_escape(s): return s.replace('\\', '\\\\').replace('"', '\\"')


@tool()
def workshop_item_file(path: str, title: str = None, description: str = None, published_file_id: str = None,
                       content_folder: str = None, preview_file: str = None, visibility: int = None,
                       change_note: str = None) -> dict:
    """Writes or updates a steamcmd workshop_build_item file (VDF) for Rising Storm 2 (appid 418460).
    published_file_id 0 means a NEW item; visibility 0 public, 1 friends, 2 private, 3 unlisted. Descriptions use
    Steam markup ([h1], [list], [*], [b]); avoid double quotes.

    Args:
      path: the .vdf/.txt file to write (existing fields kept unless given).
      title: item title.
      description: item description.
      published_file_id: existing item id, or 0 for a new item.
      content_folder: folder to upload (the staged item).
      preview_file: preview image.
      visibility: 0-3.
      change_note: change note for this upload.
    """
    cur = {'appid': '418460', 'publishedfileid': '0', 'visibility': '3', 'contentfolder': '', 'previewfile': '',
           'title': '', 'description': '', 'changenote': ''}
    if os.path.exists(path):
        for k, v in re.findall(r'"(\w+)"\s+"((?:[^"\\]|\\.)*)"', open(path, encoding='utf-8', errors='replace').read(), re.S):
            if k.lower() != 'workshopitem': cur[k.lower()] = v.replace('\\"', '"').replace('\\\\', '\\')
    for k, v in (('title', title), ('description', description), ('publishedfileid', published_file_id),
                 ('contentfolder', content_folder), ('previewfile', preview_file), ('changenote', change_note),
                 ('visibility', None if visibility is None else str(visibility))):
        if v is not None: cur[k] = v
    order = ['appid', 'publishedfileid', 'visibility', 'contentfolder', 'previewfile', 'title', 'description', 'changenote']
    text = '"workshopitem"\n{\n' + ''.join('\t"%s"\t\t"%s"\n' % (k, _vdf_escape(cur[k])) for k in order if k in cur and (cur[k] or k in ('changenote',))) + '}\n'
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    open(path, 'w', encoding='utf-8').write(text)
    return {'file': os.path.abspath(path), 'fields': cur, 'new_item': cur['publishedfileid'] in ('', '0')}


@tool()
def workshop_stage(item: str, cooked_files: List[str], top_files: List[str] = None, clean: bool = True) -> dict:
    """Assembles an item folder for upload: cooked packages into <staging>\\<item>\\CookedPC\\ (names are looked up in
    Published\\CookedPC, or give paths) and files like the mutator-list RO<Name>.ini and <Name>.int at the top (looked
    up in user Config and Localization\\INT, or paths). Staging root is workshop_staging in rs2mcp.config.json.

    Args:
      item: item folder name.
      cooked_files: cooked package files (e.g. MutExtras.u, MutExtrasContent.upk).
      top_files: files for the item's top folder.
      clean: empty the item folder first.
    """
    root = os.path.join(env.cfg()['workshop_staging'], item); cooked = os.path.join(root, 'CookedPC')
    if clean and os.path.isdir(root): shutil.rmtree(root)
    os.makedirs(cooked, exist_ok=True)
    pub = env.user('Published', 'CookedPC'); out = []; missing = []
    def find(name, dirs):
        if os.path.isabs(name) and os.path.exists(name): return name
        for d in dirs:
            for dp, _, fs in os.walk(d):
                for f in fs:
                    if f.lower() == os.path.basename(name).lower(): return os.path.join(dp, f)
        return None
    for f in cooked_files:
        src = find(f, [pub])
        if not src: missing.append(f); continue
        shutil.copy2(src, os.path.join(cooked, os.path.basename(src))); out.append({'from': src, 'to': 'CookedPC\\' + os.path.basename(src),
                                                                                   'cooked': time.strftime('%Y-%m-%d %H:%M', time.localtime(os.path.getmtime(src)))})
    for f in top_files or []:
        src = find(f, [env.user('Config'), env.user('Localization', 'INT'), env.game('ROGame', 'Localization', 'INT')])
        if not src: missing.append(f); continue
        shutil.copy2(src, os.path.join(root, os.path.basename(src))); out.append({'from': src, 'to': os.path.basename(src)})
    return {'folder': root, 'files': out, 'missing': missing}


@tool(destructive=True, open_world=True)
def workshop_upload(item_file: str, confirm: bool = False, timeout_seconds: int = 1800) -> dict:
    """Uploads a Workshop item with steamcmd (+login <steam_user> +workshop_build_item <file> +quit), using steamcmd's
    saved login (no password is ever passed). This publishes to Steam: only with the user's explicit go-ahead, and
    confirm must be true. An item file with publishedfileid 0 creates a new item. If steamcmd asks for a password or
    Steam Guard code, the saved login has expired and the user must run `steamcmd +login <user> +quit` once by hand.

    Args:
      item_file: workshop_build_item file (see workshop_item_file).
      confirm: must be true; set it only after the user approved this upload.
      timeout_seconds: stop after this long.
    """
    if not confirm: raise ToolError('Not uploaded: confirm=true is required, after the user approves this upload.')
    c = env.cfg()
    if not c['steamcmd'] or not os.path.exists(c['steamcmd']): raise ToolError('steamcmd not configured')
    if not c['steam_user']: raise ToolError('steam_user not configured in rs2mcp.config.json')
    item_file = os.path.abspath(item_file)
    p = subprocess.Popen([c['steamcmd'], '+login', c['steam_user'], '+workshop_build_item', item_file, '+quit'],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True,
                         encoding='utf-8', errors='replace', creationflags=0x08000000)
    lines = []; t0 = time.time(); reason = None
    for line in p.stdout:
        lines.append(line.rstrip())
        if re.search(r'password:|Steam Guard code|Two-factor code', line, re.I):
            reason = 'steamcmd asked for a password or Steam Guard code: the saved login expired. The user must run "%s +login %s +quit" once.' % (c['steamcmd'], c['steam_user'])
            p.kill(); break
        if time.time() - t0 > timeout_seconds: reason = 'timeout'; p.kill(); break
    p.wait(30)
    text = '\n'.join(lines)
    m = re.search(r'PublishFileID\s*(\d+)', text) or re.search(r'publishedfileid\D+(\d{6,})', text, re.I)
    ok = bool(re.search(r'Success\.|item updated|Successfully', text, re.I)) and not re.search(r'ERROR|FAILED', text) and not reason
    return {'uploaded': ok, 'exit_code': p.returncode, 'reason': reason, 'published_file_id': m.group(1) if m else None,
            'output_tail': lines[-40:]}
