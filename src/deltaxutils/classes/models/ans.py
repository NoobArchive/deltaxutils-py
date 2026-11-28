"""`.ans` 骨架:骨骼表、动画表、每骨绑定数据。

`CAniGroup::_OnReadMainData` 的 extra 区依次是:
  骨骼名/父子表 -> 动画表(每个 clip 的 a/b/事件) -> 绑定矩阵 -> figure 表
"""

import struct

from ..common import CommonFileHead
from .common import _read_ustr


def parse_ans_skeleton(path):
    """解析 .ans 的骨架名与父子关系。"""
    data = open(path, "rb").read()
    head, off = CommonFileHead.parse(data, 0)
    extra = data[off:off + head.extra_size]
    n = struct.unpack_from("<H", extra, 0)[0]
    p = 2
    recs = []
    for _ in range(n):
        name, p = _read_ustr(extra, p)
        _, b2, b3 = extra[p], extra[p + 1], extra[p + 2]
        p += 3
        kids = list(extra[p:p + b3])
        p += b3
        for _ in range(b2):
            _, p = _read_ustr(extra, p)
            p += 48
        recs.append({"name": name, "kids": kids})
    parent = [-1] * n
    for i, r in enumerate(recs):
        for k in r["kids"]:
            if 0 <= k < n:
                parent[k] = i
    return recs, parent


def parse_ans_anf_table(path):
    """解析 `.ans` 尾部的动画表:每个 clip 的 (a,b,kc,events)。

    条目布局:``u32 a, u16 b, u16 kc, kc × 8B``。`kc` 是事件数;
    本作 93 个 `.ans`、568 个 clip 全部 `kc=0`,事件表为空。
    """
    data = open(path, "rb").read()
    head, off = CommonFileHead.parse(data, 0)
    extra = data[off:off + head.extra_size]
    deps = {t.rstrip(b"\x00").decode("latin1"): list(ns) for t, ns in head.deps}
    n = struct.unpack_from("<H", extra, 0)[0]
    p = 2
    for _ in range(n):
        _, p = _read_ustr(extra, p)
        _, b2, b3 = extra[p], extra[p + 1], extra[p + 2]
        p += 3 + b3
        for _ in range(b2):
            _, p = _read_ustr(extra, p)
            p += 48
    out = []
    for name in deps.get("anf", []):
        a, b = struct.unpack_from("<IH", extra, p)
        p += 6
        kc = struct.unpack_from("<H", extra, p)[0]
        p += 2
        events = [extra[p + 8 * i:p + 8 * (i + 1)].hex() for i in range(kc)]
        p += 8 * kc
        out.append({"clip": name, "a": a, "b": b, "kc": kc, "events": events})
    return out


def parse_ans_bind(path):
    """解析 .ans 尾部每骨 52 字节的绑定数据。

    CAniGroup::_OnReadMainData 读取顺序::

        f32 x3  size        骨骼包围盒(不参与矩阵)
        f32 x3  trans       局部平移(子骨相对父骨)
        f32 x4  quat        世界绑定旋转(引擎里取共轭才是 glTF 世界旋转)
        f32 x3  inv_trans   世界逆绑定平移 D

    引擎按 ``CQuaternion→CMatrix`` 生成 R,再用 R^T 拼 inverseBind,平移直接取 D。
    实测 ``t_world = -R^T·D`` 且 ``t_i = t_parent + R_parent^T·B_i`` 在 97 根骨上
    误差 < 1e-4,即::

        world_rot_i  = R_i^T
        inv_bind_i   = [R_i | D_i]
        local_rot_i  = R_parent · R_i^T
    """
    data = open(path, "rb").read()
    head, off = CommonFileHead.parse(data, 0)
    extra = data[off:off + head.extra_size]
    deps = {t.rstrip(b"\x00").decode("latin1"): list(ns) for t, ns in head.deps}
    n = struct.unpack_from("<H", extra, 0)[0]
    p = 2
    for _ in range(n):
        _, p = _read_ustr(extra, p)
        _, b2, b3 = extra[p], extra[p + 1], extra[p + 2]
        p += 3
        p += b3
        for _ in range(b2):
            _, p = _read_ustr(extra, p)
            p += 48
    for _ in range(len(deps.get("anf", []))):
        p += 4
        p += 2
        kc = struct.unpack_from("<H", extra, p)[0]
        p += 2 + kc * 8
    fig = struct.unpack_from("<H", extra, p)[0]
    p += 2 + 2 * fig
    bones = []
    for _ in range(n):
        b = extra[p:p + 52]
        p += 52
        size = struct.unpack_from("<3f", b, 0)
        trans = struct.unpack_from("<3f", b, 12)
        quat = struct.unpack_from("<4f", b, 24)
        inv_trans = struct.unpack_from("<3f", b, 40)
        bones.append({"size": size, "trans": trans, "quat": quat,
                      "inv_trans": inv_trans, "scale": (1.0, 1.0, 1.0)})
    return bones
