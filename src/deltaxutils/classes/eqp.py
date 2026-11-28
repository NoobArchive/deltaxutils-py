"""`.eqp` 装备/皮肤表(CEquipmentGroup)。

`parse_eqp` 按 CEquipmentGroup::Parse 读取完整结构;
`parse_eqp_skins` / `parse_eqp_names` 是早期启发式扫描,仅为兼容旧调用保留。
"""

import os
import re
import struct

from .common import CommonFileHead, read_text_any


def parse_eqp(data):
    """完整解析 `.eqp`(CEquipmentGroup::Parse, 爆彩童话 2015 版)。

    结构:
      CCommonFileHead deps[0]=ams(部件) [1]=ans(动画) [2]=eft(特效) [3]=tex
      u32 skinTypeCount
        per type: u32 textSetCount
          per set: u32+UTF-16 setName
                   u32 skinCount
                   per skin: u32+UTF-16 className + u32 texIndex
      u32 equipmentCount
        per equipment:
          u32+UTF-16 name, u32+UTF-16 group
          u32 aniIndex, u16 figureID, f32 scale
          u32 effectIndex, u32+UTF-16 effectName
          skinTypeCount × (u32+UTF-16 decorateSetName)
          u32 meshPartCount
            per part: u32 pieceIndex, u8 materialIndex,
                      u32+UTF-16 pieceClassName
          u32 hideCount × (u32+UTF-16 hideType)
          u8 transparency, u8 hideSkin, u32 renderFlag,
          u32+UTF-16 stateEffectFileName
    """
    head, off = CommonFileHead.parse(data, 0)
    deps = {t.rstrip(b"\x00").decode("latin1"): list(ns) for t, ns in head.deps}
    ams, ans, eft, tex = (deps.get(k, []) for k in ("ams", "ans", "eft", "tex"))
    p = off

    def u8():
        nonlocal p
        v = data[p]
        p += 1
        return v

    def u16():
        nonlocal p
        v = struct.unpack_from("<H", data, p)[0]
        p += 2
        return v

    def u32():
        nonlocal p
        v = struct.unpack_from("<I", data, p)[0]
        p += 4
        return v

    def f32():
        nonlocal p
        v = struct.unpack_from("<f", data, p)[0]
        p += 4
        return v

    def s():
        nonlocal p
        cnt = u32()
        v = data[p:p + 2 * cnt].decode("utf-16-le", "replace")
        p += 2 * cnt
        return v

    ntype = u32()
    skin_types = {}
    for _ in range(ntype):
        for _ in range(u32()):
            set_name = s()
            skin = {}
            for _ in range(u32()):
                cls = s()
                ti = u32()
                skin[cls] = tex[ti] if ti < len(tex) else ti
            skin_types[set_name] = skin

    equipments = []
    for _ in range(u32()):
        name, group = s(), s()
        ani_i = u32()
        fig = u16()
        scale = f32()
        eff_i = u32()
        eff_name = s()
        dec = [s() for _ in range(ntype)]
        parts = []
        for _ in range(u32()):
            pi = u32()
            mat = u8()
            pcls = s()
            parts.append({"piece_index": pi,
                          "piece": ams[pi] if pi < len(ams) else pi,
                          "material_index": mat,
                          "piece_class": pcls})
        hides = [s() for _ in range(u32())]
        transparency = u8()
        hide_skin = u8()
        render_flag = u32()
        state_fx = s()
        equipments.append({
            "name": name, "group": group,
            "ani_index": ani_i,
            "ani": ans[ani_i] if ani_i < len(ans) else ani_i,
            "figure_id": fig, "scale": scale,
            "effect_index": eff_i,
            "effect": eft[eff_i] if eff_i < len(eft) else eff_i,
            "effect_name": eff_name,
            "decorate_sets": dec,
            "mesh_parts": parts,
            "hide": hides,
            "transparency": transparency,
            "hide_skin": bool(hide_skin),
            "render_flag": render_flag,
            "state_effect": state_fx,
        })
    return {"version": head.version, "deps": deps,
            "skin_type_count": ntype,
            "skin_types": skin_types, "equipments": equipments,
            "exact": p == len(data), "used": p, "size": len(data)}


def parse_eqp_skins(data):
    """解析 `.eqp` 后半段的**皮肤表**(名字 + 部件类名)。

    结构(实测 male.eqp): `.ams` 列表、`.ans` 列表之后是

        u32 count
        重复: u32 nameLen + UTF-16 皮肤名
              u32 classLen + UTF-16 部件类名("body"/"obj")
              ~60 字节元数据(首字段为 0,1,2… 的序号,含 1.0f 缩放等)

    条目长度随名字长度变化(实测 79/80 字节),这里按「名字+类名」的模式扫描,
    不依赖固定 stride。
    """
    out = []
    n = len(data)
    p = 0
    while p + 8 < n:
        ln = struct.unpack_from("<I", data, p)[0]
        if not (1 <= ln <= 32) or p + 4 + 2 * ln > n:
            p += 1
            continue
        try:
            nm = data[p + 4:p + 4 + 2 * ln].decode("utf-16-le")
        except Exception:
            p += 1
            continue
        if not nm or not all(ord(c) >= 0x20 and ord(c) != 0xFFFF for c in nm):
            p += 1
            continue
        q = p + 4 + 2 * ln
        if q + 4 > n:
            break
        cl = struct.unpack_from("<I", data, q)[0]
        if not (1 <= cl <= 16) or q + 4 + 2 * cl > n:
            p += 1
            continue
        try:
            cls = data[q + 4:q + 4 + 2 * cl].decode("utf-16-le")
        except Exception:
            p += 1
            continue
        if not cls or not cls.isascii() or not cls.replace("_", "").isalnum():
            p += 1
            continue
        if nm.isascii():
            p += 1
            continue
        out.append({"index": len(out), "name": nm, "class": cls, "offset": p})
        p = q + 4 + 2 * cl
    return out


def parse_eqp_names(data):
    """`.eqp` = (12 字节头) + 'ams\\0' + u32 count + count×[u32 charCount + UTF16LE]。"""
    p = 12
    if data[p:p + 4] == b"ams\x00":
        p += 4
    names = []
    if p + 4 > len(data):
        return names
    (count,) = struct.unpack_from("<I", data, p)
    p += 4
    for _ in range(count):
        if p + 4 > len(data):
            break
        (cc,) = struct.unpack_from("<I", data, p)
        p += 4
        names.append(data[p:p + cc * 2].decode("utf-16-le", "replace"))
        p += cc * 2
    return names


def _read_tab(path):
    t = read_text_any(path)
    if not t:
        return [], []
    lines = [ln for ln in t.splitlines() if ln.strip()]
    if not lines:
        return [], []
    hdr = [c.strip() for c in lines[0].split("\t")]
    rows = []
    for ln in lines[1:]:
        c = ln.split("\t")
        if len(c) < len(hdr):
            c += [""] * (len(hdr) - len(c))
        rows.append({hdr[i]: c[i].strip() for i in range(len(hdr))})
    return hdr, rows


def _to_int(v, default=None):
    try:
        return int(str(v).strip())
    except Exception:
        return default


def _to_float(v, default=None):
    try:
        return float(str(v).strip())
    except Exception:
        return default


def _pick(src, *keys, default=""):
    """取第一个非空字段;兼容旧版 equip.txt 的 ID/szName 命名。"""
    for k in keys:
        v = src.get(k)
        if v is not None and str(v).strip() != "":
            return str(v).strip()
    return default


def _find_models_root(equip_path):
    """从 equip.txt 向上找包含 role/mod 的目录。"""
    d = os.path.dirname(os.path.abspath(equip_path))
    for _ in range(5):
        cand = os.path.join(d, "role", "mod")
        if os.path.isdir(cand):
            return cand
        d = os.path.dirname(d)
    return None


def _model_parts(stem):
    """p_046 / p_004_a / p_028b / l_p_001a -> (base, variant, number)。"""
    m = re.match(r"^(l_)?(p_(\d+))([a-z]*)$", stem)
    if not m:
        return stem, "", None
    base = (m.group(1) or "") + m.group(2)
    return base, m.group(4) or "", int(m.group(3))


def _skin_row(src, nid, model, ani, dic, source, fusion=False):
    stem = os.path.splitext(os.path.basename(model))[0]
    base, variant, num = _model_parts(stem)
    # 1.3.3: dName;1.1.x: szName(仍是字典键)
    key = _pick(src, "dName", "szName")
    mark = _pick(src, "szMark")
    name = dic.get(key, "") or mark or stem
    frag = []
    if "nFragmentID" in src:
        if _to_int(src.get("nFragmentID")) not in (None, 0):
            frag.append({"id": _to_int(src.get("nFragmentID")),
                         "count": _to_int(src.get("nFragmentCount"))})
    else:
        for i in range(1, 6):
            fid = _to_int(src.get(f"nFragment{i}"))
            if fid:
                frag.append({"id": fid, "count": _to_int(src.get(f"nCount{i}"))})
    fx = [src.get(f"szFx{i}", "").replace("\\", "/")
          for i in range(10) if src.get(f"szFx{i}", "")]
    mats = [_to_int(src.get(f"nMatrlIndex{i}")) for i in range(10)]
    show_default = "1" if source != "model" else "0"
    return {
        "uid": f"{'fusion' if fusion else source}:{nid}",
        "id": stem,
        "legacy_id": _to_int(nid),
        "source": source,
        "registered": source != "model",
        "fusion": fusion,
        "model_id": num,
        "base_model": base,
        "variant": variant,
        "name": name,
        "dictionary_name": dic.get(key, ""),
        "mark": mark,
        "key": key or None,
        "description_key": src.get("dDescription") or None,
        "description": dic.get(src.get("dDescription", ""), ""),
        "icon": _to_int(src.get("nIconID")),
        "show": _pick(src, "nShow", default=show_default) == "1",
        "sort": _to_int(_pick(src, "nSort", default=nid)),
        "price": _to_int(src.get("nPrice")),
        "acquire": _to_int(_pick(src, "nAcquire", "nSign")),
        "propvalue": _to_int(src.get("nPropvalue")),
        "type": _to_int(src.get("nType")),
        "fragment": frag,
        "pay": {"type": _to_int(src.get("nPayType")),
                "index": _to_int(src.get("nPayIndex")),
                "count": _to_int(src.get("nPayCount"))},
        "model": model,
        "ani": ani,
        "scale": _to_float(src.get("nScale"), 0.36 if source != "model" else None),
        "materials": mats,
        "fx": fx,
    }
