"""glTF 2.0(GL B)写出与贴图/动画附属文件。"""

import glob
import json
import os
import struct

from ..common import CommonFileHead
from .anf import _qnorm, anf_quat, bind_inverse_matrices, bind_node_trs, parse_anf
from .common import tiny_normal32


def write_glb(path, mesh, textures=None, flip_v=False, anims=None, fps=30.0,
              mat_opts=None):
    """textures: [(name, png_bytes), ...]; 第 i 个 piece 用第 i 张贴图。

    mat_opts 来自 `.mtr`:`{"alphaMode": "OPAQUE"/"BLEND"/"ADDITIVE",
    "doubleSided": bool}`。glTF 没有加色混合, ADDITIVE 会写成 BLEND + extras。
    """
    textures = textures or []
    mat_opts = mat_opts or {}
    alpha_mode = mat_opts.get("alphaMode", "OPAQUE")
    extras = {}
    if alpha_mode == "ADDITIVE":
        extras["blendMode"] = "ADDITIVE"
        alpha_mode = "BLEND"
    double_sided = bool(mat_opts.get("doubleSided", True))
    bin_ = bytearray()
    views, accessors = [], []
    images, texs, mats, prims = [], [], [], []

    def add_view(data, target=None):
        while len(bin_) % 4:
            bin_.append(0)
        off = len(bin_)
        bin_.extend(data)
        v = {"buffer": 0, "byteOffset": off, "byteLength": len(data)}
        if target:
            v["target"] = target
        views.append(v)
        return len(views) - 1

    def add_acc(view, ctype, count, atype, mm=None):
        a = {"bufferView": view, "componentType": ctype, "count": count, "type": atype}
        if mm:
            a.update(mm)
        accessors.append(a)
        return len(accessors) - 1

    # 只嵌入真正用到的贴图(每个 piece 用自己材质表里选中的那张;
    # 同一套 atlas 的其它编号是配色变体,默认不导出)
    used_tex = []
    for pc in mesh["pieces"]:
        ti = pc.get("tex_index", 0)
        if 0 <= ti < len(textures) and ti not in used_tex:
            used_tex.append(ti)
    tex_mat = {}
    samplers = []
    if used_tex:
        samplers = [{"magFilter": 9729, "minFilter": 9987,
                     "wrapS": 10497, "wrapT": 10497}]
        for ti in used_tex:
            tname, tdata = textures[ti]
            vi = add_view(tdata)
            images.append({"bufferView": vi, "mimeType": "image/png", "name": tname})
            texs.append({"source": len(images) - 1, "sampler": 0})
            mats.append({"name": tname, "pbrMetallicRoughness": {
                "baseColorTexture": {"index": len(texs) - 1},
                "metallicFactor": 0.0, "roughnessFactor": 1.0},
                "alphaMode": alpha_mode, "doubleSided": double_sided,
                **({"extras": extras} if extras else {})})
            tex_mat[ti] = len(mats) - 1
    else:
        mats.append({"name": "default", "pbrMetallicRoughness": {
            "baseColorFactor": [1, 1, 1, 1], "metallicFactor": 0.0,
            "roughnessFactor": 1.0},
            "alphaMode": alpha_mode, "doubleSided": double_sided,
            **({"extras": extras} if extras else {})})

    skel = mesh.get("skeleton")
    njoints = len(skel["names"]) if skel else 0
    inv_acc = None
    bind = skel.get("bind") if skel else None
    if skel:
        if bind and len(bind) == njoints:
            inv_mats = bind_inverse_matrices(bind, njoints)
            data = b"".join(struct.pack("<16f", *m) for m in inv_mats)
        else:
            data = struct.pack("<16f", 1, 0, 0, 0, 0, 1, 0, 0,
                               0, 0, 1, 0, 0, 0, 0, 1) * njoints
        inv_acc = add_acc(add_view(data), 5126, njoints, "MAT4")

    for pi, piece in enumerate(mesh["pieces"]):
        pos, nor, uv, idx = (piece["positions"], piece["normals"],
                             piece["uvs"], piece["indices"])
        if not pos or not idx:
            continue
        vcount = len(pos)
        vpos = add_view(b"".join(struct.pack("<3f", *p) for p in pos), 34962)
        vnor = add_view(b"".join(struct.pack("<3f", *n) for n in nor), 34962)
        mat = tex_mat.get(piece.get("tex_index", 0), 0)
        has_tex = mat in tex_mat.values()
        use32 = vcount > 0xFFFF
        idata = b"".join(struct.pack("<I" if use32 else "<H", i) for i in idx)
        vidx = add_view(idata, 34963)
        mn = [min(p[k] for p in pos) for k in range(3)]
        mx = [max(p[k] for p in pos) for k in range(3)]
        apos = add_acc(vpos, 5126, vcount, "VEC3", {"min": mn, "max": mx})
        anor = add_acc(vnor, 5126, vcount, "VEC3")
        aidx = add_acc(vidx, 5125 if use32 else 5123, len(idx), "SCALAR")
        attrs = {"POSITION": apos, "NORMAL": anor}
        if has_tex:
            if flip_v:
                uvdata = b"".join(struct.pack("<2f", u, 1.0 - v) for u, v in uv)
            else:
                uvdata = b"".join(struct.pack("<2f", u, v) for u, v in uv)
            attrs["TEXCOORD_0"] = add_acc(add_view(uvdata, 34962), 5126, vcount, "VEC2")
        if skel and "joints" in piece:
            jj, ww = piece["joints"], piece["weights"]
            jfmt = "<4H" if njoints > 255 else "<4B"
            jctype = 5123 if njoints > 255 else 5121
            jdata = b"".join(struct.pack(jfmt, *j) for j in jj)
            wdata = bytearray()
            for ws in ww:
                s = float(sum(ws))
                vals = [w / s for w in ws] if s else [1.0, 0.0, 0.0, 0.0]
                wdata += struct.pack("<4f", *vals)
            aj = add_acc(add_view(jdata, 34962), jctype, vcount, "VEC4")
            aw = add_acc(add_view(bytes(wdata), 34962), 5126, vcount, "VEC4")
            attrs["JOINTS_0"] = aj
            attrs["WEIGHTS_0"] = aw
        prims.append({"attributes": attrs, "indices": aidx,
                      "material": mat, "mode": 4})

    while len(bin_) % 4:
        bin_.append(0)
    gltf = {
        "asset": {"version": "2.0", "generator": "DeltaXUtils by zhuWin - mizukoud.icu"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": mesh["name"]}],
        "meshes": [{"name": mesh["name"], "primitives": prims}],
        "materials": mats,
        "accessors": accessors,
        "bufferViews": views,
        "buffers": [{"byteLength": len(bin_)}],
    }
    if skel:
        children = [[] for _ in range(njoints)]
        roots = []
        for i, pa in enumerate(skel["parents"]):
            if 0 <= pa < njoints:
                children[pa].append(i + 1)
            else:
                roots.append(i + 1)
        nodes = [{"mesh": 0, "name": mesh["name"], "skin": 0}]
        trs = bind_node_trs(bind, skel["parents"], njoints) if bind else None
        for i in range(njoints):
            nd = {"name": skel["names"][i] or f"joint{i}"}
            if trs and i < len(trs):
                nd.update(trs[i])
            if children[i]:
                nd["children"] = children[i]
            nodes.append(nd)
        gltf["nodes"] = nodes
        gltf["scenes"] = [{"nodes": [0] + roots}]
        gltf["skins"] = [{"joints": list(range(1, njoints + 1)),
                          "inverseBindMatrices": inv_acc}]
    if texs:
        gltf["images"] = images
        gltf["textures"] = texs
        gltf["samplers"] = samplers

    if anims and skel:
        anim_list = []
        for a in anims:
            if isinstance(a, (tuple, list)):
                aname, apath = a[0], a[1]
            else:
                apath = a
                aname = os.path.splitext(os.path.basename(a))[0]
            parsed = parse_anf(apath, njoints)
            if not parsed:
                continue
            ts, ss, axis, tracks = parsed
            a_samplers, a_channels = [], []

            def _add_anim(bone, path, times, vals, vtype, comp):
                ti = add_acc(add_view(b"".join(struct.pack("<f", t) for t in times)),
                             5126, len(times), "SCALAR",
                             {"min": [min(times)], "max": [max(times)]})
                if comp == 4:
                    vo = b"".join(struct.pack("<4f", *v) for v in vals)
                else:
                    vo = b"".join(struct.pack("<3f", *v) for v in vals)
                to = add_acc(add_view(vo), 5126, len(vals), vtype)
                a_samplers.append({"input": ti, "output": to,
                                   "interpolation": "LINEAR"})
                a_channels.append({"sampler": len(a_samplers) - 1,
                                   "target": {"node": 1 + bone, "path": path}})

            for i, tr in enumerate(tracks):
                nS, nR, nT, kS, kR, kT = tr
                if nR:
                    times = [k[0] / fps for k in kR]
                    qs = [_qnorm(anf_quat(axis32, ang)) for (_, axis32, ang) in kR]
                    _add_anim(i, "rotation", times, qs, "VEC4", 4)
                else:
                    # TAnimation::GetFrameData: 无 rotation 通道时回退单位四元数
                    _add_anim(i, "rotation", [0.0], [(0.0, 0.0, 0.0, 1.0)],
                              "VEC4", 4)
                if nT:
                    times = [k[0] / fps for k in kT]
                    vs = []
                    for (_, axis32, ln) in kT:
                        ax = tiny_normal32(axis32)
                        L = ln * ts / 65535.0
                        vs.append((ax[0] * L, ax[1] * L, ax[2] * L))
                    _add_anim(i, "translation", times, vs, "VEC3", 3)
                if nS:
                    times = [k[0] / fps for k in kS]
                    vs = []
                    for (_, vals) in kS:
                        if axis == 1:
                            v = vals[0] * ss / 65535.0
                            vs.append((v, v, v))
                        else:
                            vs.append(tuple(x * ss / 65535.0 for x in vals))
                    _add_anim(i, "scale", times, vs, "VEC3", 3)
            if a_samplers:
                anim_list.append({
                    "name": aname,
                    "samplers": a_samplers, "channels": a_channels})
        if anim_list:
            gltf["animations"] = anim_list

    while len(bin_) % 4:
        bin_.append(0)
    gltf["buffers"] = [{"byteLength": len(bin_)}]
    j = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    while len(j) % 4:
        j += b" "
    total = 12 + 8 + len(j) + 8 + len(bin_)
    with open(path, "wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, total))
        f.write(struct.pack("<II", len(j), 0x4E4F534A))
        f.write(j)
        f.write(struct.pack("<II", len(bin_), 0x004E4942))
        f.write(bin_)


def load_textures(mesh, tex_root):
    out = []
    if not tex_root:
        return out
    for name in mesh["deps"].get("tex", []):
        rel = os.path.splitext(name)[0] + ".png"
        p = os.path.join(tex_root, rel.replace("/", os.sep))
        if os.path.exists(p):
            with open(p, "rb") as f:
                out.append((os.path.basename(name), f.read()))
    return out


def ans_clip_paths(ans_path, include_orphans=False):
    """从 `.ans` 的 `anf` 依赖里取出该模型的全部 clip,返回 [(名字, 路径)]。

    `.ans` 里记的是 `./run_w.anf` 这种“相对”名字,而解包出来的文件叫
    `<模型>_run_w.anf`,所以按三种候选依次找。

    `include_orphans` 会补上同模型目录下**未登记在 .ans** 的 `<stem>_*.anf`
    (如 `p_001_attack_1.anf`);但会跳过属于另一个更长骨架名的文件
    (如 `p_022_a_*` 属于 `p_022_a.ans`,不补进 `p_022`)。
    """
    data = open(ans_path, "rb").read()
    head, off = CommonFileHead.parse(data, 0)
    stem = os.path.splitext(os.path.basename(ans_path))[0]
    base = os.path.dirname(ans_path)
    out = []
    seen = set()
    for tag, names in head.deps:
        if tag.rstrip(b"\x00") == b"anf":
            for n in names:
                bn = os.path.basename(n.replace("\\", "/"))
                cands = [os.path.normpath(os.path.join(base, n.replace("/", os.sep))),
                         os.path.join(base, f"{stem}_{bn}"),
                         os.path.join(base, bn)]
                for c in cands:
                    if os.path.exists(c):
                        out.append((os.path.splitext(bn)[0], c))
                        seen.add(os.path.abspath(c))
                        break
    if include_orphans:
        ans_stems = {os.path.splitext(f)[0] for f in os.listdir(base)
                     if f.lower().endswith(".ans")}
        longer = [s for s in ans_stems if len(s) > len(stem)]
        for c in sorted(glob.glob(os.path.join(base, stem + "_*.anf"))):
            if os.path.abspath(c) in seen:
                continue
            fn = os.path.basename(c)
            if any(fn.startswith(s + "_") for s in longer):
                continue
            name = fn[len(stem) + 1:-4]
            out.append((name, c))
    return out


def _find_dep_file(ams_path, dep_name, mtr_root=None):
    """按 AMS 的依赖名找 `.mtr`;先试 --mtr-root,再沿 AMS 目录向上找 `mat/`。"""
    rel = dep_name.replace("\\", "/")
    cands = []
    if mtr_root:
        cands.append(os.path.join(mtr_root, rel))
    base = os.path.dirname(os.path.abspath(ams_path))
    for _ in range(5):
        cands.append(os.path.join(base, rel))
        cands.append(os.path.join(base, "..", rel))
        base = os.path.dirname(base)
    for c in cands:
        if os.path.exists(c):
            return os.path.abspath(c)
    return None


def _winding_consistent(mesh):
    """三角形绕序是否与顶点法线一致(多数为正面)。

    `.mtr` 的 cull 直接照搬会让 `l_p_004a`/`p_045` 这类反向绕序模型消失,
    这类模型导出时强制 doubleSided。
    """
    pos = neg = 0
    pos_arr, nor_arr = mesh["positions"], mesh["normals"]
    idx = mesh["indices"]
    for i in range(0, len(idx) - 2, 3):
        a, b, c = idx[i], idx[i + 1], idx[i + 2]
        p0, p1, p2 = pos_arr[a], pos_arr[b], pos_arr[c]
        u = (p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2])
        v = (p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2])
        n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2],
             u[0] * v[1] - u[1] * v[0])
        nv = (nor_arr[a][0] + nor_arr[b][0] + nor_arr[c][0],
              nor_arr[a][1] + nor_arr[b][1] + nor_arr[c][1],
              nor_arr[a][2] + nor_arr[b][2] + nor_arr[c][2])
        d = n[0] * nv[0] + n[1] * nv[1] + n[2] * nv[2]
        if d > 0:
            pos += 1
        elif d < 0:
            neg += 1
    return neg <= pos


def _write_anim_manifest(mesh, out_path, anims, fps, explicit=False):
    ans = mesh.get("ans_path")
    declared = []
    if ans and os.path.exists(ans):
        f = CommonFileHead.parse(open(ans, "rb").read(), 0)[0]
        for tag, names in f.deps:
            if tag.rstrip(b"\x00") == b"anf":
                for n in names:
                    declared.append(os.path.splitext(os.path.basename(n))[0])
    clips = []
    for a in (anims or []):
        if isinstance(a, (tuple, list)):
            name, path = a[0], a[1]
        else:
            path = a
            name = os.path.splitext(os.path.basename(a))[0]
        clips.append({"name": name, "path": path, "declared": name in declared})
    incl = {os.path.abspath(c["path"]) for c in clips}
    orphans = []
    if ans and os.path.exists(ans):
        for name, path in ans_clip_paths(ans, include_orphans=True):
            if name in declared:
                continue
            orphans.append({"name": name, "path": path,
                            "included": os.path.abspath(path) in incl})
    manifest = {
        "model": mesh.get("name"),
        "ans": ans,
        "fps": fps,
        "explicit": explicit,
        "declared": declared,
        "clips": clips,
        "orphans": orphans,
    }
    p = os.path.splitext(out_path)[0] + ".anims.json"
    with open(p, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)
    return p
