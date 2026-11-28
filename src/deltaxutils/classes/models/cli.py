"""模型工具 CLI(`python -m deltaxutils.classes.models.cli`)。"""

import argparse
import glob
import json
import os

from ..mtr import parse_mtr_file
from .ams import parse_ams
from .anf import parse_anf
from .ans import parse_ans_anf_table, parse_ans_skeleton
from .glb import (
    _find_dep_file,
    _winding_consistent,
    _write_anim_manifest,
    ans_clip_paths,
    load_textures,
    write_glb,
)


def cmd_ams2glb(args):
    src, dst = args.src, args.dst
    files = []
    if os.path.isdir(src):
        for r, _, fs in os.walk(src):
            files += [os.path.join(r, f) for f in fs if f.lower().endswith(".ams")]
    else:
        files = [src]
    os.makedirs(dst, exist_ok=True) if os.path.isdir(dst) or len(files) > 1 else None
    ok = bad = 0
    for p in files:
        try:
            mesh = parse_ams(p, args.ani_root, args.skin)
            if not mesh:
                print(f"  [skip] {p} (无法匹配 piece 布局)")
                bad += 1
                continue
            if os.path.isdir(dst) or len(files) > 1:
                out = os.path.join(dst, os.path.splitext(os.path.basename(p))[0] + ".glb")
            else:
                out = dst
            os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
            textures = load_textures(mesh, args.tex_root)
            mat_opts = None
            mtr_name = None
            mtr_deps = mesh.get("deps", {}).get("mtr") or []
            if mtr_deps:
                mp = _find_dep_file(p, mtr_deps[0], args.mtr_root)
                if mp:
                    try:
                        mi = parse_mtr_file(mp)
                        mat_opts = {"alphaMode": mi["alphaMode"],
                                    "doubleSided": mi["doubleSided"]}
                        mtr_name = os.path.basename(mp)
                        if not mat_opts["doubleSided"] and not _winding_consistent(mesh):
                            mat_opts["doubleSided"] = True
                            mtr_name += ",winding->doubleSided"
                    except Exception as e:
                        print(f"  [warn] mtr {mp}: {e}")
            anims = []
            if args.anim:
                anims = [args.anim]
            elif args.clips:
                stem = os.path.splitext(os.path.basename(p))[0]
                ap = mesh.get("ans_path")
                if not ap and args.ani_root:
                    ap = os.path.join(args.ani_root, stem + ".ans")
                if ap and os.path.exists(ap):
                    anims = ans_clip_paths(ap, include_orphans=args.orphan_clips)
                elif args.ani_root:
                    anims = sorted(glob.glob(os.path.join(args.ani_root, stem + "_*.anf")))
            write_glb(out, mesh, textures, args.flip_v, anims, args.fps,
                      mat_opts=mat_opts)
            if anims and not args.no_anim_manifest:
                _write_anim_manifest(mesh, out, anims, args.fps,
                                     explicit=bool(args.anim))
            print(f"  [ok] {os.path.basename(p)} -> {out} "
                  f"({len(mesh['positions'])}v/{len(mesh['indices'])//3}tri, "
                  f"{len(mesh['pieces'])}piece, {len(textures)}tex"
                  + (f", {len(mesh['skeleton']['names'])}bones"
                     if mesh.get("skeleton") else "")
                  + (f", {len(anims)}clips" if anims else "")
                  + (f", mtr={mtr_name}({mat_opts['alphaMode']})" if mat_opts else "") + ")")
            ok += 1
        except Exception as e:
            print(f"  [err] {p}: {e}")
            bad += 1
    print(f"done: ok={ok} failed={bad}")


def cmd_anf_info(args):
    bones = args.bones
    if args.ans:
        recs, _ = parse_ans_skeleton(args.ans)
        bones = len(recs)
    if not bones:
        print("need --bones or --ans")
        return
    r = parse_anf(args.anf, bones)
    if not r:
        print("parse failed")
        return
    ts, ss, axis, tracks = r
    print(f"{args.anf}: bones={bones} transScale={ts:.3f} "
          f"scaleScale={ss:.3f} scaleAxis={axis}")
    for i, t in enumerate(tracks):
        nS, nR, nT, kS, kR, kT = t
        print(f"  bone{i:02d}: scale={nS} rot={nR} trans={nT} "
              f"rotTimes={[k[0] for k in kR[:8]]}")


def cmd_anf_table(args):
    rows = parse_ans_anf_table(args.ans)
    nz = [r for r in rows if r["kc"]]
    print(f"{args.ans}: clips={len(rows)} kc!=0={len(nz)}")
    for r in rows[:args.limit]:
        print(f"  {r['clip']}: a=0x{r['a']:08X} b={r['b']} kc={r['kc']} "
              f"events={r['events'][:4]}")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(rows, f, ensure_ascii=False, indent=1)
        print(f"-> {args.json}")


def main():
    ap = argparse.ArgumentParser(description="Gamma 模型 / 骨架 / 动画工具")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("ams2glb")
    p.add_argument("src")
    p.add_argument("dst")
    p.add_argument("--tex-root", default=None,
                   help="贴图 PNG 根目录(如 _agent-sandbox/png_all)")
    p.add_argument("--ani-root", default=None,
                   help="role/ani 目录(用于加载同名 .ans 骨架并导出蒙皮)")
    p.add_argument("--mtr-root", default=None,
                   help="材质根目录(含 mat/*.mtr;默认从 AMS 目录向上查找)")
    p.add_argument("--flip-v", action="store_true",
                   help="导出时把 V 翻转为 1-v")
    p.add_argument("--anim", default=None,
                   help="要嵌入的 .anf 动画 clip(单文件模式)")
    p.add_argument("--fps", type=float, default=30.0,
                   help="动画时间轴帧率(默认 30)")
    p.add_argument("--skin", type=int, default=0,
                   help="配色/皮肤变体序号(取 piece 材质表的第 N 项,默认 0)")
    p.add_argument("--clips", action="store_true",
                   help="把该模型 .ans 里声明的全部 clip 写进同一个 GLB(多 animation)")
    p.add_argument("--orphan-clips", action="store_true",
                   help="同时包含同模型未登记在 .ans 的 <model>_*.anf(如废案 attack_1)")
    p.add_argument("--no-anim-manifest", action="store_true",
                   help="不写 <model>.anims.json(默认写)")
    p.set_defaults(func=cmd_ams2glb)

    p = sub.add_parser("anf-info")
    p.add_argument("anf")
    p.add_argument("--ans", default=None)
    p.add_argument("--bones", type=int, default=None)
    p.set_defaults(func=cmd_anf_info)

    p = sub.add_parser("anf-table")
    p.add_argument("ans")
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--json", default=None)
    p.set_defaults(func=cmd_anf_table)
    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
