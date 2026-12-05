"""Win32 helpers (ctypes) for driving the SDK's windows: processes, top-level windows, child controls, dialogs,
native menus, the clipboard, posted keys and window capture. Techniques:
WM_SETTEXT + posted Enter for the command box, BM_CLICK on wx dialog buttons by label,
WM_COMMAND for menu ids, SetKeyboardState for Ctrl in posted key messages, PrintWindow(PW_RENDERFULLCONTENT)."""
import ctypes, os, struct, time, zlib
from ctypes import wintypes as W

u32 = ctypes.WinDLL('user32', use_last_error=True)
k32 = ctypes.WinDLL('kernel32', use_last_error=True)
g32 = ctypes.WinDLL('gdi32', use_last_error=True)

LRESULT = ctypes.c_ssize_t
WNDENUMPROC = ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
for f, args, res in (
        ('EnumWindows', [WNDENUMPROC, W.LPARAM], W.BOOL), ('EnumChildWindows', [W.HWND, WNDENUMPROC, W.LPARAM], W.BOOL),
        ('GetWindowThreadProcessId', [W.HWND, ctypes.POINTER(W.DWORD)], W.DWORD),
        ('GetClassNameW', [W.HWND, W.LPWSTR, ctypes.c_int], ctypes.c_int),
        ('GetWindowTextW', [W.HWND, W.LPWSTR, ctypes.c_int], ctypes.c_int),
        ('GetWindowTextLengthW', [W.HWND], ctypes.c_int),
        ('IsWindowVisible', [W.HWND], W.BOOL), ('IsWindow', [W.HWND], W.BOOL), ('GetDlgCtrlID', [W.HWND], ctypes.c_int),
        ('IsWindowEnabled', [W.HWND], W.BOOL), ('IsZoomed', [W.HWND], W.BOOL), ('GetParent', [W.HWND], W.HWND),
        ('GetWindowPlacement', [W.HWND, ctypes.c_void_p], W.BOOL), ('SetWindowPlacement', [W.HWND, ctypes.c_void_p], W.BOOL),
        ('ShowWindow', [W.HWND, ctypes.c_int], W.BOOL),
        ('SetWindowPos', [W.HWND, W.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, W.UINT], W.BOOL),
        ('PostMessageW', [W.HWND, W.UINT, W.WPARAM, W.LPARAM], W.BOOL),
        ('SendMessageW', [W.HWND, W.UINT, W.WPARAM, W.LPARAM], LRESULT),
        ('SendMessageTimeoutW', [W.HWND, W.UINT, W.WPARAM, W.LPARAM, W.UINT, W.UINT, ctypes.POINTER(ctypes.c_size_t)], LRESULT),
        ('GetWindowRect', [W.HWND, ctypes.POINTER(W.RECT)], W.BOOL), ('GetClientRect', [W.HWND, ctypes.POINTER(W.RECT)], W.BOOL),
        ('GetMenu', [W.HWND], W.HMENU), ('GetMenuItemCount', [W.HMENU], ctypes.c_int),
        ('GetSubMenu', [W.HMENU, ctypes.c_int], W.HMENU), ('GetMenuItemID', [W.HMENU, ctypes.c_int], W.UINT),
        ('GetMenuStringW', [W.HMENU, W.UINT, W.LPWSTR, ctypes.c_int, W.UINT], ctypes.c_int),
        ('GetMenuState', [W.HMENU, W.UINT, W.UINT], W.UINT),
        ('AttachThreadInput', [W.DWORD, W.DWORD, W.BOOL], W.BOOL),
        ('GetKeyboardState', [ctypes.POINTER(ctypes.c_ubyte)], W.BOOL), ('SetKeyboardState', [ctypes.POINTER(ctypes.c_ubyte)], W.BOOL),
        ('OpenClipboard', [W.HWND], W.BOOL), ('CloseClipboard', [], W.BOOL), ('EmptyClipboard', [], W.BOOL),
        ('SetClipboardData', [W.UINT, W.HANDLE], W.HANDLE), ('GetClipboardData', [W.UINT], W.HANDLE),
        ('GetDC', [W.HWND], W.HDC), ('ReleaseDC', [W.HWND, W.HDC], ctypes.c_int),
        ('PrintWindow', [W.HWND, W.HDC, W.UINT], W.BOOL)):
    fn = getattr(u32, f); fn.argtypes = args; fn.restype = res
for f, args, res in (('GetCurrentThreadId', [], W.DWORD), ('GlobalAlloc', [W.UINT, ctypes.c_size_t], W.HGLOBAL),
                     ('GlobalLock', [W.HGLOBAL], W.LPVOID), ('GlobalUnlock', [W.HGLOBAL], W.BOOL),
                     ('OpenProcess', [W.DWORD, W.BOOL, W.DWORD], W.HANDLE), ('CloseHandle', [W.HANDLE], W.BOOL),
                     ('CreateToolhelp32Snapshot', [W.DWORD, W.DWORD], W.HANDLE),
                     ('TerminateProcess', [W.HANDLE, W.UINT], W.BOOL),
                     ('GetExitCodeProcess', [W.HANDLE, ctypes.POINTER(W.DWORD)], W.BOOL)):
    fn = getattr(k32, f); fn.argtypes = args; fn.restype = res
for f, args, res in (('CreateCompatibleDC', [W.HDC], W.HDC), ('CreateCompatibleBitmap', [W.HDC, ctypes.c_int, ctypes.c_int], W.HBITMAP),
                     ('SelectObject', [W.HDC, W.HGDIOBJ], W.HGDIOBJ), ('DeleteObject', [W.HGDIOBJ], W.BOOL),
                     ('DeleteDC', [W.HDC], W.BOOL), ('SetStretchBltMode', [W.HDC, ctypes.c_int], ctypes.c_int),
                     ('StretchBlt', [W.HDC] + [ctypes.c_int] * 4 + [W.HDC] + [ctypes.c_int] * 4 + [W.DWORD], W.BOOL),
                     ('GetDIBits', [W.HDC, W.HBITMAP, W.UINT, W.UINT, W.LPVOID, W.LPVOID, W.UINT], ctypes.c_int)):
    fn = getattr(g32, f); fn.argtypes = args; fn.restype = res

WM_SETTEXT, WM_KEYDOWN, WM_KEYUP, WM_COMMAND, WM_CLOSE, BM_CLICK = 0x000C, 0x0100, 0x0101, 0x0111, 0x0010, 0x00F5
WM_LBUTTONDOWN, WM_LBUTTONUP, WM_NULL = 0x0201, 0x0202, 0x0000


# ---------------------------------------------------------------- processes
class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [('dwSize', W.DWORD), ('cntUsage', W.DWORD), ('th32ProcessID', W.DWORD), ('th32DefaultHeapID', ctypes.c_size_t),
                ('th32ModuleID', W.DWORD), ('cntThreads', W.DWORD), ('th32ParentProcessID', W.DWORD),
                ('pcPriClassBase', ctypes.c_long), ('dwFlags', W.DWORD), ('szExeFile', ctypes.c_wchar * 260)]


def processes(exe=None):
    """[(pid, exe name)] of running processes, optionally only those named exe (case-insensitive)."""
    k32.Process32FirstW.argtypes = k32.Process32NextW.argtypes = [W.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)
    out = []
    e = PROCESSENTRY32W(); e.dwSize = ctypes.sizeof(e)
    ok = k32.Process32FirstW(snap, ctypes.byref(e))
    while ok:
        if not exe or e.szExeFile.lower() == exe.lower(): out.append((e.th32ProcessID, e.szExeFile))
        ok = k32.Process32NextW(snap, ctypes.byref(e))
    k32.CloseHandle(snap)
    return out


def pid_alive(pid):
    h = k32.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
    if not h: return False
    code = W.DWORD(); k32.GetExitCodeProcess(h, ctypes.byref(code)); k32.CloseHandle(h)
    return code.value == 259                  # STILL_ACTIVE


def exe_path(pid):
    h = k32.OpenProcess(0x1000, False, pid)
    if not h: return ''
    try:
        buf = ctypes.create_unicode_buffer(1024); n = W.DWORD(1024)
        k32.QueryFullProcessImageNameW.argtypes = [W.HANDLE, W.DWORD, W.LPWSTR, ctypes.POINTER(W.DWORD)]
        return buf.value if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)) else ''
    finally:
        k32.CloseHandle(h)


def kill(pid):
    h = k32.OpenProcess(0x0001, False, pid)
    if not h: return False
    ok = k32.TerminateProcess(h, 1); k32.CloseHandle(h); return bool(ok)


# ---------------------------------------------------------------- windows
def cls(h):
    b = ctypes.create_unicode_buffer(256); u32.GetClassNameW(h, b, 256); return b.value


def text(h):
    n = u32.GetWindowTextLengthW(h)
    b = ctypes.create_unicode_buffer(max(n + 1, 2)); u32.GetWindowTextW(h, b, len(b)); return b.value


def rect(h):
    r = W.RECT(); u32.GetWindowRect(h, ctypes.byref(r)); return (r.left, r.top, r.right - r.left, r.bottom - r.top)


def top_windows(pid, visible=True):
    out = []
    def cb(h, _):
        p = W.DWORD(); u32.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value == pid and (not visible or u32.IsWindowVisible(h)): out.append(h)
        return True
    u32.EnumWindows(WNDENUMPROC(cb), 0)
    return out


def children(parent):
    out = []
    def cb(h, _): out.append(h); return True
    u32.EnumChildWindows(parent, WNDENUMPROC(cb), 0)
    return out


def describe(h):
    x, y, w, hh = rect(h)
    return {'hwnd': '%X' % (h or 0), 'class': cls(h), 'id': u32.GetDlgCtrlID(h), 'visible': bool(u32.IsWindowVisible(h)),
            'rect': [x, y, w, hh], 'text': text(h)}


def is_dialog(h): return cls(h) == '#32770'


def dialog_text(h):
    parts = [text(c) for c in children(h)]
    return text(h) + ': ' + '|'.join(p for p in parts if p)


def dialogs(pid):
    return [h for h in top_windows(pid) if is_dialog(h)]


def is_visible(h): return bool(u32.IsWindowVisible(h))
def hide(h): u32.ShowWindow(h, 0)                  # SW_HIDE
def show_noactivate(h): u32.ShowWindow(h, 4)       # SW_SHOWNOACTIVATE: does not take focus


def move(h, x, y):
    u32.SetWindowPos(h, None, x, y, 0, 0, 0x0001 | 0x0004 | 0x0010)   # NOSIZE | NOZORDER | NOACTIVATE


def responding(h, ms=3000):
    res = ctypes.c_size_t()
    return bool(u32.SendMessageTimeoutW(h, WM_NULL, 0, 0, 0x0002, ms, ctypes.byref(res)))   # SMTO_ABORTIFHUNG


def post(h, msg, wp=0, lp=0): return bool(u32.PostMessageW(h, msg, wp, lp))


def set_text(h, s):
    buf = ctypes.create_unicode_buffer(s)
    return u32.SendMessageW(h, WM_SETTEXT, 0, ctypes.cast(buf, ctypes.c_void_p).value)


def _norm_label(s): return s.replace('&', '').replace('’', "'").strip().lower()


def button_labels(dlg):
    return [_norm_label(text(c)) for c in children(dlg) if cls(c) == 'Button']


def click_button(dlg, label):
    """Posts BM_CLICK to the child Button whose label (without '&', any apostrophe) matches; True if found."""
    want = _norm_label(label)
    for c in children(dlg):
        if cls(c) == 'Button' and _norm_label(text(c)) == want:
            post(c, BM_CLICK); return True
    return False


def click_first(dlg, labels):
    """Clicks the first of `labels` the dialog has; returns that label or None."""
    have = set(button_labels(dlg))
    for l in labels:
        if _norm_label(l) in have and click_button(dlg, l): return l
    return None


STD_IDS = {'ok': 1, 'cancel': 2, 'abort': 3, 'retry': 4, 'ignore': 5, 'yes': 6, 'no': 7, 'close': 8}


def answer(dlg, button):
    """Clicks the button by label; falls back to WM_COMMAND with the standard id; 'close' sends WM_CLOSE."""
    b = button.lower()
    if b == 'close': return post(dlg, WM_CLOSE)
    if click_button(dlg, button): return True
    return post(dlg, WM_COMMAND, STD_IDS.get(b, 0))


# ---------------------------------------------------------------- menus
def menu_items(h):
    """[(id, 'Top > Sub > Item', enabled, checked)] of a window's native menu bar."""
    out = []
    def walk(m, path):
        for i in range(u32.GetMenuItemCount(m)):
            b = ctypes.create_unicode_buffer(256); u32.GetMenuStringW(m, i, b, 256, 0x400)
            t = b.value.replace('&', '').split('\t')[0]
            sub = u32.GetSubMenu(m, i)
            if sub: walk(sub, path + t + ' > ')
            else:
                mid = u32.GetMenuItemID(m, i)
                if mid in (0, 0xFFFFFFFF) or not t: continue
                st = u32.GetMenuState(m, i, 0x400)
                out.append((mid, path + t, not (st & 0x3), bool(st & 0x8)))
    m = u32.GetMenu(h)
    if m: walk(m, '')
    return out


# ---------------------------------------------------------------- clipboard and keys
def set_clipboard(s):
    data = (s + '\0').encode('utf-16-le')
    for _ in range(10):
        if u32.OpenClipboard(None): break
        time.sleep(0.1)
    else:
        raise OSError('clipboard busy')
    try:
        u32.EmptyClipboard()
        hg = k32.GlobalAlloc(0x0002, len(data)); p = k32.GlobalLock(hg)
        ctypes.memmove(p, data, len(data)); k32.GlobalUnlock(hg)
        u32.SetClipboardData(13, hg)               # CF_UNICODETEXT
    finally:
        u32.CloseClipboard()


def post_ctrl_key(h, vk, scan):
    """Posts Ctrl+<vk> to a window without focus: Ctrl is set in the target thread's key-state table, since UE3 reads
    modifiers with GetKeyState."""
    target = u32.GetWindowThreadProcessId(h, None)
    me = k32.GetCurrentThreadId()
    u32.AttachThreadInput(me, target, True)
    try:
        saved = (ctypes.c_ubyte * 256)(); u32.GetKeyboardState(saved)
        st = (ctypes.c_ubyte * 256)(*saved); st[0x11] = 0x80; st[0xA2] = 0x80; u32.SetKeyboardState(st)
        def key(msg, vk_, sc, up):
            l = 1 | (sc << 16) | (0xC0000000 if up else 0)
            post(h, msg, vk_, ctypes.c_long(l if l < 2 ** 31 else l - 2 ** 32).value)
        key(WM_KEYDOWN, 0x11, 0x1D, False); key(WM_KEYDOWN, vk, scan, False)
        time.sleep(0.4)
        key(WM_KEYUP, vk, scan, True); key(WM_KEYUP, 0x11, 0x1D, True)
        time.sleep(0.3)
        u32.SetKeyboardState(saved)
    finally:
        u32.AttachThreadInput(me, target, False)


def post_click(h, x, y):
    lp = (y << 16) | (x & 0xFFFF)
    post(h, WM_LBUTTONDOWN, 1, lp); time.sleep(0.12); post(h, WM_LBUTTONUP, 0, lp)


# ---------------------------------------------------------------- capture
class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [('biSize', W.DWORD), ('biWidth', ctypes.c_long), ('biHeight', ctypes.c_long), ('biPlanes', W.WORD),
                ('biBitCount', W.WORD), ('biCompression', W.DWORD), ('biSizeImage', W.DWORD), ('biXPelsPerMeter', ctypes.c_long),
                ('biYPelsPerMeter', ctypes.c_long), ('biClrUsed', W.DWORD), ('biClrImportant', W.DWORD)]


def png_bytes(w, h, bgra):
    rows = bytearray()
    stride = w * 4
    for y in range(h):
        row = bgra[y * stride:(y + 1) * stride]
        rgb = bytearray(w * 3); rgb[0::3] = row[2::4]; rgb[1::3] = row[1::4]; rgb[2::3] = row[0::4]
        rows += b'\0' + rgb
    def chunk(t, d): return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(bytes(rows), 6)) + chunk(b'IEND', b''))


def pixel_stats(bgra, samples=40000):
    """Mean and standard deviation of brightness (0..255) over a sample of pixels: a uniform frame (all black, all
    white, a cleared viewport) has a small deviation."""
    n = len(bgra) // 4
    step = max(1, n // samples)
    b = bgra[0::4 * step]; g = bgra[1::4 * step]; r = bgra[2::4 * step]
    vals = [(x + y + z) / 3.0 for x, y, z in zip(b, g, r)]
    if not vals: return 0.0, 0.0
    m = sum(vals) / len(vals)
    sd = (sum((v - m) ** 2 for v in vals) / len(vals)) ** 0.5
    return round(m, 2), round(sd, 2)


def capture(h, scale=1.0, crop=None):
    """(PNG bytes, (w, h), (mean, stddev)) of a window, PrintWindow with PW_RENDERFULLCONTENT so DirectX viewports
    render without focus. crop=(x, y, w, h) in window coordinates keeps only that part (e.g. one viewport)."""
    _, _, w, hh = rect(h)
    if w <= 0 or hh <= 0: raise OSError('window has no size')
    cx, cy, cw, ch = crop if crop else (0, 0, w, hh)
    cx, cy = max(0, cx), max(0, cy); cw, ch = max(1, min(cw, w - cx)), max(1, min(ch, hh - cy))
    sdc = u32.GetDC(None)
    mdc = g32.CreateCompatibleDC(sdc); bmp = g32.CreateCompatibleBitmap(sdc, w, hh); old = g32.SelectObject(mdc, bmp)
    u32.PrintWindow(h, mdc, 2)
    ow, oh = max(1, int(cw * scale)), max(1, int(ch * scale))
    if (cx, cy, cw, ch) != (0, 0, w, hh) or (ow, oh) != (w, hh):
        mdc2 = g32.CreateCompatibleDC(sdc); bmp2 = g32.CreateCompatibleBitmap(sdc, ow, oh); old2 = g32.SelectObject(mdc2, bmp2)
        g32.SetStretchBltMode(mdc2, 4)              # HALFTONE
        g32.StretchBlt(mdc2, 0, 0, ow, oh, mdc, cx, cy, cw, ch, 0x00CC0020)
        g32.SelectObject(mdc, old); g32.DeleteObject(bmp); g32.DeleteDC(mdc)
        mdc, bmp, old = mdc2, bmp2, old2
    bi = BITMAPINFOHEADER(); bi.biSize = ctypes.sizeof(bi); bi.biWidth = ow; bi.biHeight = -oh; bi.biPlanes = 1; bi.biBitCount = 32
    buf = ctypes.create_string_buffer(ow * oh * 4)
    g32.SelectObject(mdc, old)
    g32.GetDIBits(mdc, bmp, 0, oh, buf, ctypes.byref(bi), 0)
    g32.DeleteObject(bmp); g32.DeleteDC(mdc); u32.ReleaseDC(None, sdc)
    return png_bytes(ow, oh, buf.raw), (ow, oh), pixel_stats(buf.raw)


class WINDOWPLACEMENT(ctypes.Structure):
    _fields_ = [('length', W.UINT), ('flags', W.UINT), ('showCmd', W.UINT), ('ptMinPosition', W.POINT),
                ('ptMaxPosition', W.POINT), ('rcNormalPosition', W.RECT)]


def get_placement(h):
    wp = WINDOWPLACEMENT(); wp.length = ctypes.sizeof(wp)
    u32.GetWindowPlacement(h, ctypes.byref(wp)); return wp


def set_placement(h, wp):
    wp.length = ctypes.sizeof(wp); return bool(u32.SetWindowPlacement(h, ctypes.byref(wp)))


def is_maximized(h): return bool(u32.IsZoomed(h))


GWL_STYLE, WS_MAXIMIZE = -16, 0x01000000
u32.GetWindowLongPtrW.argtypes = [W.HWND, ctypes.c_int]; u32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
u32.SetWindowLongPtrW.argtypes = [W.HWND, ctypes.c_int, ctypes.c_ssize_t]; u32.SetWindowLongPtrW.restype = ctypes.c_ssize_t


GWL_EXSTYLE = -20
WS_EX_LAYERED, WS_EX_TRANSPARENT, WS_EX_TOOLWINDOW, WS_EX_APPWINDOW = 0x80000, 0x20, 0x80, 0x40000
CAPTURE_MARK = WS_EX_LAYERED | WS_EX_TRANSPARENT
u32.SetLayeredWindowAttributes.argtypes = [W.HWND, W.DWORD, ctypes.c_ubyte, W.DWORD]


def show_invisible(h, w, hh):
    """Shows a hidden window so it renders but cannot be seen or clicked: layered at alpha 0, click-through, no
    taskbar button, at the bottom of the z-order, on the primary monitor. (Off-screen windows do not render their
    Direct3D viewports at all, and a maximized window would come back maximized, so the maximized style is cleared
    first.) Returns the state restore_hidden() needs."""
    st = {'style': u32.GetWindowLongPtrW(h, GWL_STYLE), 'ex': u32.GetWindowLongPtrW(h, GWL_EXSTYLE), 'rect': rect(h)}
    st['maximized'] = bool(st['style'] & WS_MAXIMIZE) or get_placement(h).showCmd == 3
    if st['style'] & WS_MAXIMIZE: u32.SetWindowLongPtrW(h, GWL_STYLE, st['style'] & ~WS_MAXIMIZE)
    u32.SetWindowLongPtrW(h, GWL_EXSTYLE, (st['ex'] | CAPTURE_MARK | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW)
    u32.SetLayeredWindowAttributes(h, 0, 0, 2)                                  # LWA_ALPHA, alpha 0
    u32.SetWindowPos(h, W.HWND(1), 0, 0, w, hh, 0x0010)                         # HWND_BOTTOM, NOACTIVATE
    u32.ShowWindow(h, 4)                                                        # SW_SHOWNOACTIVATE
    return st


def make_invisible(h):
    """Leaves a window shown (it keeps rendering) but invisible and click-through: layered alpha 0, transparent to
    the mouse, no taskbar button, bottom of the z-order. For windows that show themselves again when hidden (the
    game). Does nothing if already done."""
    ex = u32.GetWindowLongPtrW(h, GWL_EXSTYLE)
    if ex & CAPTURE_MARK == CAPTURE_MARK: return False
    u32.SetWindowLongPtrW(h, GWL_EXSTYLE, (ex | CAPTURE_MARK | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW)
    u32.SetLayeredWindowAttributes(h, 0, 0, 2)
    u32.SetWindowPos(h, W.HWND(1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)        # BOTTOM, NOSIZE|NOMOVE|NOACTIVATE
    return True


def restore_hidden(h, st):
    """Hides the window and puts back its styles and rectangle (it stays hidden)."""
    u32.ShowWindow(h, 0)
    u32.SetLayeredWindowAttributes(h, 0, 255, 2)
    u32.SetWindowLongPtrW(h, GWL_EXSTYLE, st['ex'])
    x, y, w, hh = st['rect']
    u32.SetWindowPos(h, None, x, y, w, hh, 0x0004 | 0x0010 | 0x0020)            # NOZORDER | NOACTIVATE | FRAMECHANGED


def is_capture_window(h):
    """True while a window is shown invisibly for a capture (by any process)."""
    return u32.GetWindowLongPtrW(h, GWL_EXSTYLE) & CAPTURE_MARK == CAPTURE_MARK


def on_screen(h):
    """Visible to a person: shown, on a monitor, and not an invisible capture window."""
    return is_visible(h) and not offscreen(h) and not is_capture_window(h)


def show_offscreen(h, w, hh):
    """Shows a hidden window off-screen (x = y = -32000) without activating it, so it renders for a capture but never
    appears on the desktop. Order matters: a maximized window comes back maximized on screen when shown, and
    SetWindowPlacement pulls an off-monitor rectangle back on screen. So: clear the maximized style while hidden,
    move it with SetWindowPos (which does not clamp), then show it. Returns True if it was maximized."""
    style = u32.GetWindowLongPtrW(h, GWL_STYLE)
    was_max = bool(style & WS_MAXIMIZE) or get_placement(h).showCmd == 3
    if style & WS_MAXIMIZE: u32.SetWindowLongPtrW(h, GWL_STYLE, style & ~WS_MAXIMIZE)
    u32.SetWindowPos(h, None, OFFSCREEN, OFFSCREEN, w, hh, 0x0004 | 0x0010)   # NOZORDER | NOACTIVATE
    u32.ShowWindow(h, 4)                                                         # SW_SHOWNOACTIVATE
    return was_max


u32.RedrawWindow.argtypes = [W.HWND, ctypes.c_void_p, ctypes.c_void_p, W.UINT]; u32.RedrawWindow.restype = W.BOOL


def redraw(h):
    """Asks a window and its children to repaint now (a just-shown UE3 viewport stays white until it is redrawn)."""
    u32.RedrawWindow(h, None, None, 0x0001 | 0x0004 | 0x0080 | 0x0100)   # INVALIDATE | ERASE | ALLCHILDREN | UPDATENOW


def resize(h, w, hh):
    u32.SetWindowPos(h, None, 0, 0, w, hh, 0x0002 | 0x0004 | 0x0010)   # NOMOVE | NOZORDER | NOACTIVATE


OFFSCREEN = -32000


def offscreen(h): return rect(h)[0] < -10000
