"""像素与 PNG 工具。

DXT 解码结果统一为 RGBA8888;PNG 编码只依赖标准库 `zlib`。
"""

import struct
import zlib


def write_png(path: str, w: int, h: int, rgba: bytes) -> None:
    if len(rgba) < w * h * 4:
        rgba = rgba + b"\x00" * (w * h * 4 - len(rgba))
    raw = b"".join(b"\x00" + rgba[y * w * 4:(y + 1) * w * 4] for y in range(h))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw, 6))
    png += chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)


def _rgb565(v):
    r = (v >> 11) & 0x1F
    g = (v >> 5) & 0x3F
    b = v & 0x1F
    return (r << 3 | r >> 2, g << 2 | g >> 4, b << 3 | b >> 2)


def decode_dxt1(data, w, h):
    out = bytearray(w * h * 4)
    bw, bh = max(1, (w + 3) // 4), max(1, (h + 3) // 4)
    p = 0
    for by in range(bh):
        for bx in range(bw):
            blk = data[p:p + 8]
            p += 8
            if len(blk) < 8:
                blk = blk + b"\x00" * (8 - len(blk))
            c0, c1 = struct.unpack_from("<HH", blk, 0)
            bits = struct.unpack_from("<I", blk, 4)[0]
            r0, g0, b0 = _rgb565(c0)
            r1, g1, b1 = _rgb565(c1)
            if c0 > c1:
                cp = [(r0, g0, b0, 255), (r1, g1, b1, 255),
                      ((2*r0+r1)//3, (2*g0+g1)//3, (2*b0+b1)//3, 255),
                      ((r0+2*r1)//3, (g0+2*g1)//3, (b0+2*b1)//3, 255)]
            else:
                cp = [(r0, g0, b0, 255), (r1, g1, b1, 255),
                      ((r0+r1)//2, (g0+g1)//2, (b0+b1)//2, 255), (0, 0, 0, 0)]
            for py in range(4):
                for px in range(4):
                    x, y = bx*4 + px, by*4 + py
                    if x >= w or y >= h:
                        continue
                    ci = (bits >> (2 * (4*py + px))) & 3
                    o = (y*w + x) * 4
                    out[o:o+4] = bytes(cp[ci])
    return bytes(out)


def decode_dxt5(data, w, h):
    out = bytearray(w * h * 4)
    bw, bh = max(1, (w + 3) // 4), max(1, (h + 3) // 4)
    p = 0
    for by in range(bh):
        for bx in range(bw):
            blk = data[p:p + 16]
            p += 16
            if len(blk) < 16:
                blk = blk + b"\x00" * (16 - len(blk))
            a0, a1 = blk[0], blk[1]
            abits = int.from_bytes(blk[2:8], "little")
            c0, c1 = struct.unpack_from("<HH", blk, 8)
            cbits = struct.unpack_from("<I", blk, 12)[0]
            ap = [a0, a1, 0, 0, 0, 0, 0, 0]
            if a0 > a1:
                for i in range(1, 7):
                    ap[1 + i] = ((7 - i) * a0 + i * a1) // 7
            else:
                for i in range(1, 5):
                    ap[1 + i] = ((5 - i) * a0 + i * a1) // 5
                ap[6], ap[7] = 0, 255
            r0, g0, b0 = _rgb565(c0)
            r1, g1, b1 = _rgb565(c1)
            if c0 > c1:
                cp = [(r0, g0, b0), (r1, g1, b1),
                      ((2*r0+r1)//3, (2*g0+g1)//3, (2*b0+b1)//3),
                      ((r0+2*r1)//3, (g0+2*g1)//3, (b0+2*b1)//3)]
            else:
                cp = [(r0, g0, b0), (r1, g1, b1),
                      ((r0+r1)//2, (g0+g1)//2, (b0+b1)//2), (0, 0, 0)]
            for py in range(4):
                for px in range(4):
                    x, y = bx*4 + px, by*4 + py
                    if x >= w or y >= h:
                        continue
                    ai = (abits >> (3 * (4*py + px))) & 7
                    ci = (cbits >> (2 * (4*py + px))) & 3
                    r, g, b = cp[ci]
                    o = (y*w + x) * 4
                    out[o:o+4] = bytes((r, g, b, ap[ai]))
    return bytes(out)
