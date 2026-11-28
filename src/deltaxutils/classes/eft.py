"""`.eft` 特效资源(CEffectFile)。

`_EFT_UNIT_TYPES` / `_EFT_PROP_KEYS` 来自 unit 类型枚举与属性名表。
"""

import struct

from .common import CommonFileHead

_EFT_UNIT_TYPES = {
    0: "CParticleSystem", 1: "CSprite", 2: "CPolyTrail", 3: "CCameraShake",
    4: "CCameraFilter", 5: "CModelConsole", 6: "CDynamicLight", 7: "CNull",
    8: "C3DAudio", 9: "CModelMaterial", 10: "CPolyChain",
    11: "CModelAnimation", 12: "CGeometry",
}

# 字段语义来自各 `*Prop::GetBaseProp` / `GetAdvancedProp` 里的 UTF-32 属性名
_EFT_PROP_KEYS = {
    0: {
        "a184": "挂接点偏移和缩放", "a188": "绕速度方向旋转",
        "f192": "旋转同步", "f196": "最大发射间隔",
        "v200": "最小发射间隔", "v212": "每次发射粒子数",
        "v224": "每次发射粒子数(2)", "v236": "最小尺寸",
        "a248": "最大尺寸", "a252": "发射平面法线",
        "a256": "最小速度", "a260": "最大速度", "a264": "阻尼系数",
        "f268": "最小角速度", "f272": "最大角速度",
        "a276": "最小生命周期", "a280": "最大生命周期",
        "a284": "发射器最小半径", "a288": "发射器最大半径",
        "a296": "矩形长宽比", "a300": "长宽密度比",
        "a304": "角点平分", "a308": "跟随方式", "a324": "混合模式",
    },
    1: {
        "v180": "调节类型", "v192": "曲线参数", "a204": "动作名",
        "a208": "朝向", "f212": "旋转同步", "f216": "最大发射间隔",
        "a324": "圆周起始", "v236": "法线模式0", "v244": "法线模式1",
    },
    2: {
        "f196": "改变链节大小", "f200": "法线类型",
        "a224": "轨迹单元生命周期", "a204": "圆周起始",
    },
    3: {
        "a180": "震动等级1", "a184": "震动等级2",
        "f188": "震动等级3", "f192": "泛光范围",
    },
    4: {
        "f196": "Z测试", "f200": "过滤类型1", "f204": "过滤类型2",
        "a192": "影响范围高度Z",
    },
    5: {
        "s240": "动作名", "a192": "动作名索引", "a196": "同步模式",
        "a200": "同步模型动作", "u244": "动画文件索引1",
        "u246": "动画文件索引2",
    },
    8: {"s192": "音乐音效文件名"},
    9: {"applyClass": "应用类名", "shaderType": "Shader类型"},
    12: {
        "a200": "UV模式", "a204": "UV方式", "a208": "贴图拉伸",
        "a212": "UV包围方式", "f228": "几何体类型", "f232": "打光开关",
        "f236": "打光", "f240": "轴向", "f244": "轴向上方最小",
        "f248": "轴向上方最大", "a256": "轴向下方最大",
        "a260": "轴向下方最大(2)", "a264": "圆周最大分段",
        "a268": "圆周最大分段(2)", "a276": "圆周起始",
    },
}


def _eft_prop_marks(ex):
    """扫描 `u32 len + UTF-16 'fx/...'`,得到 prop 名字的 (offset, name) 列表。

    prop 名字统一以 `fx/` 开头(如 `fx/loop`、`fx/attack_1`),而内部的资源路径用
    反斜杠(`fx\\ani\\...`),所以这个标记是可靠的切分点。
    """
    out = []
    i, n = 0, len(ex)
    while i + 6 <= n:
        ln = struct.unpack_from("<I", ex, i)[0]
        if 3 <= ln <= 200 and i + 4 + 2 * ln <= n:
            try:
                s = ex[i + 4:i + 4 + 2 * ln].decode("utf-16-le")
            except Exception:
                s = ""
            if s.startswith("fx/") and all(32 <= ord(c) < 127 for c in s):
                out.append((i, s))
                i += 4 + 2 * ln
                continue
        i += 1
    return out


def _eft_utf16_strings(buf, start, end):
    out = []
    i = start
    while i + 4 <= end:
        ln = struct.unpack_from("<I", buf, i)[0]
        if 2 <= ln <= 120 and i + 4 + 2 * ln <= end:
            try:
                s = buf[i + 4:i + 4 + 2 * ln].decode("utf-16-le")
            except Exception:
                s = ""
            if s and all(0x20 <= ord(c) < 0xD800 or 0xE000 <= ord(c) < 0xFFFD for c in s):
                out.append(s)
                i += 4 + 2 * ln
                continue
        i += 1
    return out


def _safe(s):
    """控制台是 GBK,把非常用字符替换掉,避免 UnicodeEncodeError。"""
    if not isinstance(s, str):
        return s
    return "".join(c if (0x20 <= ord(c) < 0x2E80 or 0x4E00 <= ord(c) <= 0x9FFF) else "."
                   for c in s)


def _eft_props(u, t):
    """把偏移字段映射成编辑器里的中文属性名(值保持文件原始类型)。"""
    float_keys = {
        0: {"a248", "a252", "a256", "a276", "a280", "a284", "a288"},
        1: {"a204", "a208", "a324"},
        2: {"a224"},
        4: {"a192"},
        5: {"a192", "a196", "a200"},
        12: {"a256", "a260"},
    }.get(t, set())
    out = {}
    for key, name in _EFT_PROP_KEYS.get(t, {}).items():
        if key not in u:
            continue
        v = u[key]
        if key in float_keys and isinstance(v, int):
            v = struct.unpack("<f", struct.pack("<I", v & 0xFFFFFFFF))[0]
        out[name] = v
    return out


class _EftReader:
    """`.eft` 的小端读取器; 越界/异常长度立刻报错, 便于做“恰好读完”校验。"""

    def __init__(self, buf, version):
        self.b, self.version, self.p = buf, version, 0

    def need(self, n):
        if n < 0 or self.p + n > len(self.b):
            raise ValueError(f"eof: need {n} at {self.p}/{len(self.b)}")

    def u8(self):
        self.need(1)
        v = self.b[self.p]
        self.p += 1
        return v

    def u16(self):
        self.need(2)
        v = struct.unpack_from("<H", self.b, self.p)[0]
        self.p += 2
        return v

    def u32(self):
        self.need(4)
        v = struct.unpack_from("<I", self.b, self.p)[0]
        self.p += 4
        return v

    def f32(self):
        self.need(4)
        v = struct.unpack_from("<f", self.b, self.p)[0]
        self.p += 4
        return v

    def skip(self, n):
        self.need(n)
        self.p += n

    def raw(self, n):
        self.need(n)
        v = self.b[self.p:self.p + n]
        self.p += n
        return v.hex()

    def count(self, limit=1000000):
        n = self.u32()
        if n > limit:
            raise ValueError(f"count {n} at {self.p - 4}")
        return n

    def string(self):
        n = self.count(4096)
        self.need(2 * n)
        v = self.b[self.p:self.p + 2 * n].decode("utf-16-le", "replace")
        self.p += 2 * n
        return v

    def rawstr(self):
        """std::string: u32 字节数 + 单字节文本(不是 UTF-16)。"""
        n = self.count(4096)
        self.need(n)
        v = self.b[self.p:self.p + n].decode("latin1", "replace")
        self.p += n
        return v

    def f32s(self):
        return [self.f32() for _ in range(self.count())]

    def u32s(self):
        return [self.u32() for _ in range(self.count())]

    def multvec(self):
        n = self.count()
        return [self.f32s() for _ in range(n)]


def _eft_vec3(r):
    return [r.f32(), r.f32(), r.f32()]


def _eft_unit_base(u, r, has_tex=True):
    """CEffectUnitProp::ReadIndexData (基类, @0x2c9140)。

    贴图索引只在存在 `tex` 依赖时才会被读取(无依赖时引擎跳过整个循环)。
    """
    if r.version > 0x2712:
        u["id"] = r.u32()
    n = r.count(4096)
    if has_tex:
        u["textures"] = [r.u32() for _ in range(n)]
    else:
        u["textures"] = []
    n = r.count()
    u["values"] = [r.f32() for _ in range(n)]
    n = r.count()
    r.skip(4 * n)
    u["mv1"] = r.multvec()
    u["mv2"] = r.multvec()
    n = r.count()
    u["vec3s"] = [_eft_vec3(r) for _ in range(n)]
    n = r.count(4096)
    if r.version <= 0x2717:
        u["colors"] = [r.u32() for _ in range(n)]
    else:
        u["colors"] = [[r.u32() for _ in range(r.count())] for _ in range(n)]
    n = r.count(4096)
    if r.version <= 0x2715:
        u["bytes"] = r.raw(n)
    else:
        u["bytes"] = [r.raw(r.count()) for _ in range(n)]
    u["a"], u["b"], u["c"], u["d"] = r.u32(), r.u32(), r.u32(), r.u32()
    u["u88"], u["f90"], u["f91"] = r.u16(), r.u8(), r.u8()
    if r.version > 0x2716:
        u["u92"] = r.u16()
    if r.version > 0x2718:
        u["quat"] = [r.f32() for _ in range(4)]
    if r.version > 0x271A:
        u["e"] = r.u32()
    u["s1"], u["s2"], u["s3"] = r.string(), r.string(), r.string()
    n = r.count(10000)
    u["names"] = [r.string() for _ in range(n)]


def _eft_unit(u, r, t, has_tex=True):
    """按 type 翻译各 `*Prop::ReadIndexData` 的专属前缀, 然后读基类。"""
    if t == 0:      # CParticleSystemProp
        v = r.u32()
        u["version"] = v
        u["a180"], u["a188"] = r.u32(), r.u32()
        u["f192"], u["f196"] = r.f32(), r.f32()
        u["v200"] = _eft_vec3(r)
        u["v212"], u["v224"], u["v236"] = _eft_vec3(r), _eft_vec3(r), _eft_vec3(r)
        u["a252"], u["a256"], u["a260"], u["a264"] = r.u32(), r.u32(), r.u32(), r.u32()
        u["f268"], u["f272"] = r.f32(), r.f32()
        for name in ("a276", "a284", "a288", "a296", "a300", "a304",
                     "a312", "a292", "a316", "a280", "a324", "a328"):
            u[name] = r.u32()
        u["f336"] = r.u8()
        if v != 0:
            u["a184"], u["a332"] = r.u32(), r.u32()
        if v > 1:
            u["a308"] = r.u32()
        if v > 2:
            u["a320"] = r.u32()
        if v > 3:
            u["a248"] = r.u32()
    elif t == 1:    # CSpriteProp
        v = r.u32()
        u["version"] = v
        u["a204"], u["a208"] = r.u32(), r.u32()
        u["f252"] = r.f32()
        u["v180"], u["v192"] = _eft_vec3(r), _eft_vec3(r)
        u["f212"], u["f216"] = r.f32(), r.f32()
        u["a220"], u["a224"], u["a228"] = r.u32(), r.u32(), r.u32()
        u["f232"] = r.u8()
        if v != 0:
            u["f233"] = r.u8()
        if v > 1:
            u["f234"] = r.u8()
        if v > 2:
            u["f235"] = r.u8()
        if v > 3:
            u["a324"] = r.u32()
        if v > 4:
            u["r236"], u["r244"] = r.raw(8), r.raw(8)
    elif t == 2:    # CPolyTrailProp
        d = r.u32()
        u["version"] = d
        u["f177"], u["f178"], u["f179"], u["f180"], u["f181"] = (
            r.u8(), r.u8(), r.u8(), r.u8(), r.u8())
        u["r184"] = r.raw(12)
        u["f196"], u["f200"] = r.f32(), r.f32()
        u["a208"], u["a212"], u["a216"] = r.u32(), r.u32(), r.u32()
        u["f220"] = r.u8()
        if d != 0:
            u["a224"] = r.u32()
        if d > 1:
            u["a228"] = r.u32()
        if d > 2:
            u["a232"] = r.u32()
        if d > 3:
            u["a204"] = r.u32()
    elif t == 3:    # CCameraShakeProp
        v = r.u32()
        u["version"] = v
        u["a180"], u["a184"] = r.u32(), r.u32()
        u["f188"], u["f192"] = r.f32(), r.f32()
        if v != 0:
            u["a196"] = r.u32()
    elif t == 4:    # CCameraFilterProp
        v = r.u32()
        u["version"] = v
        u["a180"], u["a188"], u["a184"] = r.u32(), r.u32(), r.u32()
        u["f196"], u["f200"], u["f204"] = r.f32(), r.f32(), r.f32()
        if v != 0:
            u["f208"], u["a192"], u["f209"], u["f210"] = r.u8(), r.u32(), r.u8(), r.u8()
    elif t == 5:    # CModelConsoleProp
        v = r.u32()
        u["version"] = v
        u["s240"] = r.string()
        u["u232"] = r.u16()
        u["u244"], u["u246"] = r.u16(), r.u16()
        u["a248"], u["a252"] = r.u32(), r.u32()
        u["a192"], u["a196"], u["a200"] = r.u32(), r.u32(), r.u32()
        u["s208"], u["s236"] = r.string(), r.string()
        u["r180"] = r.raw(12)
        u["pairs"] = [[r.u16(), r.u8()] for _ in range(7)]
        if v > 1:
            u["f288"] = r.u8()
    elif t == 7:    # CNullProp
        d = r.u32()
        u["version"] = d
        u["r180"] = r.raw(12)
        u["f196"] = r.u8()
        if d != 0:
            u["a192"] = r.u32()
            u["f197"] = r.u8()
        else:
            u["f197_skip"] = r.raw(2)
            u["f198"] = r.u8()
        if d > 1:
            u["f198b"] = r.u8()
    elif t == 8:    # C3DAudioProp
        d = r.u32()
        u["version"] = d
        u["a196"], u["f200"], u["f204"] = r.u32(), r.f32(), r.f32()
        if d != 0:
            u["f208"] = r.u8()
        u["s192"] = r.string()
    elif t == 9:    # CModelMaterialProp
        d = r.u32()
        u["version"] = d
        u["applyClass"] = r.string()
        u["shaderType"] = r.u8()
        if d > 5:
            u["v178"] = r.raw(12)
        elif d != 0:
            u["v178"] = r.raw(8)
        if 2 <= d <= 5:
            u["s"] = r.string()
        if 3 <= d <= 5:
            u["v29"] = r.raw(8)
    elif t == 12:   # CGeometryProp
        d = r.u32()
        u["version"] = d
        u["f199"], u["f195"], u["f196"] = r.u8(), r.u8(), r.u8()
        u["a208"], u["a212"], u["a200"], u["a204"] = r.u32(), r.u32(), r.u32(), r.u32()
        u["f197"], u["f198"] = r.u8(), r.u8()
        u["f272"], u["f273"], u["f274"], u["f275"] = r.u8(), r.u8(), r.u8(), r.u8()
        u["a180"] = r.u32()
        u["f184"] = r.u8()
        u["a188"] = r.u32()
        u["f192"], u["f193"], u["f194"] = r.u8(), r.u8(), r.u8()
        u["r216"] = r.raw(12)
        u["f228"], u["f232"], u["f236"] = r.f32(), r.f32(), r.f32()
        u["f240"], u["f244"], u["f248"] = r.f32(), r.f32(), r.f32()
        u["u252"], u["u254"] = r.u16(), r.u16()
        u["a256"], u["a260"], u["a264"], u["a268"] = r.u32(), r.u32(), r.u32(), r.u32()
        if d != 0:
            u["a276"] = r.u32()
    else:
        raise ValueError(f"unknown unit type {t}")
    _eft_unit_base(u, r, has_tex)


def parse_eft(extra, version, has_tex=True):
    """解析 `.eft`(CEffectGroup + CEffectProp):返回 props 列表。

    `CEffectGroup::OnReadIndexData`: u16 propCount + 每个 prop(ReadString 名字 +
    `CEffectProp::OnReadIndexData`)。`CEffectProp` 的头部结构:

        [ver>0x2711] u32 dur(毫秒), u32 nStr + nStr × ReadString, ReadString(拼接名)
        f32 ×3 pos, f32 ×3 rot
        [ver>0x2713] u8 b92
        [ver>0x2719] u8 b93, u8 b94
        u16 unitCount
        unitCount × (u16 type + 该类型的 unit 数据)

    unit 的 type → 类映射来自 `CRenderer::CreateEffectUnitProp` 的 switch:
    0 CParticleSystem / 1 CSprite / 2 CPolyTrail / 3 CCameraShake /
    4 CCameraFilter / 5 CModelConsole / 6 CDynamicLight / 7 CNull /
    8 C3DAudio / 9 CModelMaterial / 10 CPolyChain / 11 CModelAnimation /
    12 CGeometry。每个子类先读专属字段, 再调基类 `ReadIndexData`。

    返回的每个 prop 带 `unit_details`;`unit_exact` 表示 unit 段是否恰好读完
    (与下一个 prop 的起点对齐)。
    """
    if len(extra) < 6:
        return []
    marks = _eft_prop_marks(extra)
    props = []
    for k, (p, name) in enumerate(marks):
        q = p + 4 + 2 * len(name)
        rec = {"name": name}
        if version > 0x2711:
            rec["dur"] = struct.unpack_from("<I", extra, q)[0]
            q += 4
            ns = struct.unpack_from("<I", extra, q)[0]
            q += 4
            strs = []
            for _ in range(ns):
                if q + 4 > len(extra):
                    break
                sl = struct.unpack_from("<I", extra, q)[0]
                q += 4
                strs.append(extra[q:q + 2 * sl].decode("utf-16-le", "replace"))
                q += 2 * sl
            rec["strs"] = strs
            if q + 4 <= len(extra):
                sl = struct.unpack_from("<I", extra, q)[0]
                q += 4
                rec["s32"] = extra[q:q + 2 * sl].decode("utf-16-le", "replace")
                q += 2 * sl
        if q + 24 > len(extra):
            break
        rec["pos"] = list(struct.unpack_from("<3f", extra, q))
        q += 12
        rec["rot"] = list(struct.unpack_from("<3f", extra, q))
        q += 12
        if version > 0x2713 and q < len(extra):
            rec["b92"] = extra[q]
            q += 1
        if version > 0x2719 and q + 2 <= len(extra):
            rec["b93"] = extra[q]
            rec["b94"] = extra[q + 1]
            q += 2
        if q + 2 > len(extra):
            break
        rec["units"] = struct.unpack_from("<H", extra, q)[0]
        q += 2
        end = marks[k + 1][0] if k + 1 < len(marks) else len(extra)
        rec["unit_bytes"] = max(0, end - q)
        rec["strings"] = _eft_utf16_strings(extra, q, end)
        r = _EftReader(extra, version)
        r.p = q
        units = []
        try:
            for _ in range(rec["units"]):
                t = r.u16()
                u = {"type": t, "typeName": _EFT_UNIT_TYPES.get(t, f"type{t}")}
                _eft_unit(u, r, t, has_tex)
                u["props"] = _eft_props(u, t)
                units.append(u)
            rec["unit_exact"] = (r.p == end)
            if r.p != end:
                rec["unit_delta"] = r.p - end
        except Exception as e:
            rec["unit_exact"] = False
            rec["unit_error"] = str(e)
        rec["unit_details"] = units
        rec["unit_types"] = [u["type"] for u in units]
        props.append(rec)
    return props


def parse_eft_file(path):
    data = open(path, "rb").read()
    head, off = CommonFileHead.parse(data, 0)
    deps = {t.rstrip(b"\x00").decode("latin1"): list(ns) for t, ns in head.deps}
    extra = data[off:off + head.extra_size]
    return {"version": head.version, "deps": deps,
            "props": parse_eft(extra, head.version, bool(deps.get("tex")))}
