# AnimSet package writer and PSA reader.
#
# A PSA in ActorX convention (umodel's export, the Blender PSK/PSA add-on) has Y mirrored against the engine:
# position (x, -y, z), rotation (x, -y, z, -w). read_psa applies that flip, so keys come out in engine axes.
import os, random, struct
from .upk import Package, Import, Export, W, Prop, write_props

FLAGS_ASSET = 0x000F0004
FLAGS_GROUP = 0x00070004
FLAGS_SUBOBJ = 0x00070000


def P(name, type, value, index=0, struct=None, enum=None):
    return Prop(name, type, value, index, struct, enum)


def array_of_ints(vals):
    return struct.pack('<i', len(vals)) + b''.join(struct.pack('<i', v) for v in vals)


class Builder:
    def __init__(self, name):
        self.name = name
        self.pkg = Package()
        self.pkg.flags = 0x00000001
        rnd = random.Random(name)
        self.pkg.guid = bytes(rnd.getrandbits(8) for _ in range(16))
        self.pkg.package_source = rnd.getrandbits(32)
        self.pkg.names = []
        for n in ('None', 'Core', 'Engine', 'Package', 'Class'): self.pkg.name_ref(n)
        self._imports = {}

    def imp(self, path, cls='Package', cls_pkg='Core'):
        key = (path.lower(), cls.lower())
        if key in self._imports: return self._imports[key]
        parts = path.split('.')
        outer = 0
        if len(parts) > 1:
            outer = self.imp('.'.join(parts[:-1]), 'Package', 'Core')
        self.pkg.imports.append(Import(cls_pkg, cls, outer, parts[-1]))
        idx = -len(self.pkg.imports)
        self._imports[key] = idx
        return idx

    def cls(self, path):
        return self.imp(path, 'Class', 'Core')

    def export(self, cls_path, name, outer=0, flags=FLAGS_ASSET):
        e = Export()
        e.class_index = self.cls(cls_path) if cls_path else 0
        e.outer = outer; e.name = name; e.flags_hi = 0; e.flags = flags
        self.pkg.exports.append(e)
        return len(self.pkg.exports)

    def group(self, name):
        i = self.export('Core.Package', name, 0, FLAGS_GROUP)
        self.set_props(i, [])
        return i

    def set_props(self, idx, props, native=b''):
        w = W(self.pkg); w.i32(idx - 1); write_props(w, props); w.raw(native)
        self.pkg.exports[idx - 1].data = bytes(w.b)

    def save(self, path):
        d = os.path.dirname(path)
        if d: os.makedirs(d, exist_ok=True)
        return len(self.pkg.save(path))


def quat_float96(q):
    x, y, z, w = q
    if w < 0: x, y, z = -x, -y, -z
    return struct.pack('<3f', x, y, z)


def anim_set(b, name, group, track_bones, sequences, preview_mesh=None):
    """sequences: [{name, length (s), frames, tracks: {bone: (pos keys, rot keys)}, ref: {bone: pos}}]"""
    aset = b.export('Engine.AnimSet', name, group, FLAGS_ASSET)
    seq_ids = []
    for si, sq in enumerate(sequences):
        s = b.export('Engine.AnimSequence', 'AnimSequence_%d' % si, aset, FLAGS_SUBOBJ)
        stream = bytearray(); offsets = []
        for bone in track_bones:
            pos, rots = sq['tracks'][bone] if bone in sq['tracks'] else ([sq['ref'][bone]], [(0.0, 0.0, 0.0, 1.0)])
            offsets += [len(stream), len(pos)]
            for p in pos: stream += struct.pack('<3f', *p)
            while len(stream) % 4: stream += b'U'
            offsets += [len(stream), len(rots)]
            for q in rots: stream += quat_float96(q)
            while len(stream) % 4: stream += b'U'
        props = [P('SequenceName', 'NameProperty', sq['name']),
                 P('SequenceLength', 'FloatProperty', float(sq['length'])),
                 P('NumFrames', 'IntProperty', int(sq['frames'])),
                 P('RotationCompressionFormat', 'ByteProperty', 'ACF_Float96NoW', enum='AnimationCompressionFormat'),
                 P('CompressedTrackOffsets', 'ArrayProperty', array_of_ints(offsets))]
        if sq.get('no_loop_interp', True): props.append(P('bNoLoopingInterpolation', 'BoolProperty', 1))
        b.set_props(s, props, native=struct.pack('<i', 0) + struct.pack('<i', len(stream)) + bytes(stream))
        seq_ids.append(s)
    props = [P('bAnimRotationOnly', 'BoolProperty', 0),
             P('TrackBoneNames', 'ArrayProperty', lambda w: (w.i32(len(track_bones)), [w.name(n) for n in track_bones])),
             P('Sequences', 'ArrayProperty', array_of_ints(seq_ids))]
    if preview_mesh: props.append(P('PreviewSkelMeshName', 'NameProperty', preview_mesh))
    b.set_props(aset, props)
    return aset


def read_psa(path):
    """-> (bone names, {sequence: {'frames': n, 'rate': fps, 'keys': [[(pos, quat) per bone] per frame]}}) in engine axes"""
    d = open(path, 'rb').read(); p = 0; ch = {}
    while p < len(d):
        cid = d[p:p + 20].split(b'\0')[0].decode('latin1'); _, size, cnt = struct.unpack_from('<3i', d, p + 20); p += 32
        ch[cid] = (d[p:p + size * cnt], size, cnt); p += size * cnt
    b, size, cnt = ch['BONENAMES']
    bones = [b[i * size:i * size + 64].split(b'\0')[0].decode('latin1').strip() for i in range(cnt)]
    info, size, cnt = ch['ANIMINFO']
    keys, ksize, _ = ch['ANIMKEYS']
    seqs = {}
    for i in range(cnt):
        r = info[i * size:(i + 1) * size]
        name = r[:64].split(b'\0')[0].decode('latin1')
        nb = struct.unpack_from('<i', r, 128)[0]
        track_time, rate = struct.unpack_from('<2f', r, 148)
        first, nframes = struct.unpack_from('<2i', r, 160)
        frames = []
        for f in range(nframes):
            row = []
            for bi in range(nb):
                o = ((first + f) * nb + bi) * ksize
                x, y, z, qx, qy, qz, qw = struct.unpack_from('<7f', keys, o)
                row.append(((x, -y, z), (qx, -qy, qz, -qw)))
            frames.append(row)
        seqs[name] = {'frames': nframes, 'rate': rate, 'track_time': track_time, 'keys': frames}
    return bones, seqs


def sequence(name, bones, frames, length):
    tracks = {}
    for bi, bn in enumerate(bones):
        tracks[bn] = ([fr[bi][0] for fr in frames], [fr[bi][1] for fr in frames])
    return {'name': name, 'length': length, 'frames': len(frames), 'tracks': tracks, 'ref': {}, 'no_loop_interp': False}


def psa_to_package(psa_path, out_path, set_name, group='Anim', only=None, preview_mesh=None):
    """Writes a package holding one AnimSet with every sequence of a PSA (or those named in `only`)."""
    bones, seqs = read_psa(psa_path)
    names = [n for n in seqs if not only or n in only]
    if not names: raise ValueError('no matching sequences in %s (has: %s)' % (psa_path, ', '.join(seqs)))
    pkg_name = os.path.splitext(os.path.basename(out_path))[0]
    b = Builder(pkg_name)
    g = b.group(group) if group else 0
    out = []
    for n in names:
        s = seqs[n]
        # same rule as UE3's PSA import: SequenceLength = TrackTime / AnimRate
        tt = s['track_time'] or s['frames']
        length = tt / s['rate'] if s['rate'] else tt / 30.0
        out.append(sequence(n, bones, s['keys'], length))
    anim_set(b, set_name, g, bones, out, preview_mesh)
    size = b.save(out_path)
    return {'package': pkg_name, 'file': out_path, 'bytes': size, 'anim_set': '%s.%s%s' % (pkg_name, group + '.' if group else '', set_name),
            'bones': len(bones), 'sequences': [{'name': n, 'frames': seqs[n]['frames'], 'rate': seqs[n]['rate']} for n in names]}
