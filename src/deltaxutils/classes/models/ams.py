"""`.ams` 模型(CAniGroup / CPieceGroup / CStaticPiece)。

`.ams` 主数据是连续的 piece:
  u16 ?(通常 0)
  u16 vertexCount
  u8  vertices[vertexCount * stride]
  u32 indexCount
  u16/u32 indices[]   (vertexCount > 255 ? u16 : u8)
"""

import functools
import os
import struct

from ..common import CommonFileHead
from .ans import parse_ans_bind, parse_ans_skeleton
from .common import _decode_vertices, _piece_candidates


def parse_ams_extra(extra, version):
    """解析 .ams 的 extra(index data),返回每个 piece 的包围盒与材质表。

    ``CPieceGroup::OnReadIndexData`` + ``CPiece::ReadIndexData`` 的顺序::

        u16 pieceClassCount
        per class:  u32 nameLen, utf16 name, u16 pieceCount
            per piece:  u8 type
                        [ver > 0x2715] f32 f16, f32 err, u8 bits, u8 profile
                        f32x3 v44, f32x3 v56      // = size(extent), center
                        [ver > 0x2711] f32x3, f32x3   // 与上二者相同
                        [ver > 0x2712] u8 matCount, per mat: u16 tag, u8 subs, per sub: u8 n, u16[n]

    顶点量化范围就是这块盒:``pos = q*0.25 + (center - size*0.5)``。
    """
    p = 0
    out = []

    def u8():
        nonlocal p
        v = extra[p]
        p += 1
        return v

    def u16():
        nonlocal p
        v = struct.unpack_from("<H", extra, p)[0]
        p += 2
        return v

    def u32():
        nonlocal p
        v = struct.unpack_from("<I", extra, p)[0]
        p += 4
        return v

    def f32():
        nonlocal p
        v = struct.unpack_from("<f", extra, p)[0]
        p += 4
        return v

    def v3():
        return (f32(), f32(), f32())

    ncls = u16()
    for _ in range(ncls):
        nl = u32()
        p += 2 * nl
        npiece = u16()
        for _ in range(npiece):
            rec = {}
            if version > 0x2715:
                rec["type"] = u8()
                rec["f16"] = f32()
                rec["err"] = f32()
                rec["bits"] = u8()
                if version != 10006:
                    rec["profile"] = u8()
            size = v3()
            center = v3()
            if version > 0x2711:
                v3()
                v3()
            mats = []
            if version > 0x2712:
                for _ in range(u8()):
                    tag = u16()
                    for _ in range(u8()):
                        cnt = u8() if version > 0x2713 else 1
                        mats.append((tag, [u16() for _ in range(cnt)]))
            rec["size"] = size
            rec["center"] = center
            rec["offset"] = tuple(center[i] - size[i] * 0.5 for i in range(3))
            rec["mats"] = mats
            out.append(rec)
    return out


def _legacy_vertex_size(bits, scale):
    """Gamma::GetVertexSize (GammaGraphic/VertexDecompress.h)。"""
    if bits < 1024 and scale <= 1.02:
        return 8
    if bits < 4096 and scale <= 2.04:
        return 9
    if bits < 4096 and scale < 32.700001:
        return 10
    if bits < 0x4000 and scale < 32.700001:
        return 11
    return 12


def _parse_legacy_pieces(main, version, metas):
    """0x2712..0x2714 的 piece 主数据。

    `CPiece::ReadMainData` (GammaGraphic):
      u8   flags        (flags & 7) == 1 -> 后有 8B/顶点蒙皮
      u32  ?            (实测 0)
      f32  scale
      [f32 ?]           version < 0x2712 才有
      u16  ?            (通常 0)
      u16  vertexCount
      u8[vertexCount * stride]
      [u8[vertexCount * 8]]   蒙皮
      u32  indexCount
      u8/u16 indices[]  (vertexCount > 255 -> u16)
    顶点 stride 由包围盒 bits 与 scale 决定, 不再扫描猜测。
    """
    pos = 0
    out = []
    for mi in range(len(metas)):
        if pos + 13 > len(main):
            return None
        flags = main[pos]
        scale = struct.unpack_from("<f", main, pos + 5)[0]
        hdr = 13
        if version < 0x2712:
            hdr += 4
        if pos + hdr > len(main):
            return None
        f21, vcount = struct.unpack_from("<HH", main, pos + hdr - 4)
        if vcount == 0:
            return None
        size = metas[mi]["size"]
        bits = int(max(abs(x) for x in size) * 4.0 + 0.5)
        packed = _legacy_vertex_size(bits, scale)
        # 0x2711 的样本(role/_hash/f8134a80.ams)flags bit0 并不是蒙皮位;
        # 仅 0x2712+ 才按 (flags & 7) == 1 追加 8B 蒙皮。
        skin = 8 if (version >= 0x2712 and (flags & 7) == 1) else 0
        vstart = pos + hdr
        ip = vstart + vcount * (packed + skin)
        if ip + 4 > len(main):
            return None
        ic = struct.unpack_from("<I", main, ip)[0]
        isz = 2 if vcount > 0xFF else 1
        end = ip + 4 + ic * isz
        if ic == 0 or end > len(main):
            return None
        fmt = "<H" if isz == 2 else "<B"
        for k in range(0, ic, max(1, ic // 32)):
            if struct.unpack_from(fmt, main, ip + 4 + k * isz)[0] >= vcount:
                return None
        try:
            p, n, uv = _decode_vertices(main, vcount, packed, vstart)
        except Exception:
            return None
        out.append((2.0, packed, skin, vcount, ic, ip + 4, end, p, n, uv))
        pos = end
    return out if pos == len(main) else None


def parse_ams(path, ani_root=None, skin_variant=0):
    data = open(path, "rb").read()
    head, off = CommonFileHead.parse(data, 0)
    main = data[off + head.extra_size:]
    if len(main) < 8:
        return None

    try:
        _extra = data[off:off + head.extra_size]
        _metas = parse_ams_extra(_extra, head.version)
    except Exception:
        _metas = []

    @functools.cache
    def best(pos, depth=0):
        if pos == len(main):
            return (0.0, ())
        expect = _metas[depth] if depth < len(_metas) else None
        cands = _piece_candidates(main, pos, expect)
        bestres = None
        for c in sorted(cands, key=lambda x: x[0], reverse=True):
            rest = best(c[6], depth + 1)
            if rest is None:
                continue
            total = c[0] + rest[0]
            if bestres is None or total > bestres[0]:
                bestres = (total, (c,) + rest[1])
        return bestres

    if _metas and head.version < 0x2715:
        legacy = _parse_legacy_pieces(main, head.version, _metas)
        if not legacy:
            return None
        pieces = legacy
    else:
        res = best(0)
        if res is None or res[0] < 1.5:
            return None
        pieces = res[1]
    name = os.path.splitext(os.path.basename(path))[0]
    skeleton = None
    ans_path = None
    if ani_root:
        ap = os.path.join(ani_root, name + ".ans")
        if not os.path.exists(ap):
            # 共享骨架回退:
            #   p_*_a 变体 -> bind.ans(28 骨人形)
            #   box02/03 -> box01.ans(箱子共享 9 骨)
            cands = []
            if name.endswith("_a"):
                cands.append("bind.ans")
            if name.startswith("box"):
                cands.append("box01.ans")
            for cn in cands:
                cp = os.path.join(ani_root, cn)
                if os.path.exists(cp):
                    ap = cp
                    break
        if os.path.exists(ap):
            ans_path = ap
            recs, parent = parse_ans_skeleton(ap)
            try:
                bind = parse_ans_bind(ap)
            except Exception:
                bind = None
            skeleton = {"names": [r["name"] for r in recs], "parents": parent,
                        "bind": bind, "path": ap}

    positions, normals, uvs, indices = [], [], [], []
    piece_list = []
    base = 0
    try:
        extra_bytes = data[off:off + head.extra_size]
        piece_meta = parse_ams_extra(extra_bytes, head.version)
        if len(piece_meta) != len(pieces):
            piece_meta = None
    except Exception:
        piece_meta = None
    for pi_piece, (_sc, packed, skin, vcount, ic, ip, end, p, n, uv) in enumerate(pieces):
        isz = 2 if vcount > 0xFF else 1
        fmt = "<H" if isz == 2 else "<B"
        idx = [struct.unpack_from(fmt, main, ip + i * isz)[0] for i in range(ic)]
        off_v = (0.0, 0.0, 0.0)
        tex_variants = [0]
        if piece_meta:
            off_v = piece_meta[pi_piece]["offset"]
            p = [(x + off_v[0], y + off_v[1], z + off_v[2]) for (x, y, z) in p]
            tv = [m[1][0] for m in piece_meta[pi_piece]["mats"] if m[1]]
            if tv:
                tex_variants = tv
        tex_index = tex_variants[skin_variant] if skin_variant < len(tex_variants) else tex_variants[0]
        rec = {"packed": packed, "skin": skin, "vcount": vcount,
               "positions": p, "normals": n, "uvs": uv, "indices": idx,
               "offset": off_v, "tex_index": tex_index,
               "tex_variants": tex_variants}
        if skin and skeleton:
            sbase = ip - 4 - vcount * skin
            jj, jw = [], []
            for i in range(vcount):
                w = struct.unpack_from("<I", main, sbase + 8 * i)[0]
                ix = struct.unpack_from("<I", main, sbase + 8 * i + 4)[0]
                jw.append([(w >> (8 * k)) & 0xFF for k in range(4)])
                jj.append([(ix >> (8 * k)) & 0xFF for k in range(4)])
            rec["joints"] = jj
            rec["weights"] = jw
        piece_list.append(rec)
        positions += p
        normals += n
        uvs += uv
        indices += [base + x for x in idx]
        base += vcount

    deps = {t.rstrip(b"\x00").decode("latin1"): list(ns) for t, ns in head.deps}
    first = pieces[0]
    return {"name": name, "deps": deps, "packed": first[1], "skin": first[2],
            "pieces": piece_list, "positions": positions, "normals": normals,
            "uvs": uvs, "indices": indices, "version": head.version,
            "skeleton": skeleton, "ans_path": ans_path}
