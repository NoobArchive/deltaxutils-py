"""`.r` 资源包与 `filelist_<ver>.r`。

`.r` 是连续记录: [u32 length][length 字节原始数据]。
filelist 本身也是单记录 `.r`,内容是 TSV:
    <name>\t<col1>\t<col2>\r\n
col1 >= 0 表示包(通常是 `<dir>/<md5>.z`),之后若干“空列”行是该包的成员;
成员本地文件名 = 包名把结尾 `.z` 换成 `.r`。连续多个包行 = 同一逻辑包的分片。
"""

import fnmatch
import os
import struct

from .common import decode_text


def parse_package(data: bytes):
    entries = []
    problems = []
    off = 0
    while off + 4 <= len(data):
        (n,) = struct.unpack_from("<I", data, off)
        if off + 4 + n > len(data):
            problems.append({"offset": off, "declared": n,
                             "remaining": len(data) - off - 4})
            entries.append({"offset": off, "length": None,
                            "data": data[off + 4:]})
            off = len(data)
            break
        entries.append({"offset": off, "length": n,
                        "data": data[off + 4:off + 4 + n]})
        off += 4 + n
    return entries, off, problems


def build_package(blobs):
    out = bytearray()
    for b in blobs:
        out += struct.pack("<I", len(b))
        out += b
    return bytes(out)


def read_filelist_records(path):
    data = open(path, "rb").read()
    entries, _, problems = parse_package(data)
    text = b"".join(e["data"] for e in entries if e["data"] is not None)
    return text, problems


def parse_filelist(path):
    text, problems = read_filelist_records(path)
    s = decode_text(text)
    rows = []
    for line in s.split("\r\n"):
        if not line.strip():
            continue
        parts = line.split("\t")
        name = parts[0]
        c1 = parts[1].strip() if len(parts) > 1 else ""
        c2 = parts[2].strip() if len(parts) > 2 else ""
        rows.append((name, int(c1) if c1 not in ("", "-") else None,
                     int(c2) if c2 not in ("", "-") else None))

    # 分组规则(逆向 CPackageMgr::OnLoadFileList + CPackage::OnLoaded 得出):
    #   连续多个“包行”(col1>=0) = 同一逻辑包的多个分片(segment),
    #   其后的“空列行”(成员名)才是该包内的文件。
    #   分片在磁盘上是 <hash>.r,首片带 [u32 总长] 头,后续片无头,需按顺序拼接。
    packages, standalone = [], []
    pending, cur = [], None
    for name, c1, c2 in rows:
        if c1 is not None and c1 >= 0:
            if cur is not None:
                pending = [{"name": name, "size": c1, "csize": c2}]
                cur = None
            else:
                pending.append({"name": name, "size": c1, "csize": c2})
        else:
            if pending:
                cur = {"parts": pending, "members": [name]}
                packages.append(cur)
                pending = []
            elif cur is not None:
                cur["members"].append(name)
            else:
                standalone.append(name)
    for p in pending:
        packages.append({"parts": [p], "members": []})
    return {"rows": rows, "packages": packages, "plain": standalone,
            "problems": problems}


def r_path_from_z(package_name: str, assets_dir: str) -> str:
    """filelist 里的 <...>.z -> 本地 <...>.r。"""
    rel = package_name[:-2] + ".r" if package_name.endswith(".z") else package_name
    return os.path.join(assets_dir, rel.replace("/", os.sep))


def member_path(package_name: str, member: str) -> str:
    if "/" in member or "\\" in member:
        return member
    d = os.path.dirname(package_name)
    return f"{d}/{member}" if d else member


def load_package_bytes(assets_dir, pkg):
    """按顺序拼接一个逻辑包的所有分片 .r,返回 (bytes, error)。"""
    buf = bytearray()
    for part in pkg["parts"]:
        rp = r_path_from_z(part["name"], assets_dir)
        if not os.path.exists(rp):
            return None, f"missing: {part['name']} -> {rp}"
        with open(rp, "rb") as f:
            buf += f.read()
    return bytes(buf), None


CATEGORY_PREFIXES = {
    "config": ("config/",),
    "tex": ("gui/tex/", "role/tex/", "fx/tex/", "map/"),
    "sound": ("sound/",),
    "music": ("music/",),
    "video": ("video/",),
    "role": ("role/",),
    "lua": ("misc/ShellClientLua/", "misc/ShellCommonLua/"),
    "mat": ("mat/",),
}


def path_selected(rel, args):
    if getattr(args, "only", None):
        prefixes = CATEGORY_PREFIXES.get(args.only, ())
        low = rel.lower()
        if not any(low.startswith(px) for px in prefixes):
            return False
    for pat in getattr(args, "include", []) or []:
        if not fnmatch.fnmatch(rel.lower(), pat.lower()):
            return False
    for pat in getattr(args, "exclude", []) or []:
        if fnmatch.fnmatch(rel.lower(), pat.lower()):
            return False
    return True
