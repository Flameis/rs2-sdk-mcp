# Reads ActorX PSK/PSKX files (as exported by umodel)
import struct


class Psk:
    def __init__(self, path):
        self.points = []; self.wedges = []; self.faces = []; self.materials = []; self.bones = []; self.weights = []
        self.normals = []; self.extra_uvs = []
        d = open(path, 'rb').read(); p = 0
        while p < len(d):
            cid = d[p:p + 20].split(b'\0')[0].decode('latin1'); flags, size, count = struct.unpack_from('<3i', d, p + 20); p += 32
            body = d[p:p + size * count]; p += size * count
            if cid == 'PNTS0000':
                self.points = [struct.unpack_from('<3f', body, i * 12) for i in range(count)]
            elif cid == 'VTXW0000':
                for i in range(count):
                    if size == 16:
                        pi, u, v, mat = struct.unpack_from('<IffB', body, i * 16); pi &= 0xFFFF if len(self.points) <= 65536 else 0xFFFFFFFF
                    else:
                        pi, u, v, mat = struct.unpack_from('<IffB', body, i * size)
                    self.wedges.append((pi, u, v, mat))
            elif cid in ('FACE0000', 'FACE3200'):
                fmt = '<3HBBI' if cid == 'FACE0000' else '<3IBBI'
                self.faces = [struct.unpack_from(fmt, body, i * size)[:4] for i in range(count)]
            elif cid == 'MATT0000':
                self.materials = [body[i * size:i * size + 64].split(b'\0')[0].decode('latin1') for i in range(count)]
            elif cid == 'REFSKELT':
                for i in range(count):
                    b = body[i * size:(i + 1) * size]
                    name = b[:64].split(b'\0')[0].decode('latin1')
                    fl, nch, par = struct.unpack_from('<3i', b, 64)
                    q = struct.unpack_from('<4f', b, 76); pos = struct.unpack_from('<3f', b, 92)
                    self.bones.append({'name': name, 'parent': par, 'children': nch, 'quat': q, 'pos': pos})
            elif cid == 'RAWWEIGHTS':
                self.weights = [struct.unpack_from('<fii', body, i * 12) for i in range(count)]
            elif cid == 'VTXNORMS':
                self.normals = [struct.unpack_from('<3f', body, i * 12) for i in range(count)]
            elif cid.startswith('EXTRAUVS'):
                self.extra_uvs.append([struct.unpack_from('<2f', body, i * 8) for i in range(count)])

    def bounds(self):
        xs = list(zip(*self.points))
        return [round(min(a), 1) for a in xs], [round(max(a), 1) for a in xs]
