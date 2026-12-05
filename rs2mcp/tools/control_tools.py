"""Buttons and toolbars of editor windows that have no menu item: the side panel (modes, brush builders, CSG, volumes,
visibility), status-bar toggles, the main and per-viewport toolbars. Names come from the controls' own tooltips
(read with TTM_ENUMTOOLSW through memory allocated in the editor's process; read-only) or the menu item that shares
the command id. Viewport-toolbar buttons supply their tooltip by callback only on a real hover, so they are listed
by id; their functions have console equivalents (VIEWMODE, SHOW, REALTIME, CAMERA) usable with editor_command."""
import re
from ..protocol import tool, ToolError
from .. import editor as ed, win32
from ..remote import RemoteMem

TTM_GETTOOLCOUNT, TTM_ENUMTOOLSW = 0x040D, 0x043A
TB_GETBUTTON, TB_BUTTONCOUNT = 0x0417, 0x0418
BM_GETSTATE = 0x00F2


def _tooltip_tools(p):
    """{control hwnd: tooltip text} for tools registered by window handle (TTF_IDISHWND)."""
    tools = {}
    with RemoteMem(p, 8192) as rm:
        for tip in [h for h in win32.top_windows(p, visible=False) if win32.cls(h) == 'tooltips_class32']:
            for i in range(win32.u32.SendMessageW(tip, TTM_GETTOOLCOUNT, 0, 0) or 0):
                # TOOLINFOW (x64, 72 bytes): cbSize@0 uFlags@4 hwnd@8 uId@16 rect@24 hinst@40 lpszText@48
                ti = bytearray(72); ti[0:4] = (72).to_bytes(4, 'little')
                ti[48:56] = (rm.addr + 4096).to_bytes(8, 'little')
                rm.write(0, bytes(ti)); rm.write(4096, b'\0\0')
                if not win32.u32.SendMessageW(tip, TTM_ENUMTOOLSW, i, rm.addr): continue
                back = rm.read(0, 72)
                if not int.from_bytes(back[4:8], 'little') & 0x01: continue
                if int.from_bytes(back[48:56], 'little') != rm.addr + 4096: continue   # callback text
                t = rm.wstr(4096)
                if t: tools[int.from_bytes(back[16:24], 'little')] = t
    return tools


def _toolbar_buttons(p, tb):
    out = []
    with RemoteMem(p, 4096) as rm:
        for i in range(win32.u32.SendMessageW(tb, TB_BUTTONCOUNT, 0, 0) or 0):
            win32.u32.SendMessageW(tb, TB_GETBUTTON, i, rm.addr)              # TBBUTTON, 32 bytes on x64
            raw = rm.read(0, 32)
            if len(raw) < 10 or raw[9] & 0x01: continue                       # BTNS_SEP
            st = raw[8]
            out.append({'id': int.from_bytes(raw[4:8], 'little', signed=True),
                        'checked': bool(st & 0x01), 'enabled': bool(st & 0x04)})
    return out


def _controls(p, window):
    w = ed.find_top(p, window)
    if not w: raise ToolError('No editor window titled like %r' % window)
    tips = _tooltip_tools(p)
    menu = {i: t for i, t, _, _ in win32.menu_items(w)}
    buttons, toolbars, other = [], [], []
    for c in win32.children(w):
        if not win32.u32.IsWindowVisible(c): continue
        _, _, cw, ch = win32.rect(c)
        if cw * ch == 0: continue
        k, cid = win32.cls(c), win32.u32.GetDlgCtrlID(c)
        if k == 'ToolbarWindow32':
            bts = _toolbar_buttons(p, c)
            for b in bts:
                if b['id'] in menu: b['name'] = menu[b['id']].split(' > ')[-1]; b['menu'] = menu[b['id']]
            toolbars.append({'toolbar_id': cid, 'hwnd': c, 'buttons': bts})
        elif k == 'Button':
            st = win32.u32.SendMessageW(c, BM_GETSTATE, 0, 0) or 0
            b = {'id': cid, 'hwnd': c, 'name': tips.get(c) or win32.text(c), 'checked': bool(st & 0x03)}
            if cid in menu: b['menu'] = menu[cid]
            buttons.append(b)
        elif c in tips:
            other.append({'class': k, 'id': cid, 'name': tips[c]})
    return w, buttons, toolbars, other


AUTOSAVE_IDS = {6142, 6045, 6185, 6186}         # status-bar toggle and options, View menu autosave items


def _refuse_autosave(idc, name):
    if idc in AUTOSAVE_IDS or 'autosave' in (name or '').lower():
        raise ToolError('Autosave controls are blocked: autosave stays off (it crashed the editor mid-save)')


def _press_toolbar(t, idc):
    win32.post(win32.u32.GetParent(t['hwnd']), win32.WM_COMMAND, idc & 0xFFFF, t['hwnd'])


@tool(read_only=True)
def editor_controls(window: str = 'Unreal Editor', filter: str = '') -> dict:
    """Every visible button of an editor window with its command id, name and checked state: side panel (modes,
    brush builders, CSG, volumes, show/hide), status-bar toggles (grid, autosave), main toolbar and each viewport's
    toolbar, plus other named controls (DrawScale boxes, far-plane slider, coordinate system). Names come from
    tooltips or the menu item with the same id; viewport-toolbar buttons have none (use console commands such as
    VIEWMODE/SHOW/REALTIME for those). Press one with editor_click_control. Menus are in editor_menu.

    Args:
      window: part of the window title.
      filter: regex on the name (unnamed buttons are dropped when set).
    """
    p = ed.pid()
    w, buttons, toolbars, other = _controls(p, window)
    rx = re.compile(filter, re.I) if filter else None
    keep = lambda n: not rx or bool(rx.search(n or ''))
    return {'window': win32.text(w),
            'buttons': [{k: v for k, v in b.items() if k != 'hwnd'} for b in buttons if keep(b['name'])],
            'toolbars': [{'toolbar_id': t['toolbar_id'], 'buttons': [b for b in t['buttons'] if keep(b.get('name'))]}
                         for t in toolbars],
            'other_controls': [o for o in other if keep(o['name'])]}


@tool()
def editor_click_control(control: str, window: str = 'Unreal Editor', toolbar_id: int = 0) -> dict:
    """Presses a button of an editor window, as listed by editor_controls: by name (tooltip; exact match first,
    then a unique substring, case-insensitive) or by numeric command id. Panel buttons get BM_CLICK; toolbar
    buttons send the WM_COMMAND a click sends. Works with the editor hidden. Examples: "Geometry Mode",
    "Camera Mode", "CSG Add", "Show All", "Toggle Drag Grid", or 6200 with toolbar_id -514.

    Args:
      control: name or numeric command id.
      window: part of the window title.
      toolbar_id: for an id that several toolbars share (one per viewport), which toolbar; default the first.
    """
    p = ed.guard('click control')
    if ed.modal_open(p): raise ToolError('A modal dialog is open: %s' % ed.open_dialogs(p))
    w, buttons, toolbars, other = _controls(p, window)
    want = control.strip().lower()
    if re.fullmatch(r'-?\d+', want):
        idc = int(want)
        _refuse_autosave(idc, '')
        if not toolbar_id:
            b = next((b for b in buttons if b['id'] == idc), None)
            if b:
                win32.post(b['hwnd'], win32.BM_CLICK)
                return {'pressed': b['name'] or idc, 'kind': 'button', 'id': idc}
        for t in toolbars:
            if toolbar_id and t['toolbar_id'] != toolbar_id: continue
            x = next((x for x in t['buttons'] if x['id'] == idc), None)
            if x:
                if not x['enabled']: raise ToolError('Toolbar button %d is disabled' % idc)
                _press_toolbar(t, idc)
                return {'pressed': x.get('name') or idc, 'kind': 'toolbar', 'id': idc, 'toolbar_id': t['toolbar_id']}
        raise ToolError('No button or toolbar button with id %d' % idc)
    named = [('button', b, None) for b in buttons] + [('toolbar', x, t) for t in toolbars for x in t['buttons']]
    exact = [n for n in named if (n[1].get('name') or '').strip().lower() == want]
    part = [n for n in named if want in (n[1].get('name') or '').lower()]
    hits = exact or part
    names = sorted({n[1].get('name') for n in hits})
    if not hits: raise ToolError('No control named %r; see editor_controls' % control)
    if not exact and len(names) > 1: raise ToolError('Ambiguous %r: %s' % (control, names))
    kind, b, t = hits[0]
    _refuse_autosave(b['id'], b.get('name'))
    if kind == 'button':
        win32.post(b['hwnd'], win32.BM_CLICK)
        return {'pressed': b['name'], 'kind': 'button', 'id': b['id']}
    if not b['enabled']: raise ToolError('%s is disabled' % b.get('name'))
    _press_toolbar(t, b['id'])
    return {'pressed': b.get('name'), 'kind': 'toolbar', 'id': b['id'], 'toolbar_id': t['toolbar_id']}
