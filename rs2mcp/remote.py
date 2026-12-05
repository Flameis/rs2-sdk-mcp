"""Memory in another process, for window messages whose parameters are pointers (toolbar and tooltip queries)."""
import ctypes
from ctypes import wintypes as W

k32 = ctypes.WinDLL('kernel32', use_last_error=True)
k32.OpenProcess.restype = W.HANDLE
k32.VirtualAllocEx.argtypes = [W.HANDLE, ctypes.c_void_p, ctypes.c_size_t, W.DWORD, W.DWORD]
k32.VirtualAllocEx.restype = ctypes.c_void_p
k32.VirtualFreeEx.argtypes = [W.HANDLE, ctypes.c_void_p, ctypes.c_size_t, W.DWORD]
k32.ReadProcessMemory.argtypes = [W.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
k32.WriteProcessMemory.argtypes = [W.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
k32.CloseHandle.argtypes = [W.HANDLE]


class RemoteMem:
    def __init__(self, pid, size=4096):
        self.pid, self.size = pid, size

    def __enter__(self):
        self.h = k32.OpenProcess(0x0008 | 0x0010 | 0x0020, False, self.pid)   # VM_OPERATION | VM_READ | VM_WRITE
        if not self.h: raise OSError('cannot open process %d' % self.pid)
        self.addr = k32.VirtualAllocEx(self.h, None, self.size, 0x3000, 0x04)
        if not self.addr:
            k32.CloseHandle(self.h); raise OSError('cannot allocate in process %d' % self.pid)
        return self

    def read(self, off, n):
        b = ctypes.create_string_buffer(n); g = ctypes.c_size_t()
        k32.ReadProcessMemory(self.h, ctypes.c_void_p(self.addr + off), b, n, ctypes.byref(g))
        return b.raw[:g.value]

    def write(self, off, data):
        g = ctypes.c_size_t()
        k32.WriteProcessMemory(self.h, ctypes.c_void_p(self.addr + off), data, len(data), ctypes.byref(g))

    def wstr(self, off, maxch=512):
        raw = self.read(off, maxch * 2); i = 0
        while i + 1 < len(raw) and raw[i:i + 2] != b'\0\0': i += 2
        return raw[:i].decode('utf-16-le', 'replace')

    def __exit__(self, *a):
        k32.VirtualFreeEx(self.h, ctypes.c_void_p(self.addr), 0, 0x8000); k32.CloseHandle(self.h)
