# Reads and writes uncompressed UE3 packages as saved by the RS2 SDK editor (file version 765, licensee 771).
#   python upk.py <package.upk>            summary, names, imports, exports
#   python upk.py <package.upk> <export>   tagged properties of one export (by index or name)
import struct, sys, mmap

TAG = 0x9E2A83C1


class R:
    """Little-endian reader over bytes"""
    def __init__(self, data, pos=0, pkg=None):
        self.d = data; self.p = pos; self.pkg = pkg
    def take(self, n):
        b = self.d[self.p:self.p + n]
        if len(b) != n:
            raise EOFError('read past end at %d (+%d)' % (self.p, n))
        self.p += n; return b
    def i32(self): return struct.unpack('<i', self.take(4))[0]
    def u32(self): return struct.unpack('<I', self.take(4))[0]
    def u16(self): return struct.unpack('<H', self.take(2))[0]
    def i16(self): return struct.unpack('<h', self.take(2))[0]
    def u8(self): return self.take(1)[0]
    def f32(self): return struct.unpack('<f', self.take(4))[0]
    def u64(self): return struct.unpack('<Q', self.take(8))[0]
    def fstr(self):
        n = self.i32()
        if n == 0: return ''
        if n > 0: return self.take(n)[:-1].decode('latin1')
        return self.take(-n * 2)[:-2].decode('utf-16le')
    def name(self):
        i = self.i32(); n = self.i32()
        s = self.pkg.names[i][0] if self.pkg else '#%d' % i
        return s if n == 0 else '%s_%d' % (s, n - 1)
    def guid(self): return self.take(16)


class W:
    """Little-endian writer"""
    def __init__(self, pkg=None):
        self.b = bytearray(); self.pkg = pkg
    def tell(self): return len(self.b)
    def raw(self, x): self.b += x; return self
    def i32(self, v): self.b += struct.pack('<i', v); return self
    def u32(self, v): self.b += struct.pack('<I', v & 0xFFFFFFFF); return self
    def u16(self, v): self.b += struct.pack('<H', v); return self
    def i16(self, v): self.b += struct.pack('<h', v); return self
    def u8(self, v): self.b += struct.pack('<B', v); return self
    def f32(self, v): self.b += struct.pack('<f', v); return self
    def u64(self, v): self.b += struct.pack('<Q', v); return self
    def fstr(self, s):
        if s == '': return self.i32(0)
        try:
            e = s.encode('ascii') + b'\0'; self.i32(len(e)); self.raw(e)
        except UnicodeEncodeError:
            e = s.encode('utf-16le') + b'\0\0'; self.i32(-(len(e) // 2)); self.raw(e)
        return self
    def name(self, s):
        idx, num = self.pkg.name_ref(s)
        return self.i32(idx).i32(num)
    def patch_i32(self, at, v): self.b[at:at + 4] = struct.pack('<i', v)


class Import:
    def __init__(self, class_package, class_name, outer, name):
        self.class_package = class_package; self.class_name = class_name; self.outer = outer; self.name = name
    def __repr__(self): return 'Import(%s.%s outer=%d %s)' % (self.class_package, self.class_name, self.outer, self.name)


class Export:
    def __init__(self):
        self.class_index = 0; self.super_index = 0; self.outer = 0; self.name = 'None'; self.archetype = 0
        self.flags = 0x000F0004  # RF_Public|RF_Standalone|RF_LoadForClient|Server|Edit + Transactional by default
        self.flags_hi = 0x00070004
        self.size = 0; self.offset = 0; self.export_flags = 0; self.net_object_count = []
        self.guid = b'\0' * 16; self.package_flags = 0
        self._data = b''; self._src = None

    @property
    def data(self):
        # Lazy: packages opened with Package.load(lazy=True) read each export's bytes on first use.
        if self._src is not None:
            return self._src[self.offset:self.offset + self.size]
        return self._data

    @data.setter
    def data(self, v):
        self._data = v; self._src = None


class Package:
    def __init__(self):
        self.ver = 765; self.lic = 771; self.folder = 'None'; self.flags = 0
        self.names = []  # (string, flags64)
        self.imports = []; self.exports = []
        self.guid = b'\0' * 16; self.generations = []; self.engine_ver = 7258; self.cooker_ver = 0
        self.compression = 0; self.package_source = 0; self.additional = []
        self.depends = None; self.thumbs = None
        self._name_index = None

    # ---- names
    def name_ref(self, s):
        if self._name_index is None:
            self._name_index = {n[0].lower(): i for i, n in enumerate(self.names)}
        base, num = s, 0
        if s.lower() not in self._name_index and '_' in s:
            b, _, t = s.rpartition('_')
            if t.isdigit() and not (len(t) > 1 and t[0] == '0'):
                base, num = b, int(t) + 1
        k = base.lower()
        if k not in self._name_index:
            self._name_index[k] = len(self.names); self.names.append((base, 0x0007001000000000))
        return self._name_index[k], num

    def obj_name(self, idx):
        """Full name of an object reference (positive export+1, negative import)"""
        if idx == 0: return 'None'
        if idx > 0:
            e = self.exports[idx - 1]; o = e.outer; n = e.name
        else:
            im = self.imports[-idx - 1]; o = im.outer; n = im.name
        return (self.obj_name(o) + '.' + n) if o else n

    def class_of(self, e):
        if e.class_index == 0: return 'Class'
        if e.class_index < 0: return self.imports[-e.class_index - 1].name
        return self.exports[e.class_index - 1].name

    def find_export(self, key):
        if isinstance(key, int) or key.isdigit(): return int(key)
        for i, e in enumerate(self.exports):
            if e.name.lower() == key.lower(): return i
        raise KeyError(key)

    # ---- reading
    @staticmethod
    def load(path, lazy=False):
        """lazy=True memory-maps the file and reads export data on demand (for 1 GB+ cooked maps)."""
        if lazy:
            with open(path, 'rb') as fh:
                d = mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ)
        else:
            d = open(path, 'rb').read()
        p = Package(); r = R(d, 0, p)
        assert r.u32() == TAG, 'not a package'
        p.ver = r.u16(); p.lic = r.u16()
        p.header_size = r.i32(); p.folder = r.fstr(); p.flags = r.u32()
        nc, no, ec, eo, ic, io = (r.i32() for _ in range(6))
        p.depends_offset = r.i32()
        p.ie_guids_offset = r.i32(); p.import_guids = r.i32(); p.export_guids = r.i32()
        p.thumb_offset = r.i32()
        p.guid = r.guid()
        p.generations = [(r.i32(), r.i32(), r.i32()) for _ in range(r.i32())]
        p.engine_ver = r.i32(); p.cooker_ver = r.i32()
        p.compression = r.u32(); chunks = r.i32()
        assert chunks == 0, 'compressed packages are not supported'
        p.package_source = r.u32()
        p.additional = [r.fstr() for _ in range(r.i32())]
        p.summary_end = r.p
        r.p = no
        for _ in range(nc):
            s = r.fstr(); f = r.u64(); p.names.append((s, f))
        r.p = io
        for _ in range(ic):
            cp = r.name(); cn = r.name(); o = r.i32(); n = r.name()
            p.imports.append(Import(cp, cn, o, n))
        r.p = eo
        for _ in range(ec):
            e = Export()
            e.class_index = r.i32(); e.super_index = r.i32(); e.outer = r.i32(); e.name = r.name()
            e.archetype = r.i32(); e.flags_hi = r.u32(); e.flags = r.u32()
            e.size = r.i32(); e.offset = r.i32(); e.export_flags = r.u32()
            e.net_object_count = [r.i32() for _ in range(r.i32())]
            e.guid = r.guid(); e.package_flags = r.u32()
            p.exports.append(e)
        p.export_table_end = r.p
        for e in p.exports:
            if lazy: e._src = d
            else: e.data = d[e.offset:e.offset + e.size]
        # depends map: one int array per export
        if p.depends_offset:
            r.p = p.depends_offset
            p.depends = [[r.i32() for _ in range(r.i32())] for _ in range(ec)]
        p.raw = d
        return p

    # ---- writing
    def save(self, path=None, keep_thumbs=False):
        """Writes the package. Depends map is empty arrays, no thumbnails, no import/export guids."""
        for e in self.exports:                      # make sure every name used is in the table first
            self.name_ref(e.name)
        for im in self.imports:
            for s in (im.class_package, im.class_name, im.name): self.name_ref(s)
        w = W(self)
        w.u32(TAG).u16(self.ver).u16(self.lic)
        at_header = w.tell(); w.i32(0)
        w.fstr(self.folder); w.u32(self.flags)
        at = w.tell()
        for _ in range(6): w.i32(0)          # name/export/import count+offset
        at_dep = w.tell(); w.i32(0)
        w.i32(0); w.i32(0); w.i32(0)          # import/export guids
        at_thumb = w.tell(); w.i32(0)
        w.raw(self.guid)
        w.i32(1); at_gen = w.tell(); w.i32(len(self.exports)).i32(len(self.names)).i32(len(self.exports))
        w.i32(self.engine_ver).i32(self.cooker_ver)
        w.u32(0).i32(0)                       # no compression, no chunks
        w.u32(self.package_source)
        w.i32(len(self.additional))
        for s in self.additional: w.fstr(s)
        # names
        name_off = w.tell()
        for s, f in self.names: w.fstr(s); w.u64(f)
        imp_off = w.tell()
        for im in self.imports:
            w.name(im.class_package).name(im.class_name).i32(im.outer).name(im.name)
        exp_off = w.tell(); exp_pos = []
        for e in self.exports:
            w.i32(e.class_index).i32(e.super_index).i32(e.outer).name(e.name).i32(e.archetype)
            w.u32(e.flags_hi).u32(e.flags)
            exp_pos.append(w.tell()); w.i32(0).i32(0)
            w.u32(e.export_flags)
            w.i32(len(e.net_object_count))
            for n in e.net_object_count: w.i32(n)
            w.raw(e.guid).u32(e.package_flags)
        dep_off = w.tell()
        for e in self.exports: w.i32(0)
        header_size = w.tell()
        for e, pos in zip(self.exports, exp_pos):
            data = e.data
            if callable(data): data = data(w.tell())   # data that has to know its own file offset
            w.patch_i32(pos, len(data)); w.patch_i32(pos + 4, w.tell()); w.raw(data)
        w.patch_i32(at_header, header_size)
        for i, v in enumerate((len(self.names), name_off, len(self.exports), exp_off, len(self.imports), imp_off)):
            w.patch_i32(at + 4 * i, v)
        w.patch_i32(at_dep, dep_off)
        w.patch_i32(at_gen, len(self.exports)); w.patch_i32(at_gen + 4, len(self.names))
        if path: open(path, 'wb').write(w.b)
        return bytes(w.b)


# ---------------------------------------------------------------- tagged properties

class Prop:
    def __init__(self, name, type, value, index=0, struct=None, enum=None, size=None):
        self.name = name; self.type = type; self.value = value; self.index = index
        self.struct = struct; self.enum = enum; self.size = size
    def __repr__(self):
        s = '%s%s %s' % (self.name, '[%d]' % self.index if self.index else '', self.type)
        if self.struct: s += '(%s)' % self.struct
        v = self.value
        if isinstance(v, (bytes, bytearray)): v = v.hex() if len(v) <= 48 else v[:48].hex() + '...(%d)' % len(v)
        return s + ' = ' + str(v)


def read_props(r):
    """Tagged properties up to 'None'. Values: ints/floats/names decoded, structs and arrays kept as raw bytes."""
    props = []
    while True:
        n = r.name()
        if n == 'None': return props
        t = r.name(); size = r.i32(); idx = r.i32()
        st = en = None
        if t == 'StructProperty': st = r.name()
        elif t == 'BoolProperty':
            props.append(Prop(n, t, r.u8(), idx)); continue
        elif t == 'ByteProperty': en = r.name()
        start = r.p
        if t == 'IntProperty': v = r.i32()
        elif t == 'FloatProperty': v = r.f32()
        elif t in ('ObjectProperty', 'ComponentProperty', 'ClassProperty', 'InterfaceProperty'):
            v = r.i32(); v = ('obj', v, r.pkg.obj_name(v) if r.pkg else v)
        elif t == 'NameProperty': v = r.name()
        elif t == 'StrProperty': v = r.fstr()
        elif t == 'ByteProperty' and size == 8: v = r.name()
        elif t == 'ByteProperty' and size == 1: v = r.u8()
        else: v = r.take(size)
        r.p = start + size
        props.append(Prop(n, t, v, idx, st, en, size))


def write_props(w, props):
    """Writes Prop list then None. Struct/array values must be bytes; Prop.value may also be a callable(w)."""
    for p in props:
        w.name(p.name).name(p.type)
        if p.type == 'BoolProperty':
            w.i32(0).i32(p.index).u8(1 if p.value else 0); continue
        body = W(w.pkg)
        t, v = p.type, p.value
        if callable(v): v(body)
        elif t == 'IntProperty': body.i32(v)
        elif t == 'FloatProperty': body.f32(v)
        elif t in ('ObjectProperty', 'ComponentProperty', 'ClassProperty', 'InterfaceProperty'):
            body.i32(v[1] if isinstance(v, tuple) else v)
        elif t == 'NameProperty': body.name(v)
        elif t == 'StrProperty': body.fstr(v)
        elif t == 'ByteProperty': (body.name(v) if isinstance(v, str) else body.u8(v))
        else: body.raw(v)
        w.i32(len(body.b)).i32(p.index)
        if t == 'StructProperty': w.name(p.struct)
        elif t == 'ByteProperty': w.name(p.enum or 'None')
        w.raw(body.b)
    w.name('None')


def dump(path, which=None):
    p = Package.load(path)
    if which is None:
        print('ver %d/%d engine %d cooker %d flags %08X folder %r names %d imports %d exports %d header %d'
              % (p.ver, p.lic, p.engine_ver, p.cooker_ver, p.flags, p.folder, len(p.names), len(p.imports),
                 len(p.exports), p.header_size))
        print('summary end', p.summary_end, 'depends', p.depends_offset, 'ieguids', p.ie_guids_offset,
              p.import_guids, p.export_guids, 'thumbs', p.thumb_offset, 'additional', p.additional,
              'gens', p.generations, 'source %08X' % p.package_source)
        for i, im in enumerate(p.imports): print('I%-4d' % (-i - 1), im, p.obj_name(-i - 1))
        for i, e in enumerate(p.exports):
            print('E%-4d %-22s %-40s outer=%-4d arch=%-4d super=%d flags=%08X_%08X ef=%X size=%d net=%s pf=%X'
                  % (i + 1, p.class_of(e), e.name, e.outer, e.archetype, e.super_index, e.flags_hi, e.flags,
                     e.export_flags, e.size, e.net_object_count, e.package_flags))
        return p
    i = p.find_export(which); e = p.exports[i]
    print('E%d %s %s size %d' % (i + 1, p.class_of(e), p.obj_name(i + 1), e.size))
    r = R(e.data, 0, p)
    if e.flags & 0x02000000 or True:
        pass
    print('NetIndex', r.i32())
    for pr in read_props(r): print('  ', pr)
    print('native data from', r.p, 'of', len(e.data))
    return p


if __name__ == '__main__':
    dump(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)


def try_props(pkg, data):
    """Parses bytes as tagged properties; returns (props, end) or None"""
    try:
        r = R(data, 0, pkg)
        props = read_props(r)
        return props, r.p
    except Exception:
        return None


def pretty(pkg, props, indent='  '):
    """Prints props, decoding nested structs and arrays of structs/objects where they parse"""
    for p in props:
        v = p.value
        if isinstance(v, (bytes, bytearray)) and p.type == 'StructProperty':
            t = try_props(pkg, v)
            if t and t[1] == len(v):
                print(indent + '%s%s (%s):' % (p.name, '[%d]' % p.index if p.index else '', p.struct)); pretty(pkg, t[0], indent + '    ')
                continue
            vals = struct.unpack('<%df' % (len(v) // 4), v[:len(v) // 4 * 4]) if len(v) % 4 == 0 and len(v) <= 64 else None
            print(indent + '%s%s (%s) native = %s' % (p.name, '[%d]' % p.index if p.index else '', p.struct, [round(x, 4) for x in vals] if vals else v.hex()))
            continue
        if isinstance(v, (bytes, bytearray)) and p.type == 'ArrayProperty' and len(v) >= 4:
            n = struct.unpack_from('<i', v)[0]; rest = v[4:]
            # array of tagged structs?
            r = R(rest, 0, pkg); elems = []
            try:
                for _ in range(n): elems.append(read_props(r))
                ok = r.p == len(rest) and n > 0
            except Exception:
                ok = False
            if ok:
                print(indent + '%s: array of %d structs' % (p.name, n))
                for i, e in enumerate(elems):
                    print(indent + '  [%d]' % i); pretty(pkg, e, indent + '      ')
                continue
            if n * 4 == len(rest):
                ints = struct.unpack('<%di' % n, rest)
                print(indent + '%s: [%d] %s' % (p.name, n, [pkg.obj_name(x) if 0 < abs(x) <= max(len(pkg.exports), len(pkg.imports)) else x for x in ints][:40]))
                continue
            if n * 8 == len(rest):
                r = R(rest, 0, pkg)
                print(indent + '%s: [%d] names %s' % (p.name, n, [r.name() for _ in range(n)][:40])); continue
        print(indent + repr(p))


def show(path, which):
    pkg = Package.load(path)
    i = pkg.find_export(which); e = pkg.exports[i]
    print('E%d %s %s size %d' % (i + 1, pkg.class_of(e), pkg.obj_name(i + 1), e.size))
    r = R(e.data, 0, pkg); print('  NetIndex', r.i32())
    pretty(pkg, read_props(r))
    print('  native data from', r.p, 'of', len(e.data), ':', e.data[r.p:r.p + 64].hex())
