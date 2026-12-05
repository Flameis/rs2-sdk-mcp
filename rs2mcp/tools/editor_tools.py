"""Tools for the running SDK editor."""
import ctypes, os, re, time
from typing import List, Literal
from ..protocol import tool, ToolError, Image
from .. import editor as ed, env, proc, win32, lock


@tool(read_only=True)
def editor_status() -> dict:
    """State of the SDK editor: running or not, pid, map in the title, open dialogs and top-level windows (Kismet,
    Matinee, Content Browser, result windows), whether it responds, and the log it writes."""
    ps = ed.editor_pids()
    if not ps: return {'running': False, 'commandlet_processes': [p for p, _ in win32.processes('VNEditor.exe')]}
    p = ed.pid(); m = ed.main_window(p)
    return {'running': True, 'pid': p, 'all_editor_pids': ps, 'title': win32.text(m), 'responding': win32.responding(m),
            'hidden': not win32.is_visible(m), 'hidden_mode': ed.hiding(p),
            'dialogs': ed.open_dialogs(p), 'modal_dialog_open': ed.modal_open(p),
            'windows': sorted({win32.text(h) for h in win32.top_windows(p) if win32.text(h)}),
            'hidden_windows': sorted({win32.text(h) for h in win32.top_windows(p, visible=False)
                                      if win32.text(h) and not win32.is_visible(h)})[:20],
            'log': ed.log_path(), 'lock': lock.status()}


@tool()
def editor_lock(action: Literal['status', 'release', 'take'] = 'status') -> dict:
    """The editor lease: one process at a time drives the SDK editor. Whoever starts or first drives it holds the
    lease; other processes' editor-driving tools refuse meanwhile (reading status, dialogs, windows, menus and logs
    is always allowed). It frees itself when the holder's process ends, the editor exits, or it is unused for
    editor_lease_minutes (config, default 15); editor_stop releases it. status: who holds it. release: give it up
    (this process's own lease, or a stale one). take: take it over from another live holder, which interrupts that
    session's work: only when the user says so.

    Args:
      action: status, release or take.
    """
    if action == 'release': return lock.release()
    if action == 'take': return lock.take()
    return lock.status()


@tool()
def editor_visibility(action: Literal['hide', 'show']) -> dict:
    """Hides the running editor's windows (it keeps working: commands, imports, saves, builds and Kismet paste all
    run hidden) or shows them again, e.g. to look at something or click by hand. While hidden, windows that commands
    open (Kismet, result windows) are hidden again; a modal dialog that needs an answer is never hidden.

    Args:
      action: hide or show.
    """
    p = ed.guard('visibility')
    if action == 'hide':
        ed.set_hidden(p, True); ed.start_hider()
        return {'hidden': ed.hide_windows(p)}
    ed.set_hidden(None, False)
    shown = []
    main = ed.main_window(p)
    for h in win32.top_windows(p, visible=False):
        t = win32.text(h)
        if t and not win32.is_visible(h) and (MAIN_OR_TOOL.search(t) or h == main):
            if h == main and ed._state.get('main_maximized'): win32.u32.ShowWindow(h, 3)   # SW_SHOWMAXIMIZED
            else: win32.show_noactivate(h)
            shown.append(t)
    return {'shown': shown}


MAIN_OR_TOOL = re.compile(r'Unreal Editor for Rising Storm 2|Content Browser|UnrealKismet|UnrealMatinee|Map Check|Lighting', re.I)


AUTOSAVE_KEYS = ('bAutoSaveEnable', 'bAutoSaveMaps', 'bAutoSaveContent')
AUTOSAVE_MENU = {6185: 'Autosave Maps', 6186: 'Autosave Content Packages'}


def autosave_off_ini():
    """Autosave starts a save and a garbage collection on a timer, at any moment; a command arriving during that
    aborts the editor. Keeps all three switches False in ROEditorUserSettings.ini (base default: on). Writes only
    what differs (config_set keeps a backup). Call while the editor is not running: it rewrites the file on exit."""
    from . import config_tools as cfgt
    path = env.user('Config', 'ROEditorUserSettings.ini')
    if not os.path.exists(path): return {'file': path, 'missing': True}
    changed = []
    for k in AUTOSAVE_KEYS:
        if [v.strip().lower() for v in cfgt.ini_values(path, 'UnrealEd.EditorUserSettings', k)] != ['false']:
            cfgt.config_set(path, 'UnrealEd.EditorUserSettings', k, 'False'); changed.append(k)
    return {'file': path, 'changed': changed}


def autosave_off_menu(p):
    """Unticks the live Autosave Maps / Autosave Content Packages menu items of a running editor."""
    m = ed.main_window(p); out = []
    if not m or ed.modal_open(p): return out
    for mid, label, enabled, checked in win32.menu_items(m):
        if mid in AUTOSAVE_MENU and checked:
            win32.post(m, win32.WM_COMMAND, mid, 0); out.append('unticked ' + AUTOSAVE_MENU[mid])
    return out


@tool()
def editor_start(map: str = '', hidden: bool = None, extra_args: str = '', timeout_seconds: int = 240) -> dict:
    """Starts the SDK editor (VNEditor.exe editor -useunpublished -nopause -forcelogflush) if it is not running and
    waits until it is ready. Whether its windows are hidden follows "editor_mode" in rs2mcp.config.json ("hidden",
    the default, or "visible"); `hidden` overrides it for this start. Hidden: windows are hidden as they appear and
    every editor tool works without anything on screen (editor_visibility shows it). Visible: the normal editor, for
    working in it by hand alongside. Closes the startup tip and answers a "Scripts are outdated" question with No.
    Started outside this server's process tree, so it stays open if the server stops. An editor that is already
    running is left as it is unless `hidden` is given. Autosave is always turned off (ini before the start, live menu
    after, also for an editor that was already running): a timed autosave saving and collecting garbage while a
    command arrives aborts the editor.

    Args:
      map: optional map file or name to open at start.
      hidden: true/false to override editor_mode for this start.
      extra_args: more command-line switches (e.g. -nosound).
      timeout_seconds: how long to wait for the editor to be ready.
    """
    p = ed.pid(required=False)
    if p:
        lock.claim(p, 'start')                     # refuses if another process drives this editor
        if hidden is not None:
            editor_visibility('hide' if hidden else 'show')
        return {'already_running': True, 'pid': p, 'hidden': not win32.is_visible(ed.main_window(p)),
                'autosave': autosave_off_menu(p) or 'off'}
    autosave = autosave_off_ini()
    if hidden is None: hidden = env.cfg()['editor_mode'] != 'visible'
    t0 = time.time()
    # -forcelogflush: the log is written line by line, so command output can be read without posting FLUSHLOG
    # (a posted FLUSHLOG that runs inside a save crashes the editor)
    args = 'editor %s -useunpublished -nopause -forcelogflush %s' % (('"%s"' % map) if map else '', extra_args)
    if lock.held_by_other(): lock.claim(None, 'start')     # raises with the owner's name
    p = proc.spawn_detached(env.EDITOR_EXE(), ' '.join(args.split()), env.bin64())
    lock.claim(p, 'start')
    ed._state.update(pid=p, log=None)
    ed.set_hidden(p, hidden)                       # hidden mode for this editor process only
    if hidden: ed.start_hider()
    log = ed.log_path()
    answered = []; settle = None
    while time.time() - t0 < timeout_seconds:
        time.sleep(0.5)
        log = ed.log_path()                        # Launch_2.log etc. when Launch.log is still locked
        if not win32.pid_alive(p): raise ToolError('The editor exited during start-up; see %s' % log)
        dl = win32.dialogs(p)
        for h in dl:
            d = win32.dialog_text(h)
            if 'Scripts are outdated' in d: win32.answer(h, 'No'); answered.append('Scripts are outdated: No')
            elif 'Startup Tip' in d: win32.post(h, win32.WM_CLOSE); answered.append('closed startup tip')
        if hidden:
            ed.hide_windows(p)                     # as they appear (a modal dialog is left alone)
        tops = [win32.text(h) for h in win32.top_windows(p, visible=False)]
        ready = ed.main_window(p) and ('Content Browser' in tops or (os.path.exists(log) and os.path.getmtime(log) >= t0
                                       and 'TIMER ALL OF INIT' in open(log, errors='replace').read()))
        if ready and not win32.dialogs(p):
            settle = settle or time.time()
            if time.time() - settle >= 8: break
        else:
            settle = None
    if hidden: ed.hide_windows(p)
    autosave['menu'] = autosave_off_menu(p) or 'off'
    visible_now = [win32.text(h) for h in win32.top_windows(p)]
    return {'pid': p, 'ready': bool(settle), 'hidden': hidden, 'visible_windows': visible_now, 'autosave': autosave,
            'seconds': round(time.time() - t0, 1), 'answered': sorted(set(answered)), 'log': ed.log_path()}


@tool(destructive=True)
def editor_stop(save_changes: bool = False, force_after_seconds: int = 60) -> dict:
    """Closes the SDK editor. Save prompts are declined unless save_changes is true: the "Save Packages" list
    (Save Selected / Don't Save / Cancel) gets "Don't Save" or "Save Selected", plain Yes/No questions get No or Yes.
    The process is killed if it is still running after force_after_seconds.

    Args:
      save_changes: save instead of discarding when asked.
      force_after_seconds: kill the process after this many seconds.
    """
    p = ed.pid(required=False)
    if not p: return {'running': False}
    lock.claim(p, 'stop')                          # refuses if another process drives this editor
    win32.post(ed.main_window(p), win32.WM_CLOSE)
    choices = ["Save Selected", "Yes", "Save", "OK"] if save_changes else ["Don't Save", "No"]
    t0 = time.time(); answered = []; done = {}
    while win32.pid_alive(p) and time.time() - t0 < force_after_seconds:
        time.sleep(1.0)
        for h in win32.dialogs(p):
            d = win32.dialog_text(h)
            if not re.search(r'save|Do you want', d, re.I): continue
            if done.get(h, 0) > time.time() - 5: continue          # clicked moments ago: give it time to close
            label = win32.click_first(h, choices)
            done[h] = time.time()
            entry = '%s -> %s' % (d.split(':')[0][:60], label or 'no matching button (%s)' % win32.button_labels(h))
            if entry not in answered: answered.append(entry)
    forced = False
    if win32.pid_alive(p): win32.kill(p); forced = True
    if ed._state.get('hidden_pid') == p: ed.set_hidden(None, False)   # the next editor starts by editor_mode again
    lock.release()
    return {'stopped': True, 'forced': forced, 'answered': answered, 'seconds': round(time.time() - t0, 1)}


@tool()
def editor_command(commands: List[str], wait_seconds: float = 30, until: str = '', settle_seconds: float = 1.5,
                   allow_with_dialog: bool = False) -> list:
    """Types commands into the editor's command box (bottom left of the main window) one by one and returns the log
    lines each produced, plus any dialog that opened. This reaches every editor and console command the editor
    accepts: MAP LOAD/IMPORT/IMPORTADD/CHECK/REBUILD, ACTOR ..., BRUSH ..., POLY ..., STATICMESH FROM SELECTION,
    OBJ LIST/DUMP/EXPORT/SAVEPACKAGE/RENAME, NEW <FactoryClass> ..., CAMERA ALIGN, BUGITGO, SHOW, VIEWMODE,
    DEFINEPATHS, BUILDCOVER, BUILDLIGHTING, STAT, EXEC <file>, and so on (see sdk_reference topics). Refuses to send
    while a modal dialog is open (the editor is waiting for someone) unless allow_with_dialog.

    Args:
      commands: one command per item, sent in order.
      wait_seconds: longest wait per command.
      until: optional regex; a command is done once a new log line matches it.
      settle_seconds: log quiet time after the command's echo that counts as done.
      allow_with_dialog: send even if a dialog is open.
    """
    return ed.run_commands(commands, wait_seconds, until, settle_seconds, allow_with_dialog)


@tool(read_only=True)
def editor_wait_idle(timeout_seconds: int = 600, log_quiet_seconds: int = 8) -> dict:
    """Waits until the editor is idle: no "Please Wait"/"Building" progress dialog, the main window responds and the
    log has been quiet for log_quiet_seconds. Use after long operations (imports, builds, saves).

    Args:
      timeout_seconds: give up after this long.
      log_quiet_seconds: required log silence.
    """
    return ed.wait_idle(timeout_seconds, log_quiet_seconds)


@tool(read_only=True)
def editor_dialogs() -> list:
    """Open dialog boxes of the editor (title and texts of their controls)."""
    return ed.open_dialogs(ed.pid())


@tool()
def editor_answer_dialog(match: str, button: str = 'OK') -> dict:
    """Answers an open editor dialog (or result window) whose title or text contains `match`, by clicking the button
    with that label (wx dialogs need the label; standard ids are the fallback). button 'Close' sends WM_CLOSE.

    Args:
      match: text contained in the dialog's title or controls.
      button: button label, e.g. OK, Cancel, Yes, No, Yes to All, Close.
    """
    p = ed.guard('answer dialog')
    for h in win32.dialogs(p) + win32.top_windows(p):
        if match.lower() in win32.dialog_text(h).lower() or match.lower() == win32.text(h).lower():
            win32.answer(h, button); time.sleep(0.6)
            return {'answered': win32.dialog_text(h)[:300], 'button': button}
    raise ToolError('No dialog matching %r. Open: %s' % (match, ed.open_dialogs(p)))


@tool(read_only=True)
def editor_windows(filter: str = '', include_children: bool = False) -> list:
    """Lists the editor's top-level windows (and optionally their child controls with class, id, rect and text):
    the raw view for finding something to drive.

    Args:
      filter: regex on the description.
      include_children: also list child controls.
    """
    p = ed.pid(); out = []
    rx = re.compile(filter, re.I) if filter else None
    for h in win32.top_windows(p):
        d = win32.describe(h)
        if include_children:
            d['children'] = [c for c in (win32.describe(x) for x in win32.children(h)) if not rx or rx.search(str(c))]
        if not rx or rx.search(str(d)) or d.get('children'): out.append(d)
    return out


@tool(read_only=True)
def editor_menu(window: str = 'Unreal Editor', filter: str = '') -> list:
    """Reads the native menu bar of an editor window live (default the main window; also 'UnrealKismet',
    'UnrealMatinee', ...) and returns each item's command id, path, enabled and checked state.

    Args:
      window: part of the window title.
      filter: regex on the item path.
    """
    p = ed.pid(); w = ed.find_top(p, window)
    if not w: raise ToolError('No editor window titled like %r' % window)
    rx = re.compile(filter, re.I) if filter else None
    return [{'id': i, 'item': t, 'enabled': e, 'checked': c} for i, t, e, c in win32.menu_items(w) if not rx or rx.search(t)]


@tool()
def editor_menu_invoke(item: str, window: str = 'Unreal Editor') -> dict:
    """Runs a menu command of an editor window by path ("Build > Lighting", "View > UnrealKismet") or command id.

    Args:
      item: menu path (case-insensitive, may be the tail of the path) or numeric id.
      window: part of the window title.
    """
    return ed.menu_invoke(item, window)


@tool()
def editor_load_map(path: str, answer_load_errors: bool = True, timeout_seconds: int = 600) -> dict:
    """Opens a map (MAP LOAD). Closes UnrealKismet first (loading with Kismet open crashes the editor), waits until
    idle and answers the "Load Errors" window with OK, returning its text.

    Args:
      path: .roe file path.
      answer_load_errors: click OK on a Load Errors window.
      timeout_seconds: how long to wait for the load.
    """
    if not os.path.exists(path): raise ToolError('No such file: %s' % path)
    p = ed.guard('load map'); k = ed.close_kismet(p)
    r = ed.run_commands(['MAP LOAD FILE="%s"' % path], wait_seconds=20)
    idle = ed.wait_idle(timeout_seconds)
    errors = []
    for h in win32.dialogs(p) + win32.top_windows(p):
        if 'Load Errors' in win32.dialog_text(h):
            errors.append(win32.dialog_text(h))
            if answer_load_errors: win32.answer(h, 'OK')
    return {'kismet_closed': k, 'log': r[0].get('lines', [])[-60:] if r else [], 'idle': idle, 'load_errors': errors,
            'title': win32.text(ed.main_window(p))}


@tool()
def editor_save_map(path: str = '', timeout_seconds: int = 300) -> dict:
    """Saves the current map. With a path, drives File > Save As (fills the file box, clicks Save, answers the
    overwrite question Yes); the map package takes the file's base name. Without a path, File > Save.

    Args:
      path: target .roe path for Save As; empty for a plain Save.
      timeout_seconds: how long to wait for the save.
    """
    p = ed.guard('save map'); m = ed.main_window(p)
    if not path:
        before = time.time(); ed.menu_invoke(6016); time.sleep(1)
        return {'saved_with': 'File > Save', 'idle': ed.wait_idle(timeout_seconds), 'dialogs': ed.open_dialogs(p)}
    path = os.path.abspath(path); os.makedirs(os.path.dirname(path), exist_ok=True)
    before = os.path.getmtime(path) if os.path.exists(path) else 0
    dlg = None
    win32.post(m, win32.WM_COMMAND, 6013, 0)
    t0 = time.time()
    while time.time() - t0 < 15 and not dlg:
        time.sleep(0.3)
        dlg = next((h for h in win32.dialogs(p) if win32.text(h) == 'Save As'), None)
    if not dlg: raise ToolError('Save As dialog did not open')
    edit = next((c for c in win32.children(dlg) if win32.cls(c) == 'Edit' and win32.u32.GetDlgCtrlID(c) == 1001), None)
    save = next((c for c in win32.children(dlg) if win32.cls(c) == 'Button' and win32.u32.GetDlgCtrlID(c) == 1), None)
    if not edit or not save: raise ToolError('Save As dialog controls not found')
    win32.set_text(edit, path); time.sleep(0.3); win32.post(save, win32.BM_CLICK)
    t0 = time.time(); notes = []
    while time.time() - t0 < timeout_seconds:
        time.sleep(0.7)
        for h in win32.dialogs(p):
            if win32.text(h) == 'Confirm Save As' or re.search(r'already exists|replace it', win32.dialog_text(h)):
                win32.click_button(h, 'Yes'); notes.append('overwrite: Yes')
        if not any(re.search(r'Save As|Please Wait|Saving|already exists', d) for d in ed.open_dialogs(p)): break
    # The "Saving map" progress window can close (or never be listed) before the file is complete: wait until the
    # file is newer than before and its size has held for 2 s (a 0-byte result once came 23 s before the save ended).
    last, steady_since = -1, None
    while time.time() - t0 < timeout_seconds:
        size = os.path.getsize(path) if os.path.exists(path) and os.path.getmtime(path) > before else -1
        if size > 0 and size == last:
            steady_since = steady_since or time.time()
            if time.time() - steady_since >= 2 and not any('Saving' in d for d in ed.open_dialogs(p)): break
        else:
            steady_since = None
        last = size; time.sleep(0.5)
    ok = os.path.exists(path) and os.path.getmtime(path) > before and os.path.getsize(path) > 0
    if not ok: notes.append('the file was not written within %d s' % timeout_seconds)
    return {'saved': ok, 'path': path, 'bytes': os.path.getsize(path) if ok else 0, 'notes': notes,
            'dialogs': ed.open_dialogs(p)}


@tool()
def editor_import_t3d(path: str, mode: Literal['add', 'new'] = 'add', timeout_seconds: int = 900) -> dict:
    """Imports a T3D map file: mode 'add' merges into the open map (MAP IMPORTADD), 'new' replaces it (MAP IMPORT).
    Refuses a T3D with a 'Begin MapPackage' block (importing one whose package is loaded kills the editor) and closes
    Kismet first. Waits until idle.

    Args:
      path: .t3d file.
      mode: add or new.
      timeout_seconds: how long to wait.
    """
    head = open(path, encoding='utf-8', errors='replace').read(200000)
    if re.search(r'Begin\s+MapPackage', head, re.I):
        raise ToolError('The T3D has a "Begin MapPackage" block; remove it first (importing it over a loaded package '
                        'crashes the editor).')
    p = ed.guard('import t3d'); ed.close_kismet(p)
    cmd = ('MAP IMPORTADD' if mode == 'add' else 'MAP IMPORT') + ' FILE="%s"' % os.path.abspath(path)
    r = ed.run_commands([cmd], wait_seconds=30)
    return {'command': cmd, 'log': r[0].get('lines', [])[-80:] if r else [], 'idle': ed.wait_idle(timeout_seconds)}


@tool()
def editor_export_t3d(path: str, what: Literal['world', 'level', 'selected'] = 'world') -> dict:
    """Exports the open map as text. 'world' = OBJ EXPORT TYPE=World (Begin Map format: actors, brushes, terrain);
    'level' = OBJ EXPORT TYPE=Level of PersistentLevel (object dump including Kismet sequences); 'selected' = the
    selected actors via File > Export > Selected Only is a dialog, so this uses EDIT COPY and writes the clipboard.

    Args:
      path: output .t3d path.
      what: world, level or selected.
    """
    path = os.path.abspath(path); os.makedirs(os.path.dirname(path), exist_ok=True)
    if what == 'selected':
        r = ed.run_commands(['EDIT COPY'], wait_seconds=10)
        import ctypes
        win32.u32.OpenClipboard(None)
        try:
            h = win32.u32.GetClipboardData(13); s = ctypes.wstring_at(win32.k32.GlobalLock(h)) if h else ''
            if h: win32.k32.GlobalUnlock(h)
        finally:
            win32.u32.CloseClipboard()
        open(path, 'w', encoding='utf-8').write(s)
        return {'path': path, 'chars': len(s)}
    cmd = ('OBJ EXPORT TYPE=World NAME=TheWorld FILE="%s"' if what == 'world'
           else 'OBJ EXPORT TYPE=Level NAME=PersistentLevel FILE="%s"') % path
    r = ed.run_commands([cmd], wait_seconds=120)
    return {'path': path, 'exists': os.path.exists(path), 'bytes': os.path.getsize(path) if os.path.exists(path) else 0,
            'log': r[0].get('lines', [])[-20:] if r else []}


BUILD_MENU = {'geometry': 6358, 'geometry_visible': 6359, 'lighting': 6360, 'paths': 6361, 'selected_paths': 6362,
              'destructibles': 6364, 'all': 6365}


LIGHT_BUSY = re.compile(r'Stop Build|Building Map|Please Wait|Lighting Build Options')
LIGHT_CLOSE = ('Lighting Results', 'Map Check')


def _close_windows(p, titles):
    n = 0
    for h in win32.top_windows(p, visible=False):
        if win32.text(h) in titles: win32.post(h, win32.WM_CLOSE); n += 1
    return n


def _dialog_controls(dlg):
    """Class and text of a dialog's controls, with the entries of each ComboBox (to see what a dialog offers)."""
    out = []
    for c in win32.children(dlg):
        k = win32.cls(c); item = {'class': k, 'id': win32.u32.GetDlgCtrlID(c), 'text': win32.text(c)[:60]}
        if k == 'ComboBox':
            n = win32.u32.SendMessageW(c, 0x0146, 0, 0)                     # CB_GETCOUNT
            entries = []
            for i in range(max(0, min(n or 0, 40))):
                ln = win32.u32.SendMessageW(c, 0x0149, i, 0)                # CB_GETLBTEXTLEN
                buf = ctypes.create_unicode_buffer(max(1, (ln or 0) + 1))
                win32.u32.SendMessageW(c, 0x0148, i, ctypes.cast(buf, ctypes.c_void_p).value)   # CB_GETLBTEXT
                entries.append(buf.value)
            item['entries'] = entries; item['selected'] = win32.u32.SendMessageW(c, 0x0147, 0, 0)  # CB_GETCURSEL
        if item['text'] or k in ('ComboBox', 'Button'): out.append(item)
    return out


def _set_combo(dlg, text):
    """Selects `text` in a ComboBox of the dialog (and notifies its parent as a user selection would)."""
    for c in win32.children(dlg):
        if win32.cls(c) != 'ComboBox': continue
        buf = ctypes.create_unicode_buffer(text)
        i = win32.u32.SendMessageW(c, 0x0158, 2 ** 64 - 1, ctypes.cast(buf, ctypes.c_void_p).value)   # CB_FINDSTRINGEXACT, all
        if i is not None and i >= 0:
            win32.u32.SendMessageW(c, 0x014E, i, 0)                                          # CB_SETCURSEL
            cid = win32.u32.GetDlgCtrlID(c)
            win32.u32.SendMessageW(win32.u32.GetParent(c) or dlg, 0x0111, (1 << 16) | (cid & 0xFFFF), c)   # CBN_SELCHANGE
            return True
    return False


def _build_lighting(j, p, timeout_minutes, quality):
    log = ed.log_path(); cur = proc.LogCursor(log); t0 = time.time()
    ed._state['busy'] = True                      # the hider sends the editor nothing during the build
    try:
        _close_windows(p, LIGHT_CLOSE + ('Lighting Build Info',)); time.sleep(1)
        if ed.modal_open(p): raise ToolError('A modal dialog is open: %s' % ed.open_dialogs(p))
        win32.post(ed.main_window(p), win32.WM_COMMAND, BUILD_MENU['lighting'], 0)
        dlg = None; t1 = time.time()
        while time.time() - t1 < 20 and not dlg:
            time.sleep(0.5)
            dlg = next((h for h in win32.top_windows(p, visible=False) if 'Lighting Build Options' in win32.text(h)), None)
        res = {'options_dialog': bool(dlg)}
        if dlg:
            res['options_controls'] = _dialog_controls(dlg)
            if quality: res['quality_set'] = _set_combo(dlg, quality)
            res['options_ok'] = bool(win32.click_first(dlg, ['OK']))
            j.note('Lighting Build Options: OK')
        time.sleep(20)
        quiet = 0; last_note = time.time(); seen = []
        while (time.time() - t0) / 60 < timeout_minutes:
            if not win32.pid_alive(p): res['editor_exited'] = True; break
            lock.claim(p, 'lighting build')            # keep the lease fresh during a long build
            # Visible windows only: the editor keeps a hidden "Building Map..." window even when idle. The hider is
            # paused during the build, so a window's own visible state is the editor's.
            busy = [win32.dialog_text(h)[:80] for h in win32.top_windows(p) if LIGHT_BUSY.search(win32.dialog_text(h))]
            lm = [x for x, _ in win32.processes('UnrealLightmass.exe')]
            seen += cur.read()
            finished = any(('Lightmass on' in l or 'Job is a success' in l or 'Illumination:' in l or 'Job failed' in l)
                           for l in seen)
            quiet = 0 if (busy or lm) else quiet + 1
            if quiet >= 3 or (finished and not busy and not lm and quiet >= 1): break
            # The editor crashed in wx list code after Lightmass succeeded while "Lighting Results"
            # had been open since the start; keep it and Map Check closed during the build
            _close_windows(p, LIGHT_CLOSE)
            if time.time() - last_note > 300:
                last_note = time.time(); j.note('%.0f min: lightmass %d, busy dialogs %s' % ((time.time() - t0) / 60, len(lm), busy[:2]))
            time.sleep(10)
        else:
            res['timeout'] = True
        lines = seen + cur.read()
        ql = [re.search(r'Quality level (\d+)', l) for l in lines if 'Writing scene settings' in l]
        res.update(minutes=round((time.time() - t0) / 60, 1), editor_exited=res.get('editor_exited', not win32.pid_alive(p)),
                   lightmass=[l.strip() for l in lines if 'Lightmass on' in l][-1:] or None,
                   job=[l.strip() for l in lines if 'Job is a success' in l or 'Job failed' in l][-1:] or None,
                   illumination=[l.strip() for l in lines if 'Illumination:' in l][-1:] or None,
                   quality_level=int(ql[-1].group(1)) if ql and ql[-1] else None,
                   critical=[l.strip() for l in lines if 'Critical error' in l or 'appError' in l][:3],
                   log_tail=[l for l in lines if re.search(r'Lightmass|Lighting|Swarm|Illumination', l)][-12:])
        ok = bool(res['lightmass'] or (res['job'] and 'success' in res['job'][0]) or res['illumination'])
        res['verdict'] = ('CRASH' if res['editor_exited'] or res['critical'] else
                          'FAILED' if res['job'] and 'failed' in res['job'][0].lower() else
                          'TIMEOUT' if res.get('timeout') else 'OK' if ok else 'NOT RUN (no Lightmass job in the log)')
        # "Lightmass on ... [n/m mappings]" is printed only for the first lighting build of an editor session
        return res
    finally:
        ed._state['busy'] = False
        if win32.pid_alive(p):
            time.sleep(1)
            _close_windows(p, LIGHT_CLOSE + ('Lighting Build Info',))   # result windows the build opened
            ed.rehide(p)


@tool()
def editor_build(what: Literal['geometry', 'geometry_visible', 'lighting', 'paths', 'selected_paths', 'destructibles',
                               'all', 'cover', 'navmesh'] = 'all', timeout_seconds: int = 3600, quality: str = '',
                 wait_seconds: float = 600) -> dict:
    """Builds the open map through the Build menu (ids read from the live menu) or, for cover and navmesh, the
    BUILDCOVER and GENERATENAVMESH commands; waits until idle and returns the result windows and log errors.
    Lighting (save the map first) runs as a background job: confirms "Lighting Build Options" (optionally picking
    `quality`), waits while UnrealLightmass runs or a build dialog is up (done after 3 quiet checks 10 s apart), keeps
    "Lighting Results" and "Map Check" closed meanwhile (one stayed open through a build and the editor crashed after
    Lightmass), and returns the "Lightmass on ... [n/m mappings]" line (first build of a session only), the "Job is a
    success!"/"Job failed" and "Illumination:" lines, the quality level used (0 Preview .. 3 Production), any critical
    error, whether the editor exited, the minutes taken and a verdict (OK, FAILED, CRASH, TIMEOUT, NOT RUN). Follow a returned job id with job_wait.

    Args:
      what: which build.
      timeout_seconds: how long to wait.
      quality: lighting only: Build Quality to pick in Lighting Build Options: Preview, Medium, High or Production
        (default: what the dialog shows, Preview here).
      wait_seconds: lighting only: wait this long before returning a job id.
    """
    p = ed.guard('build')
    if what == 'lighting':
        ed.close_kismet(p)
        j = proc.start_job('lighting', 'Build Lighting', lambda j: _build_lighting(j, p, timeout_seconds / 60, quality))
        return proc.wait_view(j, wait_seconds)
    ed.close_kismet(p)
    cur = proc.LogCursor(ed.log_path())
    if what in BUILD_MENU: ed.menu_invoke(BUILD_MENU[what])
    else: ed.run_commands(['BUILDCOVER' if what == 'cover' else 'GENERATENAVMESH'], wait_seconds=10)
    time.sleep(3)
    idle = ed.wait_idle(timeout_seconds, 15)
    lines = cur.read()
    results = [win32.text(h) for h in win32.top_windows(p, visible=False) if re.search(r'Lighting|Map Check|Build', win32.text(h))]
    ed.rehide(p)
    s = proc.summarize(lines)
    return {'what': what, 'idle': idle, 'result_windows': results, 'errors': s['errors'][:40],
            'warnings': s['warnings'][:40], 'log_tail': [l for l in lines if 'FLUSHLOG' not in l][-40:]}


@tool()
def editor_map_check() -> dict:
    """Runs Map Check without its window (MAP CHECK DONTDISPLAYDIALOG) and returns the messages from the log."""
    r = ed.run_commands(['MAP CHECK DONTDISPLAYDIALOG'], wait_seconds=120, settle=3)
    lines = r[0].get('lines', []) if r else []
    return {'lines': [l for l in lines if 'FLUSHLOG' not in l], **{k: v for k, v in proc.summarize(lines).items() if k != 'source_messages'}}


@tool()
def editor_kismet(action: Literal['open', 'close', 'paste'], text: str = '', file: str = '') -> dict:
    """UnrealKismet for the open map. open: View > UnrealKismet. close: closes it (do this before MAP LOAD/IMPORT).
    paste: puts Kismet T3D (Begin Object Class=Seq... blocks, the editor's copy format) on the clipboard and posts
    Ctrl+V to the Kismet viewport without taking focus; references like ROObjective'ROObjective_0' bind to actors.

    Args:
      action: open, close or paste.
      text: Kismet T3D text for paste.
      file: or a file holding it.
    """
    p = ed.guard('kismet')
    if action == 'open':
        ed.menu_invoke(9727); time.sleep(2); ed.rehide(p); return {'open': bool(ed.find_top(p, 'UnrealKismet'))}
    if action == 'close':
        return {'closed': ed.close_kismet(p)}
    s = open(file, encoding='utf-8', errors='replace').read() if file else text
    if not s.strip(): raise ToolError('Nothing to paste')
    k = ed.find_top(p, 'UnrealKismet')
    if not k:
        ed.menu_invoke(9727); time.sleep(2.5); ed.rehide(p); k = ed.find_top(p, 'UnrealKismet')
    if not k: raise ToolError('UnrealKismet did not open')
    vp = next((c for c in win32.children(k) if win32.cls(c) == 'UnrealEdUnrealUWindowsClient'), None)
    if not vp: raise ToolError('No Kismet viewport')
    win32.set_clipboard(s)
    win32.post_ctrl_key(vp, 0x56, 0x2F)
    time.sleep(0.8)
    return {'pasted_lines': s.count('\n') + 1, 'window': win32.text(k)}


BLANK_STDDEV = 3.0     # brightness deviation under this = a uniform frame
# A uniform frame counts as blank (not rendered) only when it is near black or near white; a uniform mid-tone frame
# can be a real view (Greenroom's flat green ground seen from above) and is only flagged low_detail.


class CaptureSession:
    """Makes an editor window capturable for a series of shots and restores it after. A hidden window does not
    render, and an off-screen one does not render its Direct3D viewport either, so a hidden window is shown on the
    primary monitor but invisible: layered at alpha 0, click-through, no taskbar button, bottom of the z-order.
    Hiders in any process leave such a window alone, so captures from another process work while the server keeps
    the editor hidden. Optionally resizes the window so the captured area (window or viewport) has an exact size."""

    def __init__(self, p, window='Unreal Editor', viewport_only=False, width=0, height=0, warmup=1.5):
        self.p = p; self.viewport_only = viewport_only; self.size = (width, height); self.warmup = warmup
        self.w = ed.find_top(p, window)
        if not self.w: raise ToolError('No window titled like %r' % window)
        if viewport_only and self.w != ed.main_window(p): raise ToolError('viewport_only works on the main window')

    def __enter__(self):
        self.was_hidden = not win32.is_visible(self.w)
        self.rect0 = win32.rect(self.w)
        if self.was_hidden:
            # shown invisibly (alpha 0, click-through, bottom of the z-order): it renders but cannot be seen
            self.state = win32.show_invisible(self.w, self.rect0[2], self.rect0[3])
            if self.state['maximized'] and self.w == ed.main_window(self.p): ed._state['main_maximized'] = True
        if self.size[0] and self.size[1]:
            tw, th = self.size
            if self.viewport_only:
                time.sleep(0.5); vp = ed.viewport(self.p)
                _, _, vw, vh = win32.rect(vp); _, _, ww, wh = win32.rect(self.w)
                win32.resize(self.w, ww + tw - vw, wh + th - vh)
            else:
                win32.resize(self.w, tw, th)
        time.sleep(self.warmup)
        return self

    def crop(self):
        if not self.viewport_only: return None
        vp = ed.viewport(self.p)
        if not vp: raise ToolError('No viewport found')
        wx, wy, _, _ = win32.rect(self.w); vx, vy, vw, vh = win32.rect(vp)
        return (vx - wx, vy - wy, vw, vh)

    def vp_stats(self):
        """Brightness stats of the viewport area alone (so toolbars do not hide an unrendered viewport)."""
        if self.w != ed.main_window(self.p): return None
        vp = ed.viewport(self.p)
        if not vp: return None
        wx, wy, _, _ = win32.rect(self.w); vx, vy, vw, vh = win32.rect(vp)
        return win32.capture(self.w, 0.25, (vx - wx, vy - wy, vw, vh))[2]

    def shot(self, scale):
        vp = ed.viewport(self.p) if self.w == ed.main_window(self.p) else None
        if vp: win32.u32.RedrawWindow(vp, None, None, 0x0001 | 0x0100); time.sleep(0.3)   # INVALIDATE | UPDATENOW
        png, size, (mean, sd) = win32.capture(self.w, max(0.1, min(1.0, scale)), self.crop())
        if not self.viewport_only and vp:
            mean, sd = self.vp_stats()                  # judge the frame by its viewport, not the toolbars
        uniform = sd < BLANK_STDDEV
        return png, {'size': list(size), 'mean': mean, 'stddev': sd, 'blank': uniform and (mean < 8 or mean > 247),
                     'low_detail': uniform}

    def __exit__(self, *a):
        if self.was_hidden:
            win32.restore_hidden(self.w, self.state)
        else:
            x, y, w, h = self.rect0
            if self.size[0] and self.size[1]: win32.resize(self.w, w, h)
            win32.move(self.w, x, y)


def _camera_cmd(c):
    c = list(c) + [0] * (6 - len(c))
    return 'BUGITGO %g %g %g %d %d %d' % (c[0], c[1], c[2], int(c[3]), int(c[4]), int(c[5]))


def _post_key(p, vk):
    vp = ed.viewport(p)
    if not vp: raise ToolError('No viewport found')
    win32.post(vp, win32.WM_KEYDOWN, vk, 0x00220001); time.sleep(0.15); win32.post(vp, win32.WM_KEYUP, vk, 0xC0220001)


def _take_shots(shots, scale, window, viewport_only, width, height, game_view, retry_blank):
    p = ed.guard('screenshots')
    if ed.modal_open(p): raise ToolError('A modal dialog is open: %s' % ed.open_dialogs(p))
    results = []
    with CaptureSession(p, window, viewport_only, width, height) as cs:
        if game_view: _post_key(p, 0x47); time.sleep(1.0)       # G: Game View on (editor sprites, volumes, paths hidden)
        try:
            for i, s in enumerate(shots):
                settle = float(s.get('settle_seconds', 4))
                if s.get('camera'):
                    t0 = time.time()
                    ed.run_commands([_camera_cmd(s['camera'])], wait_seconds=settle + 5, settle=0.5)
                    time.sleep(max(0, settle - (time.time() - t0)))
                png, info = cs.shot(scale)
                if info['blank'] and retry_blank:
                    time.sleep(max(2.0, settle)); png, info = cs.shot(scale); info['retried'] = True   # shot() redraws first
                if s.get('path'):
                    path = os.path.abspath(s['path']); os.makedirs(os.path.dirname(path), exist_ok=True)
                    open(path, 'wb').write(png); info['path'] = path
                info['index'] = i
                if s.get('camera'): info['camera'] = s['camera']
                results.append((png, info))
        finally:
            if game_view: _post_key(p, 0x47); time.sleep(0.5)       # G again: back to the editor view
    return results, cs


@tool(read_only=True)
def editor_screenshot(path: str = '', camera: List[float] = None, scale: float = 0.5, window: str = 'Unreal Editor',
                      settle_seconds: float = 4, viewport_only: bool = False, width: int = 0, height: int = 0,
                      game_view: bool = False, retry_blank: bool = True, inline: bool = True):
    """Captures an editor window (default the main window) without bringing it to the front, also while the editor
    is hidden and from any process: a hidden window is shown invisibly for the capture (alpha 0, click-through, at
    the bottom of the window stack), since a window off screen does not render its viewport. Optionally moves the viewport
    cameras first with BUGITGO x y z pitch yaw roll (unreal units, X north, Y east, 50 uu = 1 m; rotator units,
    65536 = 360 degrees). Reports the frame's brightness mean and stddev; a blank frame (uniform and near black or
    white: not rendered) is retried once after another settle; a uniform mid-tone frame is flagged low_detail.

    Args:
      path: PNG file to write (optional).
      camera: [x, y, z, pitch, yaw, roll] for BUGITGO (optional).
      scale: size factor for the picture (0.1 to 1).
      window: part of the window title (e.g. UnrealKismet).
      settle_seconds: wait after moving the camera.
      viewport_only: capture only the perspective viewport (main window), without toolbars.
      width: with height, resize so the captured area (viewport or window) is exactly this size before scaling.
      height: see width.
      game_view: toggle the viewport's Game View (G) for the shot and back after: hides editor-only sprites, volumes
        and paths. Assumes the viewport is in the normal editor view beforehand.
      retry_blank: retry once when the frame is blank.
      inline: return the image in the result.
    """
    res, cs = _take_shots([{'path': path, 'camera': camera, 'settle_seconds': settle_seconds}], scale, window,
                          viewport_only, width, height, game_view, retry_blank)
    png, info = res[0]
    info.update(window=win32.text(cs.w), captured_while_hidden=cs.was_hidden)
    return (info, Image(png)) if inline else info


@tool(read_only=True)
def editor_screenshots(shots: List[dict], scale: float = 1.0, window: str = 'Unreal Editor', viewport_only: bool = False,
                       width: int = 0, height: int = 0, game_view: bool = False, retry_blank: bool = True) -> dict:
    """Takes a list of shots in one call: the window is made capturable once (shown invisibly if the editor is hidden),
    then for each shot the cameras move (BUGITGO), the shot waits its settle time and is saved. Same options as
    editor_screenshot. Returns per-shot path, size, brightness mean/stddev, blank flag and whether it was retried.

    Args:
      shots: [{"path": "x.png", "camera": [x, y, z, pitch, yaw, roll], "settle_seconds": 10}, ...].
      scale: size factor for every picture.
      window: part of the window title.
      viewport_only: capture only the perspective viewport.
      width: with height, exact size of the captured area before scaling.
      height: see width.
      game_view: Game View (G) on for the whole batch and back off after.
      retry_blank: retry a blank frame once.
    """
    if not shots: raise ToolError('No shots')
    t0 = time.time()
    res, cs = _take_shots(shots, scale, window, viewport_only, width, height, game_view, retry_blank)
    infos = [i for _, i in res]
    return {'window': win32.text(cs.w), 'captured_while_hidden': cs.was_hidden, 'seconds': round(time.time() - t0, 1),
            'blank': [i['index'] for i in infos if i['blank']], 'shots': infos}


@tool()
def editor_click_viewport(settle_seconds: float = 1.0) -> dict:
    """Posts one left click to the centre of the main (perspective) viewport without moving the mouse or taking
    focus. ACTOR ADD crashes a fresh editor until the viewport has been clicked once (it places at the last click
    location). Works on a hidden editor: the window is shown invisibly for the click (alpha 0, click-through, as for
    screenshots), because a hidden viewport neither counts as visible nor handles the click, then hidden again.

    Args:
      settle_seconds: wait after the click before hiding the window again.
    """
    p = ed.guard('click viewport')
    if ed.modal_open(p): raise ToolError('A modal dialog is open: %s' % ed.open_dialogs(p))
    with CaptureSession(p, warmup=1.0) as cs:
        vp = ed.viewport(p)
        if not vp: raise ToolError('No viewport found')
        _, _, w, h = win32.rect(vp)
        win32.post_click(vp, w // 2, h // 2)
        time.sleep(max(0.3, settle_seconds))
        return {'clicked': win32.cls(vp), 'size': [w, h], 'at': [w // 2, h // 2], 'while_hidden': cs.was_hidden}
