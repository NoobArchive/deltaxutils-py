"""`.ams` 的打包顶点与法线解码。

格式来源 libShellClient.so:
  * CTinyVertex<10,11,1> / TTinyNormal<12> / TBitSet<64>::GetBit
"""

import math
import struct

VARIANTS = {
    # packed bytes -> (pos_start, bits_x, bits_y, normal_bit, uv_u_bit, uv_u_bits, uv_v_bit, uv_v_bits)
    8:  (0, 10, 10, 30, 42, 11, 53, 11),
    9:  (0, 12, 12, 36, 48, 12, 60, 12),
    10: (0, 12, 12, 36, 48, 16, 64, 16),
    11: (0, 14, 14, 42, 54, 16, 70, 16),
    12: (0, 16, 16, 48, 60, 16, 76, 16),
}


def _getbit(buf, pos, n):
    byte = pos >> 3
    shift = pos & 7
    need = (shift + n + 7) // 8
    v = int.from_bytes(buf[byte:byte + need], "little")
    return (v >> shift) & ((1 << n) - 1)


def tiny_normal12(n12):
    v2 = n12 & 0x3FF
    s1 = n12 & 0x400
    s2 = n12 & 0x800
    if v2 == 0:
        return (0.0, -1.0 if s1 else 1.0, 0.0)
    m = int(math.sqrt(v2))
    a = m * 0.050671
    b = (v2 - m * m) * 3.1416 / (2 * m) if m else 0.0
    sa, ca = math.sin(a), math.cos(a)
    sb, cb = math.sin(b), math.cos(b)
    x = sa * sb
    y = ca
    z = sa * cb
    if s2:
        x = -x
    if s1:
        y = -y
    return (x, y, z)


def _decode_vertices(main, vcount, packed, start=4):
    st, bx, by, nbit, ub, unb, vb, vnb = VARIANTS[packed]
    pos, nor, uv = [], [], []
    for i in range(vcount):
        b = main[start + i * packed:start + i * packed + packed]
        pos.append((_getbit(b, st, bx) * 0.25,
                    _getbit(b, st + bx, by) * 0.25,
                    _getbit(b, st + bx + by, bx) * 0.25))
        nor.append(tiny_normal12(_getbit(b, nbit, 12)))
        uv.append((_getbit(b, ub, unb) * 0.0005,
                   _getbit(b, vb, vnb) * 0.0005))
    return pos, nor, uv


def _piece_candidates(main, pos, expect=None):
    """在 pos 处尝试解析一个 piece,返回所有合法候选。

    `expect` 是该 piece 的包围盒信息(来自 .ams extra 的 size):
    有些特效模型 UV 大量超出 [0,1](平铺),仅靠 UV 校验会误杀,
    此时改用「解出的位置范围 ≈ 0..size」作为判据。
    """
    if pos + 4 > len(main) or main[pos:pos + 2] != b"\x00\x00":
        return []
    vcount = struct.unpack_from("<H", main, pos + 2)[0]
    if vcount == 0:
        return []
    isz = 2 if vcount > 0xFF else 1
    out = []
    for packed in VARIANTS:
        for skin in (8, 0):
            vp = pos + 4 + vcount * packed + vcount * skin
            if vp + 4 > len(main):
                continue
            ic = struct.unpack_from("<I", main, vp)[0]
            if ic == 0:
                continue
            end = vp + 4 + ic * isz
            if end > len(main):
                continue
            try:
                p, n, uv = _decode_vertices(main[pos:], vcount, packed)
            except Exception:
                continue
            # piece 的 bits 字段 = 顶点缩放指数:pos /= 2^bits(实测 bits=4 时 953/16≈59.6)
            bits = (expect or {}).get("bits", 0) or 0
            if bits > 0:
                f = 1.0 / float(1 << min(bits, 20))
                p = [(x * f, y * f, z * f) for (x, y, z) in p]
            uv_ok = sum(1 for u, v in uv if 0 <= u <= 1.02 and 0 <= v <= 1.02) / vcount
            no_ok = sum(1 for x in n
                        if abs(math.sqrt(x[0]**2 + x[1]**2 + x[2]**2) - 1) < 0.02) / vcount
            bbox_ok = False
            if expect:
                size = expect.get("size") or (0, 0, 0)
                tol = [max(1.0, 0.02 * abs(s)) for s in size]
                bbox_ok = True
                for k in range(3):
                    lo = min(q[k] for q in p)
                    hi = max(q[k] for q in p)
                    if abs(lo) > tol[k] or abs(hi - size[k]) > tol[k]:
                        bbox_ok = False
                        break
            if not (bbox_ok or (uv_ok >= 0.9 and no_ok >= 0.9)):
                continue
            score = uv_ok + no_ok
            if bbox_ok:
                score = max(score, 2.0)
            out.append((score, packed, skin, vcount, ic, vp + 4, end, p, n, uv))
    return out


def tiny_normal32(n):
    v = n & 0x3FFFFFFF
    s1 = n & 0x40000000
    s2 = n & 0x80000000
    if v == 0:
        return (0.0, -1.0 if s1 else 1.0, 0.0)
    m = int(math.sqrt(v))
    a = m * 0.000047938
    b = (v - m * m) * 3.1416 / (2 * m) if m else 0.0
    sa, ca = math.sin(a), math.cos(a)
    sb, cb = math.sin(b), math.cos(b)
    x = sa * sb
    y = ca
    z = sa * cb
    if s2:
        x = -x
    if s1:
        y = -y
    return (x, y, z)


def _read_ustr(b, p):
    n = struct.unpack_from("<I", b, p)[0]
    p += 4
    return b[p:p + 2 * n].decode("utf-16-le", "replace"), p + 2 * n
