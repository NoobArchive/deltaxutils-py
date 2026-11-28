"""DeltaXUtils 旧版格式 CLI(`python -m deltaxutils.classes.cli_formats`)。

GammaRay 前端(`gammaray`)只使用这里的解析函数;命令行保留用于逆向调试。
"""

import argparse
import collections
import json
import math
import os
import random
import struct
import sys
import zlib

from .common import CommonFileHead
from .eft import _safe, parse_eft_file
from .eqp import _find_models_root, _pick, _read_tab, _skin_row, parse_eqp, parse_eqp_names
from .gui import _find_tex, _parse_bg_color, gui_to_json, load_gui_dictionary, parse_gui, render_gui
from .imaging import write_png
from .mtr import parse_mtr_file
from .package import (
    CATEGORY_PREFIXES,
    build_package,
    load_package_bytes,
    member_path,
    parse_filelist,
    parse_package,
    path_selected,
    r_path_from_z,
)
from .tex import (
    ATF_FORMAT,
    BPP,
    COMPRESSED,
    FORMAT_GUESS,
    LEGACY_FORMAT_GUESS,
    MAGIC_TEX,
    STORAGE_ATF,
    TexFile,
    atf_jxr_blocks,
    atf_to_rgba,
    convert_tex,
    extract_jxr,
    parse_atf,
)


def cmd_tex_batch(args):
    stats = collections.Counter()
    total = 0
    for root, _, files in os.walk(args.srcdir):
        for fn in files:
            if not fn.lower().endswith(".tex"):
                continue
            src = os.path.join(root, fn)
            try:
                with open(src, "rb") as f:
                    data = f.read()
                if data[:4] != MAGIC_TEX:
                    continue
                rel = os.path.relpath(src, args.srcdir)
                outdir = os.path.join(args.outdir, os.path.dirname(rel))
                kind, paths = convert_tex(data, outdir, os.path.splitext(fn)[0])
                stats[kind] += 1
                total += 1
            except Exception as e:
                stats["ERROR"] += 1
                print(f"  !! {src}: {e}")
    print(f"共处理 {total} 个 .tex -> {args.outdir}")
    for k, v in stats.most_common():
        print(f"   {k:24} {v}")


def cmd_deps(args):
    """解析 .eqp/.ams 的依赖(模型/材质)名称,输出关系图。"""
    out = []

    def head_deps(path, label, skip=0):
        data = open(path, "rb").read()[skip:]
        if len(data) < 16:
            return None
        try:
            h, _ = CommonFileHead.parse(data, 0)
        except Exception:
            return None
        t = h.type.rstrip(b"\x00").decode("latin1")
        return {"file": label, "type": t, "version": hex(h.version),
                "deps": [{"tag": tg.rstrip(b"\x00").decode("latin1"),
                          "names": list(nms)} for tg, nms in h.deps]}

    for root, _, files in os.walk(args.dir):
        for fn in files:
            p = os.path.join(root, fn)
            rel = os.path.relpath(p, args.dir)
            low = fn.lower()
            if low.endswith(".eqp"):
                names = parse_eqp_names(open(p, "rb").read())
                out.append({"file": rel, "type": "eqp",
                            "deps": [{"tag": "ams", "names": names}]})
            elif low.endswith(".ams"):
                info = head_deps(p, rel)
                if info:
                    out.append(info)

    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(f"解析 {len(out)} 个模型/装备文件 -> {args.out}")
    for e in out[:12]:
        deps = ", ".join(f"{d['tag']}=[{','.join(d['names'])}]" for d in e["deps"])
        print(f"  {e['file']}  ({e['type']})  [{deps}]")


def cmd_tex_info(args):
    t = TexFile.parse(open(args.tex, "rb").read())
    info = {
        "file": args.tex,
        "size": os.path.getsize(args.tex),
        "head": {
            "type": t.head.type.rstrip(b"\x00").decode("latin1"),
            "version": hex(t.head.version),
            "dep_count": len(t.head.deps),
            "extra_size": t.head.extra_size,
        },
        "index": t.index,
        "legacy_info": t.legacy_info,
        "legacy_format": (LEGACY_FORMAT_GUESS.get(t.format)
                          if t.legacy_info else None),
        "format": t.format,
        "format_guess": FORMAT_GUESS.get(t.format),
        "bpp": BPP[t.format] if t.format < len(BPP) else None,
        "compressed": t.format in COMPRESSED,
        "storage": t.storage,
        "storage_guess": "ATF/compressed container" if t.storage == 4 else "raw",
        "width": t.width,
        "height": t.height,
        "mip_count": t.mips,
        "main_size": len(t.main),
        "main_magic": t.sniff(t.main),
    }
    print(json.dumps(info, indent=2, ensure_ascii=False))


def cmd_tex_unpack(args):
    data = open(args.tex, "rb").read()
    t = TexFile.parse(data)
    os.makedirs(args.outdir, exist_ok=True)
    base = os.path.splitext(os.path.basename(args.tex))[0]
    meta = {
        "type": t.head.type.rstrip(b"\x00").decode("latin1"),
        "version": hex(t.head.version),
        "index": t.index,
        "format": t.format,
        "format_guess": FORMAT_GUESS.get(t.format),
        "storage": t.storage,
        "width": t.width,
        "height": t.height,
        "mip_count": t.mips,
    }
    with open(os.path.join(args.outdir, base + ".meta.json"), "w",
              encoding="utf-8") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)

    sniff = t.sniff(t.main)
    if t.storage == STORAGE_ATF or sniff == "atf":
        with open(os.path.join(args.outdir, base + ".atf"), "wb") as f:
            f.write(t.main)
        atf = parse_atf(t.main)
        kind = "ATF"
        if atf:
            kind = f"ATF fmt={atf['format']}({ATF_FORMAT.get(atf['format'], '?')}) " \
                   f"{atf['width']}x{atf['height']} lv={atf['levels']}"
            rgba, codec = atf_to_rgba(atf)
            if rgba is not None:
                out = os.path.join(args.outdir, base + ".png")
                write_png(out, atf["width"], atf["height"], rgba)
                print(f"[{kind} -> {codec}] {out}")
                return
        # 非 DXT 路径: 按 ATF 块抽取 JPEG-XR
        jxrs = []
        if atf:
            for k, b in enumerate(atf_jxr_blocks(atf["main"])):
                p = os.path.join(args.outdir, f"{base}_{k}.jxr")
                with open(p, "wb") as f:
                    f.write(b)
                jxrs.append(p)
        if not jxrs:
            jxrs = extract_jxr(t.main, args.outdir, base)
        if jxrs:
            print(f"[{kind}] 已抽取 {len(jxrs)} 个 JPEG-XR: " + ", ".join(
                os.path.basename(p) for p in jxrs))
        else:
            print(f"[{kind}] 原始 ATF 已写出: {base}.atf  ({len(t.main)} bytes)")
    elif sniff in ("jpg", "png", "bmp", "jxr", "webp/riff"):
        out = os.path.join(args.outdir, base + "." + sniff.split("/")[0])
        open(out, "wb").write(t.main)
        print(f"[图片 {sniff}] {out}  ({len(t.main)} bytes)")
    elif t.format in COMPRESSED:
        out = os.path.join(args.outdir, base + ".bin")
        open(out, "wb").write(t.main)
        print(f"[块压缩 format={t.format}] 原始数据已写出: {out}  ({len(t.main)} bytes)")
    else:
        rgba = t.first_level_rgba()
        if rgba:
            out = os.path.join(args.outdir, base + ".png")
            write_png(out, t.width, t.height, rgba)
            print(f"[原始像素 format={t.format} {t.width}x{t.height}] {out}")
        else:
            out = os.path.join(args.outdir, base + ".bin")
            open(out, "wb").write(t.main)
            print(f"[未知 format={t.format}] 原始数据已写出: {out}")


def cmd_tex_pack(args):
    payload = open(args.payload, "rb").read()
    t = TexFile()
    t.head.type = MAGIC_TEX
    t.head.version = 0x2717
    t.index = [args.format, args.storage, args.width, args.height, 0,
               args.mips, args.width, args.height, 0]
    t.main = payload
    open(args.out, "wb").write(t.build())
    print(f"已写出 {args.out}  ({os.path.getsize(args.out)} bytes)")


def cmd_fl_list(args):
    fl = parse_filelist(args.filelist)
    print(f"name={args.filelist}")
    print(f"rows={len(fl['rows'])}  logical_packages={len(fl['packages'])}  "
          f"plain={len(fl['plain'])}")
    for p in fl["packages"][: args.limit]:
        names = ",".join(pt["name"].split("/")[-1] for pt in p["parts"][:3])
        extra = "" if len(p["parts"]) <= 3 else f" (+{len(p['parts']) - 3})"
        print(f"  pkg parts={len(p['parts'])} [{names}{extra}]  "
              f"members={len(p['members'])}")
        for m in p["members"][:6]:
            print(f"      - {m}")
        if len(p["members"]) > 6:
            print(f"      ... (+{len(p['members']) - 6})")
    if fl["plain"]:
        print("  standalone:", ", ".join(fl["plain"][:10]))


def cmd_fl_verify(args):
    assets = args.assets
    fl_path = os.path.join(assets, args.filelist) if not os.path.isabs(args.filelist) \
        else args.filelist
    fl = parse_filelist(fl_path)
    ok = bad = missing = size_bad = 0
    for p in fl["packages"]:
        data, err = load_package_bytes(assets, p)
        if err:
            missing += 1
            print(f"  [缺失] {err}")
            continue
        for part in p["parts"]:
            rp = r_path_from_z(part["name"], assets)
            if os.path.exists(rp) and os.path.getsize(rp) != part["size"]:
                size_bad += 1
                print(f"  [SIZE] {part['name']} expected={part['size']} "
                      f"actual={os.path.getsize(rp)}")
        entries, end, problems = parse_package(data)
        nrec, nmem = len(entries), len(p["members"])
        flag = "OK" if (nrec == nmem and not problems) else "MISMATCH"
        if flag == "OK":
            ok += 1
        else:
            bad += 1
        if flag != "OK" or args.verbose:
            label = p["parts"][0]["name"].split("/")[-1]
            print(f"  [{flag}] {label} parts={len(p['parts'])} joined={len(data)} "
                  f"records={nrec} members={nmem} problems={problems}")
    print(f"ok={ok} mismatch={bad} missing={missing} size_mismatch={size_bad}")


def cmd_unpack(args):
    assets, outdir = args.assets, args.outdir
    fl_path = args.filelist if os.path.isabs(args.filelist) \
        else os.path.join(assets, args.filelist)
    fl = parse_filelist(fl_path)
    os.makedirs(outdir, exist_ok=True)
    unsupported_dir = os.path.join(outdir, "_unsupported")
    count = skipped = 0
    warnings = []
    for p in fl["packages"]:
        data, err = load_package_bytes(assets, p)
        if err:
            skipped += 1
            warnings.append(f"{p['parts'][0]['name']}\tmissing\t{err}")
            continue
        entries, end, problems = parse_package(data)
        if problems and not args.keep_partial:
            skipped += 1
            os.makedirs(unsupported_dir, exist_ok=True)
            dst = os.path.join(unsupported_dir,
                               p["parts"][0]["name"][:-2] + ".r")
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            open(dst, "wb").write(data)
            warnings.append(f"{p['parts'][0]['name']}\tparse_problem\t"
                            f"joined={len(data)}\t{problems[:1]}")
            continue
        base = p["parts"][0]["name"]
        for i, e in enumerate(entries):
            if i < len(p["members"]):
                rel = member_path(base, p["members"][i])
            else:
                rel = os.path.splitext(base)[0] + f"_{i}.bin"
            if not path_selected(rel, args):
                continue
            dst = os.path.join(outdir, rel.replace("/", os.sep))
            os.makedirs(os.path.dirname(dst) or ".", exist_ok=True)
            open(dst, "wb").write(e["data"])
            count += 1
    for name in fl["plain"]:
        if not path_selected(name, args):
            continue
        src = os.path.join(assets, name.replace("/", os.sep))
        if os.path.exists(src):
            dst = os.path.join(outdir, name.replace("/", os.sep))
            os.makedirs(os.path.dirname(dst) or ".", exist_ok=True)
            open(dst, "wb").write(open(src, "rb").read())
            count += 1
    if warnings:
        with open(os.path.join(outdir, "_unsupported.txt"), "w",
                  encoding="utf-8") as f:
            f.write("\n".join(warnings))
        print(f"注意: {skipped} 个包无法解析, 清单见 _unsupported.txt")
    print(f"已解包 {count} 个文件 -> {outdir}")


def cmd_r_unpack(args):
    data = b"".join(open(f, "rb").read() for f in args.rfile)
    entries, end, problems = parse_package(data)
    os.makedirs(args.outdir, exist_ok=True)
    base = os.path.splitext(os.path.basename(args.rfile[0]))[0]
    for i, e in enumerate(entries):
        name = args.names[i] if args.names and i < len(args.names) else f"{base}_{i}.bin"
        open(os.path.join(args.outdir, name), "wb").write(e["data"])
        print(f"  [{i}] len={e['length']} -> {name}")
    if problems:
        print("  警告: 存在无法完整解析的记录(需更多分片拼接):", problems)


def cmd_r_pack(args):
    blobs = [open(f, "rb").read() for f in args.files]
    open(args.out, "wb").write(build_package(blobs))
    print(f"已写出 {args.out}  ({os.path.getsize(args.out)} bytes, {len(blobs)} 条记录)")


def cmd_r_types(args):
    data = b"".join(open(f, "rb").read() for f in args.rfile)
    entries, end, problems = parse_package(data)
    for i, e in enumerate(entries):
        d = e["data"] or b""
        fourcc = d[:4]
        disp = "".join(chr(b) if 32 <= b < 127 else "." for b in fourcc)
        ver = struct.unpack_from("<I", d, 4)[0] if len(d) >= 8 else 0
        dep = struct.unpack_from("<I", d, 8)[0] if len(d) >= 12 else 0
        extra = struct.unpack_from("<I", d, 12)[0] if len(d) >= 16 else 0
        note = ""
        if fourcc[:3] in (b"tex", b"anf", b"ans", b"ams", b"mtr"):
            note = "(CCommonFileHead: type/version/depCount/extraDataSize)"
        print(f'[{i}] size={len(d):>7} type={fourcc!r} [{disp}] '
              f'ver={ver:#x} depCount={dep} extra={extra} {note}')
    if problems:
        print("  警告:", problems)


def cmd_gui_info(args):
    g = parse_gui(args.gui)
    texs = g["deps"].get("tex", [])
    print(f"{args.gui}: version={hex(g['version'])} extra={g['extra_size']} "
          f"exact={g['exact']} texDeps={len(texs)}")
    for t in texs:
        print(f"  tex: {t}")

    def walk(it, depth=0):
        x, y, w, h = it["f"][1], it["f"][2], it["f"][3], it["f"][4]
        print("  " * depth + f"[{it['class']}] {it['name']!r} rect=({x},{y},{w},{h}) "
              f"skin={it['skin']!r}" +
              (f" more={it['more']}" if any(it["more"]) else "") +
              (f" s24={it['s24']!r}" if it["s24"] else "") +
              (f" s25={it['s25']!r}" if it["s25"] else ""))
        for ch in it["children"]:
            print("  " * (depth + 1) + f"sub rect={ch.get('rect')}")
            for lst in ch["lists"]:
                for st in lst["states"]:
                    ti = st["tex"]
                    tn = texs[ti] if ti < len(texs) else f"<{ti}>"
                    print("  " * (depth + 2) +
                          f"state tex={os.path.basename(tn)} src={[round(v, 1) for v in st['uv']]} "
                          f"dst={[round(v, 1) for v in st['dst']]} a={st['alpha']}")
        for nm, sub in it["windows"]:
            print("  " * (depth + 1) + f"window {nm!r}")
            walk(sub, depth + 2)

    walk(g["tree"])
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(g, f, ensure_ascii=False, indent=1)
        print(f"-> {args.json}")


def cmd_gui_json(args):
    """导出 gamma2godot 的 `data/gui/*.json` 模型(单文件或目录)。"""
    src = args.src
    if os.path.isdir(src):
        outdir = args.out
        os.makedirs(outdir, exist_ok=True)
        ok = bad = 0
        for root, _, files in os.walk(src):
            for fn in sorted(files):
                if not fn.lower().endswith(".gui"):
                    continue
                path = os.path.join(root, fn)
                rel = os.path.relpath(path, src)
                dst = os.path.join(outdir, os.path.splitext(rel)[0] + ".json")
                os.makedirs(os.path.dirname(dst) or ".", exist_ok=True)
                try:
                    doc = gui_to_json(parse_gui(path))
                    with open(dst, "w", encoding="utf-8") as f:
                        json.dump(doc, f, ensure_ascii=False, indent=args.indent)
                    ok += 1
                except Exception as e:
                    print(f"  [err] {rel}: {e}")
                    bad += 1
        print(f"gui-json: ok={ok} failed={bad} -> {outdir}")
        return
    dst = args.out
    if os.path.isdir(dst) or dst.lower().endswith(os.sep):
        os.makedirs(dst, exist_ok=True)
        dst = os.path.join(dst, os.path.splitext(os.path.basename(src))[0] + ".json")
    os.makedirs(os.path.dirname(dst) or ".", exist_ok=True)
    doc = gui_to_json(parse_gui(src))
    with open(dst, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=args.indent)
    print(f"{src} -> {dst} (windows={len(doc['window']['children'])})")


def cmd_gui_render(args):
    g = parse_gui(args.gui)
    texts = load_gui_dictionary(args.config) if args.config else {}
    try:
        W, H, st = render_gui(g, args.tex_root, args.out, texts=texts,
                              bg=_parse_bg_color(getattr(args, "bg", "transparent")),
                              flip_uv=not args.no_uv_flip,
                              first_sibling_only=not args.all_windows,
                              apply_rotation=args.rotation,
                              hide_windows=set(args.hide_window),
                              tile_wrap=args.wrap_tile,
                              widget_bg=getattr(args, "widget_bg", True))
    except ImportError:
        print("需要 Pillow: uv run --with pillow python gamma_formats.py gui-render ...")
        return
    print(f"{args.gui} -> {args.out}  {W}x{H}  exact={g['exact']}  "
          f"states={st['states']} drawn={st['drawn']} solid={st.get('solid', 0)} "
          f"wrapped={st['wrapped']} "
          f"flipped={st.get('flipped', 0)} rotated={st.get('rotated', 0)} "
          f"tiled={st.get('tiled', 0)} hidden={st.get('hidden_windows', 0)} "
          f"skipped={st['skipped']} texts={st['texts']}")


def cmd_gui_batch(args):
    os.makedirs(args.outdir, exist_ok=True)
    texts = load_gui_dictionary(args.config) if args.config else {}
    if texts:
        print(f"字典 {len(texts)} 条 ({args.config})")
    ok = bad = 0
    drawn = total = wrapped = tcount = flipped = rotated = hidden = tiled = solid = 0
    for r, _, fs in os.walk(args.dir):
        for f in sorted(fs):
            if not f.lower().endswith(".gui"):
                continue
            src = os.path.join(r, f)
            rel = os.path.relpath(src, args.dir)
            out = os.path.join(args.outdir, os.path.splitext(rel)[0] + ".png")
            os.makedirs(os.path.dirname(out), exist_ok=True)
            try:
                g = parse_gui(src)
                W, H, st = render_gui(
                    g, args.tex_root, out, texts=texts,
                    bg=_parse_bg_color(getattr(args, "bg", "transparent")),
                    widget_bg=getattr(args, "widget_bg", True))
                drawn += st["drawn"]
                total += st["states"]
                wrapped += st["wrapped"]
                tcount += st["texts"]
                flipped += st.get("flipped", 0)
                rotated += st.get("rotated", 0)
                hidden += st.get("hidden_windows", 0)
                tiled += st.get("tiled", 0)
                solid += st.get("solid", 0)
                if not args.quiet:
                    print(f"  [ok] {rel} {W}x{H} exact={g['exact']} "
                          f"drawn={st['drawn']}/{st['states']} text={st['texts']}")
                ok += 1
            except ImportError:
                print("需要 Pillow: uv run --with pillow ...")
                return
            except Exception as e:
                print(f"  [err] {rel}: {e}")
                bad += 1
    print(f"done: ok={ok} failed={bad}  states={total} drawn={drawn} "
          f"solid={solid} wrapped={wrapped} flipped={flipped} rotated={rotated} "
          f"tiled={tiled} hidden={hidden} texts={tcount}")


def cmd_mtr_info(args):
    info = parse_mtr_file(args.mtr)
    print(f"{args.mtr}: version={hex(info['version'])} extra={info['extra_size']} "
          f"exact={info['exact']}")
    for tag, names in info["deps"].items():
        print(f"  dep {tag}: {names}")
    if info["shaderOverride"]:
        print(f"  shaderOverride={info['shaderOverride']!r}")
    print(f"  alphaBlend={info['alphaBlendEnable']} src={info['srcBlendName']} "
          f"dest={info['destBlendName']} alpharef={info['alpharef']} "
          f"alphaCutoff={info['alphaCutoff']:.3f} "
          f"zTest={info['zTestEnable']} zWrite={info['zWrite']} "
          f"zFunc={info['zTestFunc']} cull={info['cull']} "
          f"doubleSided={info['doubleSided']} alphaMode={info['alphaMode']}")
    d = info["diffuse_rgba"]
    print(f"  diffuse=#{d[0]:02X}{d[1]:02X}{d[2]:02X}{d[3]:02X} "
          f"factor={[round(v, 3) for v in info['factor']]} "
          f"sharp={info['specularSharp']} "
          f"specular={info['specularEnabled']} emissive={info['emissiveEnabled']}")
    print(f"  legacy: zWrite={info['legacyZWrite']} "
          f"b158={info['legacy158']} b160={info['legacy160']} "
          f"(SMaterial 之外,不进入 GLB)")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(info, f, ensure_ascii=False, indent=1)
        print(f"-> {args.json}")


def cmd_eft_info(args):
    info = parse_eft_file(args.eft)
    print(f"{args.eft}: version={hex(info['version'])}")
    for tag, names in info["deps"].items():
        print(f"  dep {tag}: {len(names)} 个")
        for n in names:
            if n:
                print(f"     {n}")
    print(f"  props {len(info['props'])} 个")
    for p in info["props"]:
        cnt = collections.Counter(u.get("typeName") for u in p.get("unit_details", []))
        tdesc = ", ".join(f"{n}×{c}" for n, c in cnt.items())
        print(f"  [{p['name']}] dur={p.get('dur', 0)}ms units={p.get('units', 0)} "
              f"pos={[round(v, 2) for v in p.get('pos', [])]} "
              f"rot={[round(v, 2) for v in p.get('rot', [])]} "
              f"unitBlob={p.get('unit_bytes', 0)}B exact={p.get('unit_exact')}"
              + (f" types=[{tdesc}]" if tdesc else "")
              + (f" err={p['unit_error']}" if p.get("unit_error") else ""))
        if p.get("strs"):
            print(f"      strs={[_safe(s) for s in p['strs']]}")
        if args.units:
            for u in p.get("unit_details", []):
                props = u.get("props") or {}
                txt = ", ".join(f"{k}={v}" for k, v in list(props.items())[:10])
                print(f"      - {u['typeName']}: {txt}")
        if p.get("strings"):
            print(f"      refs={[_safe(s) for s in p['strings'][:8]]}")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(info, f, ensure_ascii=False, indent=1)
        print(f"-> {args.json}")


def cmd_eft_preview(args):
    """把 `.eft` 的每个 prop/unit 画成结构预览卡(粗略粒子云 + 贴图 + 语义属性)。"""
    from PIL import Image, ImageDraw, ImageFont
    info = parse_eft_file(args.eft)
    tex_names = info["deps"].get("tex", [])
    font_path = None
    for cand in (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf"):
        if os.path.exists(cand):
            font_path = cand
            break
    try:
        font = ImageFont.truetype(font_path, 15) if font_path else ImageFont.load_default()
        small = ImageFont.truetype(font_path, 12) if font_path else ImageFont.load_default()
    except Exception:
        font = small = ImageFont.load_default()

    W = 1120
    row_h = 230
    H = max(row_h, len(info["props"]) * row_h)
    canvas = Image.new("RGBA", (W, H), (22, 26, 34, 255))
    d = ImageDraw.Draw(canvas)

    def tex_img(idx):
        if idx is None or idx < 0 or idx >= len(tex_names):
            return None
        p = _find_tex(args.tex_root, tex_names[idx], {})
        if not p:
            return None
        try:
            return Image.open(p).convert("RGBA")
        except Exception:
            return None

    for row, prop in enumerate(info["props"]):
        y0 = row * row_h
        d.rectangle([8, y0 + 6, W - 8, y0 + row_h - 6], fill=(30, 36, 48, 255),
                    outline=(70, 84, 104, 255))
        d.text((18, y0 + 12), f"{prop['name']}   {prop.get('dur', 0)}ms   "
               f"units={prop.get('units', 0)}", font=font, fill=(230, 236, 245, 255))
        x = 18
        for u in prop.get("unit_details", [])[:4]:
            cw, ch = 260, 180
            cy = y0 + 40
            d.rectangle([x, cy, x + cw - 8, cy + ch], fill=(24, 30, 40, 255),
                        outline=(58, 70, 88, 255))
            d.text((x + 8, cy + 6), u["typeName"], font=small, fill=(255, 220, 130, 255))
            # 第一个贴图
            tex_idx = None
            for ti in u.get("textures", []):
                if 0 <= ti < len(tex_names):
                    tex_idx = ti
                    break
            img = tex_img(tex_idx)
            box = 96
            if img is not None:
                im = img.copy()
                im.thumbnail((box, box), Image.LANCZOS)
                canvas.alpha_composite(im, (x + 8, cy + 26 + (box - im.height) // 2))
            else:
                d.rectangle([x + 8, cy + 26, x + 8 + box, cy + 26 + box],
                            fill=(52, 64, 82, 255))
            # 粗略粒子云:用语义字段的尺寸/速度/数量
            props = u.get("props") or {}
            if u["typeName"] == "CParticleSystem" and img is not None:
                rng = random.Random(zlib.crc32(
                    (prop["name"] + str(u.get("id", 0))).encode("utf-8")))
                cnt_v = props.get("每次发射粒子数") or [0, 20, 0]
                cnt = max(4, min(60, int(max(abs(v) for v in cnt_v) or 20)))
                size_v = props.get("最小尺寸") or [8, 8, 8]
                base = max(6, min(26, int(max(abs(v) for v in size_v) or 12)))
                cx, cyy = x + 8 + box // 2, cy + 26 + box // 2
                for _ in range(cnt):
                    ang = rng.uniform(0, math.tau)
                    dist = rng.uniform(0, 42)
                    sz = rng.randint(max(4, base // 2), base + 6)
                    px = int(cx + math.cos(ang) * dist) - sz // 2
                    py = int(cyy + math.sin(ang) * dist) - sz // 2
                    pim = img.copy()
                    pim.thumbnail((sz, sz), Image.LANCZOS)
                    a = rng.randint(70, 200)
                    pim.putalpha(pim.getchannel("A").point(lambda v: v * a // 255))
                    canvas.alpha_composite(pim, (px, py))
            # 语义属性(最多 5 行)
            tx = x + 112
            ty = cy + 28
            lines = 0
            for k, v in props.items():
                if lines >= 5:
                    break
                if isinstance(v, list):
                    vs = "[" + ",".join(f"{z:.1f}" if isinstance(z, float) else str(z)
                                        for z in v[:3]) + "]"
                elif isinstance(v, float):
                    vs = f"{v:.2f}"
                else:
                    vs = str(v)
                s = f"{k}: {vs}"
                if len(s) > 26:
                    s = s[:25] + "…"
                d.text((tx, ty), s, font=small, fill=(190, 202, 218, 255))
                ty += 18
                lines += 1
            x += cw
    canvas.save(args.out)
    print(f"{args.eft} -> {args.out}  props={len(info['props'])}")


def cmd_eft_tex(args):
    """把一个 `.eft` 用到的贴图拼成联络表(需要 Pillow)。"""
    from PIL import Image, ImageDraw
    info = parse_eft_file(args.eft)
    names = [n for n in info["deps"].get("tex", []) if n]
    imgs = []
    for n in names:
        base = os.path.splitext(os.path.basename(n))[0]
        p = _find_tex(args.tex_root, n, {})
        if p:
            imgs.append((base, p))
    if not imgs:
        print("没有找到贴图")
        return
    cell, pad, cols = 160, 10, 6
    rows = (len(imgs) + cols - 1) // cols
    W = cols * cell + (cols + 1) * pad
    H = rows * (cell + 20) + (rows + 1) * pad
    sheet = Image.new("RGBA", (W, H), (20, 24, 30, 255))
    d = ImageDraw.Draw(sheet)
    for k, (nm, p) in enumerate(imgs):
        r, c = divmod(k, cols)
        im = Image.open(p).convert("RGBA")
        im.thumbnail((cell, cell), Image.LANCZOS)
        x = pad + c * (cell + pad)
        y = pad + r * (cell + 20 + pad)
        sheet.alpha_composite(im, (x + (cell - im.width) // 2, y))
        d.text((x + 2, y + cell + 3), nm[:24], fill=(200, 210, 220, 255))
    sheet.save(args.out)
    print(f"{args.eft} -> {args.out}  贴图 {len(imgs)} 张")


def cmd_skins(args):
    """导出皮肤表:equip.txt + fusion.txt + 未实装的 p_* 模型。

    新 schema 同时给三套标识:
      id        = 模型文件名 stem(如 p_001 / p_004_a / l_p_001a)
      legacy_id = 原表 nID(equip 1..35 / fusion 1001..1053)
      key       = 本地化字典键(0b04xxxx / 0b06xxxx)
    """
    _hdr, eq = _read_tab(args.equip)
    if not eq:
        print("读取失败")
        return
    eqdir = os.path.dirname(os.path.abspath(args.equip))
    if args.config:
        cfg = args.config
    elif os.path.isdir(os.path.join(eqdir, "dictionary")):
        cfg = eqdir
    elif os.path.isdir(os.path.join(os.path.dirname(eqdir), "dictionary")):
        cfg = os.path.dirname(eqdir)
    else:
        cfg = os.path.dirname(eqdir)
    dic = load_gui_dictionary(cfg) if os.path.isdir(cfg) else {}
    out = []
    for r in eq:
        out.append(_skin_row(r, _pick(r, "nID", "ID"), r.get("szModel", ""),
                             r.get("szAni", ""), dic, "equip"))

    fpath = args.fusion or os.path.normpath(
        os.path.join(os.path.dirname(args.equip), "fusion.txt"))
    if os.path.exists(fpath):
        _h2, fus = _read_tab(fpath)
        for r in fus:
            out.append(_skin_row(r, r.get("nID"), r.get("szModel", ""),
                                 r.get("szAni", ""), dic, "fusion", True))

    if not args.registered_only:
        mroot = args.models_root or _find_models_root(args.equip)
        used = {os.path.splitext(os.path.basename(r["model"]))[0]
                for r in out if r.get("model")}
        if mroot and os.path.isdir(mroot):
            for f in sorted(os.listdir(mroot)):
                if not f.lower().endswith(".ams"):
                    continue
                stem = os.path.splitext(f)[0]
                if not stem.startswith("p_") or stem in used:
                    continue
                ani = os.path.join(os.path.dirname(mroot), "ani", stem + ".ans")
                if not os.path.exists(ani) and stem.endswith("_a"):
                    alt = os.path.join(os.path.dirname(mroot), "ani", "bind.ans")
                    ani = alt if os.path.exists(alt) else ani
                out.append(_skin_row(
                    {}, stem, f"role/mod/{f}",
                    ("role/ani/" + os.path.basename(ani)) if os.path.exists(ani) else "",
                    dic, "model"))

    for i, r in enumerate(out):
        r["order"] = i
    counts = {}
    for r in out:
        counts[r["source"]] = counts.get(r["source"], 0) + 1
    print(f"{args.equip}: {len(out)} 个皮肤 " +
          " ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    print(f"{'order':>5} {'id':14s} {'legacy':>6} {'src':6s} {'name':16s} {'model':28s}")
    for r in out:
        print(f"{r['order']:>5} {r['id']:14s} {r['legacy_id']!s:>6} "
              f"{r['source']:6s} {r['name'][:16]:16s} {os.path.basename(r['model']):28s}")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
        print(f"-> {args.json}")


def cmd_eqp(args):
    """完整解析 `.eqp`(装备名 → 动画/部件/特效/皮肤套装)。"""
    data = open(args.eqp, "rb").read()
    try:
        info = parse_eqp(data)
    except Exception:
        info = None
    if info is None:
        raise SystemExit("not a complete .eqp (parse failed)")

    ams = info["deps"].get("ams", [])
    ans = info["deps"].get("ans", [])
    eft = info["deps"].get("eft", [])
    tex = info["deps"].get("tex", [])
    print(f"{args.eqp}: v{info['version']:#x} "
          f"deps ams={len(ams)} ans={len(ans)} eft={len(eft)} tex={len(tex)}  "
          f"skinTypes={info['skin_type_count']} "
          f"sets={len(info['skin_types'])} "
          f"equipment={len(info['equipments'])} "
          f"exact={info['exact']} ({info['used']}/{info['size']})")

    rows = []
    for i, n in enumerate(ams):
        exists = None
        if args.root:
            exists = os.path.exists(os.path.join(args.root, n.replace("/", os.sep)))
        rows.append({"index": i, "name": n, "exists": exists})

    groups = {}
    for e in info["equipments"]:
        groups[e["group"]] = groups.get(e["group"], 0) + 1
    print("groups: " + ", ".join(f"{k}={v}" for k, v in sorted(groups.items())))

    for e in info["equipments"][:args.limit]:
        parts = [f"{os.path.basename(p['piece'])}:{p['piece_class']}"
                 f"#{p['material_index']}" for p in e["mesh_parts"]]
        extra = []
        if e["hide"]:
            extra.append("hide=" + ",".join(e["hide"]))
        if e["transparency"]:
            extra.append(f"trans={e['transparency']}")
        if e["hide_skin"]:
            extra.append("hideSkin")
        print(f"  [{e['group']}] {e['name']}  ani={os.path.basename(str(e['ani']))} "
              f"scale={e['scale']:.3f} parts={parts}"
              + ("  " + " ".join(extra) if extra else ""))

    if args.json:
        out = {
            "file": args.eqp,
            "version": info["version"],
            "exact": info["exact"],
            "deps": info["deps"],
            "parts": [r["name"] for r in rows],
            "skin_type_count": info["skin_type_count"],
            "skin_types": info["skin_types"],
            "equipments": info["equipments"],
        }
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
        print(f"-> {args.json}")
    if args.txt:
        with open(args.txt, "w", encoding="utf-8") as f:
            f.write("\n".join(r["name"] for r in rows) + "\n")
            f.write("\n# equipment\n")
            for e in info["equipments"]:
                f.write(f"{e['group']}\t{e['name']}\t{e['ani']}\n")
        print(f"-> {args.txt}")


def main():
    # 控制台常是 GBK;遇到字典/资源里的特殊字符不要直接抛 UnicodeEncodeError
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description="Gamma 资源工具: tex / r / eqp / gui / eft / mtr")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("tex-info")
    p.add_argument("tex")
    p.set_defaults(func=cmd_tex_info)

    p = sub.add_parser("tex-unpack")
    p.add_argument("tex")
    p.add_argument("outdir")
    p.set_defaults(func=cmd_tex_unpack)

    p = sub.add_parser("tex-pack")
    p.add_argument("payload")
    p.add_argument("out")
    p.add_argument("--format", type=int, default=3)
    p.add_argument("--storage", type=int, default=0)
    p.add_argument("--width", type=int, required=True)
    p.add_argument("--height", type=int, required=True)
    p.add_argument("--mips", type=int, default=1)
    p.set_defaults(func=cmd_tex_pack)

    p = sub.add_parser("tex-batch")
    p.add_argument("srcdir")
    p.add_argument("outdir")
    p.set_defaults(func=cmd_tex_batch)

    p = sub.add_parser("deps")
    p.add_argument("dir")
    p.add_argument("out")
    p.set_defaults(func=cmd_deps)

    p = sub.add_parser("eqp")
    p.add_argument("eqp")
    p.add_argument("--json", default=None, help="同时写出 JSON")
    p.add_argument("--txt", default=None, help="同时写出纯文本名单")
    p.add_argument("--root", default=None, help="用该目录检查名字对应的文件是否存在")
    p.add_argument("--limit", type=int, default=40, help="打印前 N 条装备(默认 40)")
    p.set_defaults(func=cmd_eqp)

    p = sub.add_parser("skins")
    p.add_argument("equip", help="config/resource/equip.txt")
    p.add_argument("--config", default=None, help="config 目录(用于本地化名字)")
    p.add_argument("--fusion", default=None, help="fusion.txt(默认同目录)")
    p.add_argument("--models-root", default=None, help="role/mod 目录(默认从 equip 推导)")
    p.add_argument("--registered-only", action="store_true",
                   help="只导出 equip/fusion,不补未实装 p_* 模型")
    p.add_argument("--json", default=None)
    p.set_defaults(func=cmd_skins)

    p = sub.add_parser("gui-info")
    p.add_argument("gui")
    p.add_argument("--json", default=None)
    p.set_defaults(func=cmd_gui_info)

    p = sub.add_parser("gui-json", help="导出 gamma2godot data/gui JSON")
    p.add_argument("src", help=".gui 文件或目录")
    p.add_argument("out", help="输出 .json / 目录")
    p.add_argument("--indent", type=int, default=1)
    p.set_defaults(func=cmd_gui_json)

    p = sub.add_parser("eft-info")
    p.add_argument("eft")
    p.add_argument("--json", default=None)
    p.add_argument("--units", action="store_true", help="打印每个 unit 的语义属性")
    p.set_defaults(func=cmd_eft_info)

    p = sub.add_parser("eft-tex")
    p.add_argument("eft")
    p.add_argument("out")
    p.add_argument("--tex-root", default=None)
    p.set_defaults(func=cmd_eft_tex)

    p = sub.add_parser("eft-preview")
    p.add_argument("eft")
    p.add_argument("out")
    p.add_argument("--tex-root", default=None)
    p.set_defaults(func=cmd_eft_preview)

    p = sub.add_parser("mtr-info")
    p.add_argument("mtr")
    p.add_argument("--json", default=None)
    p.set_defaults(func=cmd_mtr_info)

    p = sub.add_parser("gui-render")
    p.add_argument("gui")
    p.add_argument("out")
    p.add_argument("--tex-root", default=None)
    p.add_argument("--config", default=None, help="config 目录(用于本地化字典)")
    p.add_argument("--no-uv-flip", action="store_true",
                   help="关闭 src 矩形负宽/负高触发的翻转(对照旧行为)")
    p.add_argument("--all-windows", action="store_true",
                   help="同矩形兄弟窗口全部绘制(默认只画内容最多的状态代表)")
    p.add_argument("--rotation", action="store_true",
                   help="实验性:按 state.f 旋转;多数 UI 的 f 并非屏幕角度")
    p.add_argument("--no-rotation", action="store_true",
                   help="兼容旧参数;现在默认就不旋转")
    p.add_argument("--wrap-tile", dest="wrap_tile", action="store_true",
                   default=True, help="按 u[2]/u[3] 平铺(默认开启)")
    p.add_argument("--no-wrap-tile", dest="wrap_tile", action="store_false",
                   help="关闭 u[2]/u[3] 平铺,只缩放整块源矩形")
    p.add_argument("--hide-window", action="append", default=[],
                   help="按名字隐藏窗口(可多次,如 jishazhe)")
    p.add_argument("--bg", default="transparent",
                   help="画布底色:transparent / RRGGBB / RRGGBBAA(默认透明)")
    p.add_argument("--no-widget-bg", dest="widget_bg", action="store_false",
                   default=True,
                   help="不画每个控件自己的占位底色(默认 60,80,110,40)")
    p.set_defaults(func=cmd_gui_render)

    p = sub.add_parser("gui-batch")
    p.add_argument("dir")
    p.add_argument("outdir")
    p.add_argument("--tex-root", default=None)
    p.add_argument("--config", default=None)
    p.add_argument("-q", "--quiet", action="store_true")
    p.add_argument("--bg", default="transparent",
                   help="画布底色:transparent / RRGGBB / RRGGBBAA(默认透明)")
    p.add_argument("--no-widget-bg", dest="widget_bg", action="store_false",
                   default=True,
                   help="不画每个控件自己的占位底色(默认 60,80,110,40)")
    p.set_defaults(func=cmd_gui_batch)

    p = sub.add_parser("fl-list")
    p.add_argument("filelist")
    p.add_argument("-n", "--limit", type=int, default=20)
    p.set_defaults(func=cmd_fl_list)

    p = sub.add_parser("fl-verify")
    p.add_argument("assets")
    p.add_argument("--filelist", default="filelist_1.3.3.4.7.r")
    p.add_argument("-v", "--verbose", action="store_true")
    p.set_defaults(func=cmd_fl_verify)

    p = sub.add_parser("unpack")
    p.add_argument("assets")
    p.add_argument("outdir")
    p.add_argument("--filelist", default="filelist_1.3.3.4.7.r")
    p.add_argument("--only", choices=sorted(CATEGORY_PREFIXES.keys()),
                   help="只解某一类资源")
    p.add_argument("--include", action="append", default=[],
                   help="仅解包匹配的成员路径(fnmatch, 可多次)")
    p.add_argument("--exclude", action="append", default=[],
                   help="排除匹配的成员路径(fnmatch, 可多次)")
    p.add_argument("--keep-partial", action="store_true",
                   help="解析异常的包也按已有记录尽量导出")
    p.set_defaults(func=cmd_unpack)

    p = sub.add_parser("r-unpack")
    p.add_argument("rfile", nargs="+")
    p.add_argument("outdir")
    p.add_argument("--names", nargs="*")
    p.set_defaults(func=cmd_r_unpack)

    p = sub.add_parser("r-pack")
    p.add_argument("out")
    p.add_argument("files", nargs="+")
    p.set_defaults(func=cmd_r_pack)

    p = sub.add_parser("r-types")
    p.add_argument("rfile", nargs="+")
    p.set_defaults(func=cmd_r_types)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
