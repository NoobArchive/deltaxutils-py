"""`.mtr` 材质资源(SMaterial)。

复用 `.eft` 的二进制 reader,因为两者共享同一套 count/string/f32 约定。
"""

import struct

from .common import CommonFileHead
from .eft import _EftReader


def _mtr_blend_name(v):
    # D3D9 枚举: 1=ZERO 2=ONE 3=SRCCOLOR 4=INVSRCCOLOR
    #             5=SRCALPHA 6=INVSRCALPHA 7=DESTALPHA 8=INVDESTALPHA ...
    return {0: "Zero0", 1: "Zero", 2: "One", 3: "SrcColor", 4: "InvSrcColor",
            5: "SrcAlpha", 6: "InvSrcAlpha", 7: "DestAlpha", 8: "InvDestAlpha",
            9: "DestColor", 10: "InvDestColor"}.get(v, f"?{v}")


def parse_mtr_extra(extra, version):
    """`CMaterialTemplate::_OnReadMainData` 的 extra。

    0x2716 = 24+slen, 0x2717 = 26+slen;
    0x2712 = 1 + 11 + 24/28, 0x2713 = len+slen + 11 + 28。
    旧版把 ambient/diffuse/specular/emissive/power 直接存在模板里,
    0x2716+ 只保留 diffuse + specularSharp + factor。
    """
    r = _EftReader(extra, version)
    info = {"version": version}
    if version <= 0x2713:
        # 旧版: 0x2712 只有一个空的着色器占位字节;0x2713 是 std::string
        if version <= 0x2712:
            r.skip(1)
            info["shaderOverride"] = ""
        else:
            info["shaderOverride"] = r.rawstr()
        flags = [r.u8() for _ in range(11)]
        (info["alphaBlendEnable"], info["srcBlend"], info["destBlend"],
         info["f157"], info["f158"], info["alpharef"],
         info["zTestEnable"], info["zWrite"], info["zTestFunc"],
         info["cull"], info["f160"]) = flags
        info["legacyZWrite"] = info["f157"]
        info["legacy158"] = info["f158"]
        info["legacy160"] = info["f160"]
        vals = []
        while r.p + 4 <= len(extra):
            vals.append(r.u32())
        info["legacy_vals"] = vals
        info["legacy_color_flags"] = vals[0] if vals else 0
        info["ambient"] = vals[1] if len(vals) > 1 else 0xFFFFFFFF
        info["diffuse"] = vals[2] if len(vals) > 2 else 0xFFFFFFFF
        info["specular"] = vals[3] if len(vals) > 3 else 0xFFFFFFFF
        info["emissive"] = vals[4] if len(vals) > 4 else 0
        info["specularPower"] = (struct.unpack("<f", struct.pack("<I", vals[5]))[0]
                                 if len(vals) > 5 else 1.0)
        info["factor_bytes"] = list(
            vals[6].to_bytes(4, "little")) if len(vals) > 6 else [255] * 4
        fb = info["factor_bytes"]
        info["factor"] = [fb[2] / 255.0, fb[1] / 255.0, fb[0] / 255.0, fb[3] / 255.0]
        info["specularSharp"] = 0
        info["f126"] = 1 if info["specular"] not in (0xFF000000,) else 0
        info["f127"] = 1 if info["emissive"] not in (0xFF000000, 0) else 0
    else:
        info["shaderOverride"] = r.rawstr() if version > 0x2712 else ""
        info["alphaBlendEnable"] = r.u8()
        info["srcBlend"] = r.u8()
        info["destBlend"] = r.u8()
        info["f157"] = r.u8()
        info["f158"] = r.u8()
        info["alpharef"] = r.u8()
        info["zTestEnable"] = r.u8()
        info["zWrite"] = r.u8()
        info["zTestFunc"] = r.u8()
        info["cull"] = r.u8()
        info["f160"] = r.u8()
        # 这三个在 SMaterial(+76..+148) 之外,是 CMaterialTemplate 的旧版/编辑器字段:
        # f157 在全部样本里与 zWrite 同值;f158/f160 为固定 5/3。
        info["legacyZWrite"] = info["f157"]
        info["legacy158"] = info["f158"]
        info["legacy160"] = info["f160"]
        diff = r.u32()
        info["diffuse"] = diff
        info["diffuse_rgba"] = [diff & 0xFF, (diff >> 8) & 0xFF,
                                (diff >> 16) & 0xFF, (diff >> 24) & 0xFF]
        if version > 0x2714:
            info["specularSharp"] = r.u8()
        else:
            info["specularSharp"] = 0
            r.skip(12)
        if version > 0x2716:
            info["f126"], info["f127"] = r.u8(), r.u8()
        else:
            info["f126"] = info["f127"] = 0
        # 这两个字节位于 SMaterial(+76..+148) 内,即 SMaterial+50/+51。
        # 12 个样本里只在 specular / emissive / octopus 上出现 255,按材质用途命名。
        info["specularEnabled"] = info["f126"] != 0
        info["emissiveEnabled"] = info["f127"] != 0
        if version > 0x2715:
            b0, b1, b2, b3 = r.u8(), r.u8(), r.u8(), r.u8()
            # this+33..36 = (b2,b1,b0,b3)/255
            info["factor_bytes"] = [b0, b1, b2, b3]
            info["factor"] = [b2 / 255.0, b1 / 255.0, b0 / 255.0, b3 / 255.0]
        else:
            info["factor"] = [1.0, 1.0, 1.0, 1.0]
        if version <= 0x2714 and r.p + 4 <= len(extra):
            r.skip(4)
    info["diffuse_rgba"] = [info["diffuse"] & 0xFF, (info["diffuse"] >> 8) & 0xFF,
                            (info["diffuse"] >> 16) & 0xFF, (info["diffuse"] >> 24) & 0xFF]
    info["specularEnabled"] = info.get("specularEnabled", info["f126"] != 0)
    info["emissiveEnabled"] = info.get("emissiveEnabled", info["f127"] != 0)
    info["extra_size"] = len(extra)
    info["exact"] = (r.p == len(extra))
    info["srcBlendName"] = _mtr_blend_name(info["srcBlend"])
    info["destBlendName"] = _mtr_blend_name(info["destBlend"])
    info["alphaCutoff"] = info["alpharef"] / 255.0
    info["doubleSided"] = (info["cull"] == 1)   # D3D: 1=NONE, 2=CW, 3=CCW
    if not info["alphaBlendEnable"]:
        info["alphaMode"] = "OPAQUE"
    elif info["srcBlend"] == 5 and info["destBlend"] == 6:
        info["alphaMode"] = "BLEND"
    elif info["srcBlend"] == 5 and info["destBlend"] == 2:
        info["alphaMode"] = "ADDITIVE"          # glTF 无加色, 导出时按 BLEND 处理
    elif info["srcBlend"] == 0 and info["destBlend"] == 0:
        info["alphaMode"] = "OPAQUE"            # 着色器自发光/默认
    else:
        info["alphaMode"] = "BLEND"
    return info


def parse_mtr_file(path):
    data = open(path, "rb").read()
    head, off = CommonFileHead.parse(data, 0)
    extra = data[off:off + head.extra_size]
    info = parse_mtr_extra(extra, head.version)
    info["deps"] = {t.rstrip(b"\x00").decode("latin1"): list(ns)
                    for t, ns in head.deps}
    info["path"] = path
    return info
