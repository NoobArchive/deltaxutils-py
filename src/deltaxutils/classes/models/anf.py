"""`.anf` 动画 clip(关键帧旋转/平移/缩放)与四元数工具。

`.anf` 的骨骼表长度不一定等于骨架骨数,关键帧时间戳也会在帧数 > 255 时
变成 u16;`parse_anf` 用“恰好读完 main”反推 (boneCount, axis, timeWidth)。
"""

import math
import struct

from ..common import CommonFileHead
from .common import tiny_normal32


def anf_quat(axis32, ang):
    ax = tiny_normal32(axis32)
    a = ang * math.pi / 65535.0
    sa = math.sin(a)
    return (sa * ax[0], sa * ax[1], sa * ax[2], math.cos(a))


def _qmat(q):
    x, y, z, w = q
    xx, yy, zz = x * x, y * y, z * z
    xy, xz, yz = x * y, x * z, y * z
    wx, wy, wz = w * x, w * y, w * z
    return [[1 - 2 * (yy + zz), 2 * (xy - wz), 2 * (xz + wy), 0.0],
            [2 * (xy + wz), 1 - 2 * (xx + zz), 2 * (yz - wx), 0.0],
            [2 * (xz - wy), 2 * (yz + wx), 1 - 2 * (xx + yy), 0.0],
            [0.0, 0.0, 0.0, 1.0]]


def _trs(t, q, s):
    m = _qmat(q)
    for i in range(3):
        for j in range(3):
            m[i][j] *= s[j]
    m[0][3], m[1][3], m[2][3] = t[0], t[1], t[2]
    return m


def _mat_mul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)]
            for i in range(4)]


def _mat_inv(m):
    a = [list(row) + [1.0 if i == j else 0.0 for j in range(4)]
         for i, row in enumerate(m)]
    for i in range(4):
        p = max(range(i, 4), key=lambda r: abs(a[r][i]))
        if abs(a[p][i]) < 1e-12:
            return None
        a[i], a[p] = a[p], a[i]
        d = a[i][i]
        a[i] = [v / d for v in a[i]]
        for r in range(4):
            if r != i:
                f = a[r][i]
                a[r] = [a[r][c] - f * a[i][c] for c in range(8)]
    return [row[4:] for row in a]


def _qmul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw,
            aw * bw - ax * bx - ay * by - az * bz)


def _qconj(q):
    return (-q[0], -q[1], -q[2], q[3])


def _qnorm(q):
    """归一化并夹到 [-1,1],避免 glTF 校验器 VALUE_NOT_IN_RANGE。"""
    x, y, z, w = q
    n = math.sqrt(x * x + y * y + z * z + w * w)
    if n < 1e-9:
        return (0.0, 0.0, 0.0, 1.0)
    x, y, z, w = x / n, y / n, z / n, w / n
    def clamp(v):
        return -1.0 if v < -1.0 else (1.0 if v > 1.0 else v)
    return (clamp(x), clamp(y), clamp(z), clamp(w))


def bind_node_trs(bind, parents, njoints):
    """把 .ans 绑定数据转成 glTF 关节的局部 TRS。

    世界旋转 = conj(C),故局部旋转 = C_parent · conj(C_child);平移直接用 B。
    """
    out = []
    for i in range(njoints):
        pa = parents[i]
        cp = bind[pa]["quat"] if 0 <= pa < njoints else (0.0, 0.0, 0.0, 1.0)
        out.append({
            "translation": list(bind[i]["trans"]),
            "rotation": list(_qnorm(_qmul(cp, _qconj(bind[i]["quat"])))),
            "scale": [1.0, 1.0, 1.0],
        })
    return out


def bind_inverse_matrices(bind, njoints):
    """引擎里 inverseBind 就存在 .ans 里:[R | D](R 来自 quat,D 为世界逆平移)。

    返回列主序 16 浮点数组,可直接写 glTF MAT4。
    """
    mats = []
    for i in range(njoints):
        R = _qmat(bind[i]["quat"])
        D = bind[i]["inv_trans"]
        mats.append([R[0][0], R[1][0], R[2][0], 0.0,
                     R[0][1], R[1][1], R[2][1], 0.0,
                     R[0][2], R[1][2], R[2][2], 0.0,
                     D[0], D[1], D[2], 1.0])
    return mats


def parse_anf(path, bones):
    """解析 .anf;返回 (transScale, scaleScale, axisCount, tracks)。

    `.anf` 的骨骼表长度**不一定等于骨架骨数**:有些 clip 只动画前 N 根骨
    (例如 `p_001_attack_1` 只有 28 项,而 `p_001.ans` 是 29 根)。
    关键帧时间戳也会变宽:帧数 > 255 的 clip 用 u16(如 `l_p_003b_stand_rest1` 282 帧)。
    这里先用骨架骨数试,失败则按「恰好读完 main」反推 (boneCount, axis, timeWidth)。
    """
    data = open(path, "rb").read()
    head, off = CommonFileHead.parse(data, 0)
    main = data[off + head.extra_size:]
    if len(main) < 8:
        return None
    tscale = struct.unpack_from("<f", main, 0)[0]
    sscale = struct.unpack_from("<f", main, 4)[0]
    total = len(main)

    def attempt(nb, axis, tw):
        if nb <= 0 or 8 + 6 * nb > total:
            return None
        try:
            headers = [struct.unpack_from("<3H", main, 8 + 6 * i) for i in range(nb)]
        except Exception:
            return None
        # 先用长度方程快速排除,再真正解析关键帧
        need = 8 + 6 * nb
        for (nS, nR, nT) in headers:
            if nS > 65535 or nR > 65535 or nT > 65535:
                return None
            need += nS * (tw + 2 * axis) + nR * (tw + 6) + nT * (tw + 6)
        if need != total:
            return None
        p = 8 + 6 * nb
        out = []
        try:
            for (nS, nR, nT) in headers:
                kS = []
                for _ in range(nS):
                    if tw == 1:
                        t = main[p]
                        p += 1
                    else:
                        t = struct.unpack_from("<H", main, p)[0]
                        p += 2
                    vals = [struct.unpack_from("<H", main, p + 2 * k)[0] for k in range(axis)]
                    p += 2 * axis
                    kS.append((t, vals))
                kR = []
                for _ in range(nR):
                    if tw == 1:
                        t = main[p]
                        p += 1
                    else:
                        t = struct.unpack_from("<H", main, p)[0]
                        p += 2
                    kR.append((t, struct.unpack_from("<I", main, p)[0],
                               struct.unpack_from("<H", main, p + 4)[0]))
                    p += 6
                kT = []
                for _ in range(nT):
                    if tw == 1:
                        t = main[p]
                        p += 1
                    else:
                        t = struct.unpack_from("<H", main, p)[0]
                        p += 2
                    kT.append((t, struct.unpack_from("<I", main, p)[0],
                               struct.unpack_from("<H", main, p + 4)[0]))
                    p += 6
                out.append((nS, nR, nT, kS, kR, kT))
        except Exception:
            return None
        if p != total:
            return None
        # 补齐到骨架骨数:超出部分引擎回退(单位旋转 + 绑定平移 + 缩放 1)
        empty = (0, 0, 0, [], [], [])
        out = out[:bones] + [empty] * max(0, bones - len(out))
        return out

    for tw in (1, 2):
        for axis in (3, 1):
            out = attempt(bones, axis, tw)
            if out is not None:
                return tscale, sscale, axis, out

    limit = max(1, min(2048, total // 7))
    for tw in (1, 2):
        for axis in (3, 1):
            for nb in range(1, limit + 1):
                if nb == bones:
                    continue
                out = attempt(nb, axis, tw)
                if out is not None:
                    return tscale, sscale, axis, out
    return None
