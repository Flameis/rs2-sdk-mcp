"""File conversions for imports the editor's factories do not take directly."""


def obj_to_ase(src, dst):
    """Wavefront OBJ -> 3ds Max ASCII (ASE), the static mesh format StaticMeshFactory reads. Polygons are fanned
    into triangles; each `usemtl` becomes a sub-material (material slot). Returns (vertices, triangles, materials)."""
    V, T, F, mats, cur = [], [], [], [], 0
    for line in open(src, encoding='utf-8', errors='replace'):
        p = line.split()
        if not p: continue
        if p[0] == 'v': V.append(tuple(float(x) for x in p[1:4]))
        elif p[0] == 'vt': T.append((float(p[1]), float(p[2]) if len(p) > 2 else 0.0))
        elif p[0] == 'usemtl':
            if p[1] not in mats: mats.append(p[1])
            cur = mats.index(p[1])
        elif p[0] == 'f':
            idx = [x.split('/') for x in p[1:]]
            def ix(s, n): i = int(s); return i - 1 if i > 0 else n + i
            vs = [ix(i[0], len(V)) for i in idx]
            ts = [ix(i[1], len(T)) if len(i) > 1 and i[1] else 0 for i in idx]
            for k in range(1, len(vs) - 1): F.append(((vs[0], vs[k], vs[k + 1]), (ts[0], ts[k], ts[k + 1]), cur))
    if not V or not F: raise ValueError('no geometry in %s' % src)
    if not T: T = [(0.0, 0.0)]
    if not mats: mats = ['Material0']
    o = ['*3DSMAX_ASCIIEXPORT\t200', '*MATERIAL_LIST {', '\t*MATERIAL_COUNT 1', '\t*MATERIAL 0 {', '\t\t*MATERIAL_NAME "Multi"',
         '\t\t*NUMSUBMTLS %d' % len(mats)]
    for i, m in enumerate(mats): o += ['\t\t*SUBMATERIAL %d {' % i, '\t\t\t*MATERIAL_NAME "%s"' % m, '\t\t}']
    o += ['\t}', '}', '*GEOMOBJECT {', '\t*NODE_NAME "Mesh"', '\t*MESH {', '\t\t*TIMEVALUE 0',
          '\t\t*MESH_NUMVERTEX %d' % len(V), '\t\t*MESH_NUMFACES %d' % len(F), '\t\t*MESH_VERTEX_LIST {']
    o += ['\t\t\t*MESH_VERTEX %d\t%.6f\t%.6f\t%.6f' % (i, *v) for i, v in enumerate(V)]
    o += ['\t\t}', '\t\t*MESH_FACE_LIST {']
    o += ['\t\t\t*MESH_FACE %d: A: %d B: %d C: %d AB: 1 BC: 1 CA: 1 *MESH_SMOOTHING 1 *MESH_MTLID %d'
          % (i, f[0][0], f[0][1], f[0][2], f[2]) for i, f in enumerate(F)]
    o += ['\t\t}', '\t\t*MESH_NUMTVERTEX %d' % len(T), '\t\t*MESH_TVERTLIST {']
    o += ['\t\t\t*MESH_TVERT %d\t%.6f\t%.6f\t0.000000' % (i, *t) for i, t in enumerate(T)]
    o += ['\t\t}', '\t\t*MESH_NUMTVFACES %d' % len(F), '\t\t*MESH_TFACELIST {']
    o += ['\t\t\t*MESH_TFACE %d\t%d\t%d\t%d' % (i, *f[1]) for i, f in enumerate(F)]
    o += ['\t\t}', '\t}', '\t*MATERIAL_REF 0', '}']
    open(dst, 'w', encoding='ascii', errors='replace').write('\n'.join(o) + '\n')
    return len(V), len(F), mats
