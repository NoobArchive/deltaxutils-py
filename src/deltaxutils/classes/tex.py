"""`.tex` 纹理容器(CTextureFile)。

布局: CCommonFileHead + extra(9*u32 索引) + main data
索引: [0]=ETextureFormat [1]=storage(0 原始 / 4 ATF 容器)
      [2]=widthPow2 [3]=heightPow2 [4]=depth/cube [5]=mipCount
      [6]=width [7]=height [8]=reserved

ATF 的平台块是 ETC(Android),DXT 只覆盖旧变体;优先用 texture2ddecoder。
运行: uv run --with texture2ddecoder python -m deltaxutils.classes.tex ...
"""

import os
import struct

from .common import CommonFileHead
from .imaging import decode_dxt1, decode_dxt5, write_png

try:  # 纯标准库环境下仍可解码 raw/DXT
    import texture2ddecoder as _t2d
except Exception:  # noqa: BLE001
    _t2d = None

MAGIC_TEX = b"tex\x00"

# ETextureFormat 位深表(取自 Gamma::GetBitPerPixel 的静态表,单位 bit/pixel)
BPP = [4, 8, 24, 32, 16, 16, 4, 8, 24, 32, 16, 16, 16, 4, 8, 8,
       16, 16, 32, 32, 32, 32, 64, 64, 128, 0, 16, 32, 32]

# IsCompressFormat() 返回 true 的枚举(块压缩格式)
COMPRESSED = {0, 1, 6, 7, 13, 14}

# 旧版 .tex(古域2 0x2711..0x2713/0x2715)的 D3D 格式映射,与上面的枚举无关
LEGACY_FORMAT_GUESS = {
    0: "DXT1", 1: "DXT5", 2: "RGB24", 3: "RGBA32",
    4: "RGB565", 5: "A4R4G4B4",
}

# 依据位深 + 是否压缩 + GL 常见取值给出的“最可能”解释,供参考
FORMAT_GUESS = {
    0: "compressed 4bpp (DXT1/ETC1/PVRTC4)",
    1: "compressed 8bpp (DXT5/ETC2/PVRTC8)",
    2: "RGB 24bpp",
    3: "RGBA 32bpp",
    4: "16bpp (ARGB4444?)",
    5: "16bpp (RGB565?)",
    6: "compressed 4bpp",
    7: "compressed 8bpp",
    8: "24bpp",
    9: "32bpp",
    10: "16bpp",
    11: "16bpp",
    12: "16bpp",
    13: "compressed 4bpp",
    14: "compressed 8bpp",
    15: "8bpp (A8/L8)",
    16: "16bpp",
    17: "16bpp",
    18: "32bpp",
    19: "32bpp",
    20: "32bpp",
    21: "32bpp",
    22: "64bpp",
    23: "64bpp",
    24: "128bpp",
    25: "invalid",
    26: "16bpp",
    27: "32bpp",
    28: "32bpp",
}

STORAGE_RAW = 0
STORAGE_ATF = 4   # 索引[1]==4 表示主数据是 ATF/压缩容器


def extract_jxr(data, outdir, base):
    """把内嵌的 JPEG-XR(容器以 II BC 开头) 逐段抽出为 .jxr。"""
    idxs = []
    i = data.find(b"II\xbc")
    while i >= 0:
        idxs.append(i)
        i = data.find(b"II\xbc", i + 3)
    out = []
    for k, st in enumerate(idxs):
        en = idxs[k + 1] if k + 1 < len(idxs) else len(data)
        p = os.path.join(outdir, f"{base}_{k}.jxr")
        with open(p, "wb") as f:
            f.write(data[st:en])
        out.append(p)
    return out


# ---- ATF(Gamma 变体: "ATF" + u24BE(bodyLen) + format + log2w + log2h + levels) ----
ATF_FORMAT = {0: "RGB888(RGBA)", 1: "RGBA8888", 2: "compressed(DXT1+JXR)",
              3: "raw compressed(DXT1)", 4: "compressed alpha(DXT5+JXR)",
              5: "raw compressed alpha(DXT5)", 0x0c: "lossy(DXT1+JXR)",
              0x0d: "lossy alpha(DXT5+JXR)"}


def parse_atf(main):
    if main[:3] != b"ATF":
        return None
    return {"body_len": int.from_bytes(main[3:6], "big"),
            "format": main[6], "width": 1 << main[7], "height": 1 << main[8],
            "levels": main[9], "main": main, "body": main[10:]}


def _u24(b, o):
    return (b[o] << 16) | (b[o + 1] << 8) | b[o + 2]


def atf_block_and_codec(atf):
    """返回 (codec, data)。两种头部版本:
       +16 处 u24 == 期望长度 -> 平台块(Android = ETC2/ETC1), 数据在 +19;
       +10 处 u24 == 期望长度 -> 旧变体(DXT), 数据在 +13。
    期望长度: ATF5 = w*h(8bpp), ATF3 = w*h/2(4bpp)。"""
    f, w, h, main = atf["format"], atf["width"], atf["height"], atf["main"]
    want = (w * h) if f == 5 else ((w * h) // 2 if f == 3 else 0)
    if want <= 0 or len(main) < 19:
        return None
    if _u24(main, 16) == want:
        return ("etc_dual" if f == 5 else "etc_rgb"), main[19:19 + want]
    if _u24(main, 10) == want:
        return ("dxt5" if f == 5 else "dxt1"), main[13:13 + want]
    return None


def _bgra_to_rgba(b):
    out = bytearray(b)
    for i in range(0, len(out), 4):
        out[i], out[i + 2] = out[i + 2], out[i]
    return bytes(out)


def _decode_etc_dual(data, w, h):
    """fmt5: 块是 (w × 2h) 的 ETC1/ETC2 —— 上半为颜色, 下半为 alpha。"""
    full = _t2d.decode_etc2(data, w, h * 2)      # 输出 BGRA
    out = bytearray(w * h * 4)
    for y in range(h):
        row_t = y * w
        row_b = (h + y) * w
        for x in range(w):
            ci = (row_t + x) * 4
            ai = (row_b + x) * 4
            o = (row_t + x) * 4
            out[o] = full[ci + 2]        # R
            out[o + 1] = full[ci + 1]    # G
            out[o + 2] = full[ci]        # B
            out[o + 3] = full[ai + 2]    # alpha 取自下半
    return bytes(out)


def atf_jxr_blocks(main):
    idxs = []
    i = main.find(b"II\xbc")
    while i >= 0:
        idxs.append(i)
        i = main.find(b"II\xbc", i + 3)
    return [main[st:(idxs[k + 1] if k + 1 < len(idxs) else len(main))]
            for k, st in enumerate(idxs)]


def atf_to_rgba(atf):
    """返回 (rgba, codec) 或 (None, 原因)。"""
    r = atf_block_and_codec(atf)
    if r is None:
        return None, f"atf-format-{atf['format']}(no block)"
    codec, data = r
    w, h = atf["width"], atf["height"]
    try:
        if codec == "dxt5":
            return decode_dxt5(data, w, h), "dxt5"
        if codec == "dxt1":
            return decode_dxt1(data, w, h), "dxt1"
        if _t2d is None:
            return None, "etc2 needs texture2ddecoder (uv run --with texture2ddecoder)"
        if codec == "etc_dual":
            return _decode_etc_dual(data, w, h), "etc-dual"
        if codec == "etc_rgb":
            return _bgra_to_rgba(_t2d.decode_etc2(data, w, h)), "etc2"
    except Exception as e:
        return None, f"decode error: {e}"


class TexFile:
    def __init__(self):
        self.head = CommonFileHead()
        self.index = [0] * 9
        self.legacy_info = None      # 古域2 等旧版 0x2711..0x2713 的 6*u32 头
        self.extra = b""
        self.main = b""

    # ---- 解析 ----
    @classmethod
    def parse(cls, data: bytes):
        self = cls()
        self.head, off = CommonFileHead.parse(data, 0)
        self.extra = data[off:off + self.head.extra_size]
        off += self.head.extra_size
        self.main = data[off:]
        if 0x2710 <= self.head.version <= 0x2713 and len(self.main) >= 24:
            # 旧纹理头: format, width, height, mipCount, width2, height2
            self.legacy_info = list(struct.unpack_from("<6I", self.main, 0))
            self.main = self.main[24:]
        elif self.head.version == 0x2715 and len(self.main) >= 40:
            # 仅见的 0x2715 地图纹理: 8B 前缀 + [w,h,format,mip,usedW,usedH] + 8B 尾部
            # (样本: map/_hash/00477af3.tex 1024x512 DXT1)
            w, h, f, mip = struct.unpack_from("<4I", self.main, 8)
            self.legacy_info = [f, w, h, mip, 0, 0]
            self.legacy_tail = 8
            self.main = self.main[40:]
        elif len(self.extra) >= 36:
            self.index = list(struct.unpack_from("<9I", self.extra, 0))
        return self

    @property
    def format(self):
        return self.legacy_info[0] if self.legacy_info else self.index[0]

    @property
    def storage(self):
        return 0 if self.legacy_info else self.index[1]

    @property
    def mips(self):
        return self.legacy_info[3] if self.legacy_info else self.index[5]

    @property
    def width(self):
        return self.legacy_info[1] if self.legacy_info else self.index[6]

    @property
    def height(self):
        return self.legacy_info[2] if self.legacy_info else self.index[7]

    def is_tex_magic(self):
        return self.head.type[:3] == b"tex" or self.head.type == MAGIC_TEX

    # ---- 常见图片魔数(用于非 .tex 载荷) ----
    @staticmethod
    def sniff(payload: bytes):
        if payload.startswith(b"\xff\xd8\xff"):
            return "jpg"
        if payload.startswith(b"\x89PNG"):
            return "png"
        if payload.startswith(b"BM"):
            return "bmp"
        if payload.startswith(b"ATF"):
            return "atf"
        if payload.startswith(b"WMPHOTO"):
            return "jxr"
        if payload.startswith(b"RIFF"):
            return "webp/riff"
        return None

    # ---- 原始像素 -> RGBA ----
    def first_level_rgba(self):
        """仅对未压缩常见格式返回 RGBA 字节, 否则 None。"""
        f, w, h = self.format, self.width, self.height
        if w == 0 or h == 0 or f in COMPRESSED:
            return None
        n = w * h
        bpp = BPP[f] if f < len(BPP) else 0
        need = n * bpp // 8
        src = self.main
        if self.head.version > 0x2711 and len(src) >= 4:
            src = src[4:]           # 每级 mip 前有 u32 长度前缀
        src = src[:need]
        if len(src) < need:
            return None
        if f == 3 and bpp == 32:            # RGBA/BGRA 32bpp
            return self._swap32(src)
        if f == 9 and bpp == 32:
            return self._swap32(src)
        if f == 2 and bpp == 24:            # RGB/BGR 24bpp
            out = bytearray(n * 4)
            for i in range(n):
                r, g, b = src[i * 3], src[i * 3 + 1], src[i * 3 + 2]
                out[i * 4:i * 4 + 4] = bytes((r, g, b, 255))
            return bytes(out)
        if f == 8 and bpp == 24:
            out = bytearray(n * 4)
            for i in range(n):
                b, g, r = src[i * 3], src[i * 3 + 1], src[i * 3 + 2]
                out[i * 4:i * 4 + 4] = bytes((r, g, b, 255))
            return bytes(out)
        if bpp == 16:                        # 4444 / 565
            out = bytearray(n * 4)
            for i in range(n):
                v = src[i * 2] | (src[i * 2 + 1] << 8)
                if f in (4, 10, 16, 26):
                    a = (v >> 12) & 0xF
                    r = (v >> 8) & 0xF
                    g = (v >> 4) & 0xF
                    b = v & 0xF
                    out[i * 4:i * 4 + 4] = bytes((r * 17, g * 17, b * 17, a * 17))
                else:                        # 565
                    r = (v >> 11) & 0x1F
                    g = (v >> 5) & 0x3F
                    b = v & 0x1F
                    out[i * 4:i * 4 + 4] = bytes((r * 255 // 31, g * 255 // 63,
                                                  b * 255 // 31, 255))
            return bytes(out)
        if f == 15 and bpp == 8:             # A8 / L8
            out = bytearray(n * 4)
            for i in range(n):
                v = src[i]
                out[i * 4:i * 4 + 4] = bytes((v, v, v, v))
            return bytes(out)
        return None

    @staticmethod
    def _swap32(src, bgra=True):
        """Gamma/Android 常把 32bpp 存成 BGRA, 这里统一转成 RGBA。
        若发现颜色通道顺序不对, 把 bgra 改成 False。"""
        out = bytearray(len(src))
        for i in range(0, len(src), 4):
            x, y, z, w = src[i], src[i + 1], src[i + 2], src[i + 3]
            out[i:i + 4] = bytes((z, y, x, w)) if bgra else bytes((x, y, z, w))
        return bytes(out)

    # ---- 旧版(0x2711..0x2713)纹理 ----
    # 格式:0=DXT1 1=DXT5 2=RGB24 3=RGBA32 4=RGB565 5=A4R4G4B4
    # mip: >=0x2712 每级前有 u32 压缩长度; 小于理论大小时是 16-bit 命令 RLE。
    LEGACY_BPP = {0: 4, 1: 8, 2: 24, 3: 32, 4: 16, 5: 16}
    LEGACY_BLOCK = {0: 8, 1: 16, 2: 3, 3: 4, 4: 2, 5: 2}

    @staticmethod
    def _rle_blocks(src, block, expect):
        """CStaticTexture::ReadMipData 的块 RLE。

        命令 u16:n = cmd & 0x7FFF;
          bit15=0 -> 读一个 block, 重复 n 次;
          bit15=1 -> 连续读 n 个 block。
        """
        out = bytearray()
        p = 0
        while p + 2 <= len(src) and len(out) < expect:
            cmd = src[p] | (src[p + 1] << 8)
            p += 2
            n = cmd & 0x7FFF
            if n == 0:
                continue
            if cmd & 0x8000:
                need = n * block
                out += src[p:p + need]
                p += need
            else:
                blk = src[p:p + block]
                p += block
                out += blk * n
        return bytes(out[:expect])

    def legacy_levels(self):
        """逐级返回 (w, h, data); 不完整时抛 ValueError。"""
        w, h = self.width, self.height
        bpp = self.LEGACY_BPP.get(self.format)
        block = self.LEGACY_BLOCK.get(self.format)
        if not bpp or w <= 0 or h <= 0:
            raise ValueError(f"legacy unsupported format {self.format} {w}x{h}")
        nlev = self.mips or 1
        pos = 0
        for _ in range(max(1, nlev)):
            expect = max(block or 1, (w * h * bpp) // 8)
            if self.head.version == 0x2715:
                # 0x2715 样本没有逐级 u32 长度; 整块可能是 RLE
                chunk = self._rle_blocks(self.main[pos:], block, expect)
                pos = len(self.main)
            elif self.head.version >= 0x2712:
                if pos + 4 > len(self.main):
                    raise ValueError("truncated mip size")
                size = struct.unpack_from("<I", self.main, pos)[0]
                pos += 4
                if size >= expect:
                    chunk = self.main[pos:pos + expect]
                    pos += expect
                else:
                    chunk = self._rle_blocks(self.main[pos:pos + size], block, expect)
                    pos += size
            else:
                chunk = self.main[pos:pos + expect]
                pos += expect
            if len(chunk) < expect:
                raise ValueError(f"truncated mip {w}x{h}: {len(chunk)}/{expect}")
            yield w, h, chunk
            w = max(1, w // 2)
            h = max(1, h // 2)

    def legacy_first_level_rgba(self):
        w, h, src = next(self.legacy_levels())
        f = self.format
        n = w * h
        if f == 0:
            return decode_dxt1(src, w, h)
        if f == 1:
            return decode_dxt5(src, w, h)
        out = bytearray(n * 4)
        if f == 2:                                   # D3DFMT_R8G8B8 -> BGR
            for i in range(n):
                b, g, r = src[i * 3], src[i * 3 + 1], src[i * 3 + 2]
                out[i * 4:i * 4 + 4] = bytes((r, g, b, 255))
            return bytes(out)
        if f == 3:                                   # A8R8G8B8 -> BGRA
            return self._swap32(src[:n * 4])
        if f == 4:                                   # R5G6B5
            for i in range(n):
                v = src[i * 2] | (src[i * 2 + 1] << 8)
                r = (v >> 11) & 0x1F
                g = (v >> 5) & 0x3F
                b = v & 0x1F
                out[i * 4:i * 4 + 4] = bytes((r * 255 // 31, g * 255 // 63,
                                              b * 255 // 31, 255))
            return bytes(out)
        if f == 5:                                   # A4R4G4B4
            for i in range(n):
                v = src[i * 2] | (src[i * 2 + 1] << 8)
                a = (v >> 12) & 0xF
                r = (v >> 8) & 0xF
                g = (v >> 4) & 0xF
                b = v & 0xF
                out[i * 4:i * 4 + 4] = bytes((r * 17, g * 17, b * 17, a * 17))
            return bytes(out)
        return None

    # ---- 写回 ----
    def build(self) -> bytes:
        self.extra = struct.pack("<9I", *self.index)
        self.head.extra_size = len(self.extra)
        if not self.head.type:
            self.head.type = MAGIC_TEX
        if self.head.version == 0:
            self.head.version = 0x2717
        return self.head.build() + self.extra + self.main


def convert_tex(data, outdir, base):
    """把一个 .tex 转成 PNG / JXR / 原始文件。返回 (kind, [输出路径...])。"""
    os.makedirs(outdir, exist_ok=True)
    t = TexFile.parse(data)
    if t.head.type[:3] != b"tex" and data[:4] != MAGIC_TEX:
        p = os.path.join(outdir, base + ".bin")
        with open(p, "wb") as f:
            f.write(data)
        return "non-tex", [p]
    sniff = t.sniff(t.main)
    if t.legacy_info:
        try:
            rgba = t.legacy_first_level_rgba()
        except Exception as e:
            p = os.path.join(outdir, base + ".bin")
            with open(p, "wb") as f:
                f.write(t.main)
            return f"legacy-error-{e.__class__.__name__}", [p]
        if rgba is None:
            p = os.path.join(outdir, base + ".bin")
            with open(p, "wb") as f:
                f.write(t.main)
            return f"legacy-format-{t.format}", [p]
        p = os.path.join(outdir, base + ".png")
        write_png(p, t.width, t.height, rgba)
        return {0: "dxt1", 1: "dxt5", 2: "rgb24", 3: "rgba32",
                4: "rgb565", 5: "a4r4g4b4"}.get(t.format, f"legacy-{t.format}"), [p]
    if t.storage == STORAGE_ATF or sniff == "atf":
        atf = parse_atf(t.main)
        if atf:
            rgba, codec = atf_to_rgba(atf)
            if rgba is not None:
                p = os.path.join(outdir, base + ".png")
                write_png(p, atf["width"], atf["height"], rgba)
                return codec, [p]
            blocks = atf_jxr_blocks(atf["main"])
            if blocks:
                paths = []
                for k, b in enumerate(blocks):
                    p = os.path.join(outdir, f"{base}_{k}.jxr")
                    with open(p, "wb") as f:
                        f.write(b)
                    paths.append(p)
                return "jxr", paths
        p = os.path.join(outdir, base + ".atf")
        with open(p, "wb") as f:
            f.write(t.main)
        return "atf", [p]
    if sniff in ("jpg", "png", "bmp", "jxr", "webp/riff"):
        ext = sniff.split("/")[0]
        p = os.path.join(outdir, base + "." + ext)
        with open(p, "wb") as f:
            f.write(t.main)
        return ext, [p]
    rgba = t.first_level_rgba()
    if rgba is not None:
        p = os.path.join(outdir, base + ".png")
        write_png(p, t.width, t.height, rgba)
        return "raw", [p]
    p = os.path.join(outdir, base + ".bin")
    with open(p, "wb") as f:
        f.write(t.main)
    return f"raw-format-{t.format}", [p]
