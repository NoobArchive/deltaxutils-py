"""`CCommonFileHead` 与项目通用的文本读取工具。

结论来自 libShellClient.so(Gamma 引擎,ARM32):
  * Gamma::CCommonFileHead::ReadHead
      u32 type(4CC) / u32 version / u32 depCount
      dep[]: u32 tag; u32 nameLen; u16 nameLen[](UTF-16LE)
      u32 extraDataSize
"""

import struct


def decode_text(b: bytes) -> str:
    """Gamma 项目的文本编码很混乱: UTF-8 / UTF-16LE / GBK 都可能出现。"""
    if b.startswith(b"\xef\xbb\xbf"):
        return b[3:].decode("utf-8", "replace")
    if b.startswith(b"\xff\xfe"):
        return b[2:].decode("utf-16-le", "replace")
    if b.startswith(b"\xfe\xff"):
        return b[2:].decode("utf-16-be", "replace")
    try:
        return b.decode("utf-8")
    except UnicodeDecodeError:
        return b.decode("gbk", "replace")


class CCommonFileHead:
    def __init__(self):
        self.type = b""
        self.version = 0
        self.deps = []           # [(tag, name)]
        self.extra_size = 0

    @classmethod
    def parse(cls, data: bytes, off: int = 0):
        self = cls()
        self.type = data[off:off + 4]
        off += 4
        (self.version,) = struct.unpack_from("<I", data, off)
        off += 4
        (dep_count,) = struct.unpack_from("<I", data, off)
        off += 4
        for _ in range(dep_count):
            tag = data[off:off + 4]
            off += 4
            (name_count,) = struct.unpack_from("<I", data, off)
            off += 4
            names = []
            for _ in range(name_count):
                (cc,) = struct.unpack_from("<I", data, off)
                off += 4
                names.append(data[off:off + cc * 2].decode("utf-16-le", "replace"))
                off += cc * 2
            self.deps.append((tag, names))
        (self.extra_size,) = struct.unpack_from("<I", data, off)
        off += 4
        return self, off

    def build(self) -> bytes:
        out = bytearray()
        out += self.type
        out += struct.pack("<I", self.version)
        out += struct.pack("<I", len(self.deps))
        for tag, names in self.deps:
            out += tag
            out += struct.pack("<I", len(names))
            for name in names:
                b = name.encode("utf-16-le")
                out += struct.pack("<I", len(b) // 2)
                out += b
        out += struct.pack("<I", self.extra_size)
        return bytes(out)


def read_text_any(path):
    raw = open(path, "rb").read()
    # 先看 BOM;UTF-8 文件不能先按 UTF-16LE 解(会“成功”但全是乱码)
    if raw.startswith(b"\xff\xfe"):
        return raw[2:].decode("utf-16-le", "replace").lstrip("\ufeff")
    if raw.startswith(b"\xfe\xff"):
        return raw[2:].decode("utf-16-be", "replace").lstrip("\ufeff")
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8", "replace")
    # 无 BOM:含大量 0 字节才按 UTF-16LE,否则 UTF-8 → GBK
    sample = raw[:400]
    if sample.count(0) > max(8, len(sample) // 8):
        for enc in ("utf-16-le", "utf-16-be"):
            try:
                return raw.decode(enc).lstrip("\ufeff")
            except Exception:
                pass
    for enc in ("utf-8", "gbk"):
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return None


# 兼容旧名字(与 libShellClient 的 CCommonFileHead 对应)
CommonFileHead = CCommonFileHead
