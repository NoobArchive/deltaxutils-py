"""`.gui` 窗口资源(CWindowResource)。

解析顺序对应 CWindowResource::LoadItem(版本 0x271d 实测 213/213 精确);
渲染使用 Pillow,Godot JSON 导出对应 gamma2godot 的 `data/gui/*.json` 模型。
"""

import math
import os
import re
import struct

from .common import CommonFileHead

GUI_CLASSES = ["CGWnd", "CGButton", "CGCheckButton", "CGComboBox", "CGEdit",
               "CGListCtrl", "CGProgress", "CGRichWnd", "CGScrollBar",
               "CGScrollPane", "CGTreeCtrl", "CItemWnd"]


class _GuiReader:
    """`.gui` = `CWindowResource::LoadItem` 的读取顺序(版本 0x271d 实测 213/213 精确)。"""

    def __init__(self, buf, ver):
        self.b, self.p, self.ver = buf, 0, ver

    def u32(self):
        v = struct.unpack_from("<I", self.b, self.p)[0]
        self.p += 4
        return v

    def i32(self):
        v = struct.unpack_from("<i", self.b, self.p)[0]
        self.p += 4
        return v

    def f32(self):
        v = struct.unpack_from("<f", self.b, self.p)[0]
        self.p += 4
        return v

    def u16(self):
        v = struct.unpack_from("<H", self.b, self.p)[0]
        self.p += 2
        return v

    def u8(self):
        v = self.b[self.p]
        self.p += 1
        return v

    def s(self):
        n = self.u32()
        if n > 4096:
            raise ValueError(f"bad string length {n} @{self.p - 4}")
        if self.ver <= 0x2718:                       # 古域2 0x2714 等旧版: UTF-16LE
            if self.p + 2 * n > len(self.b):
                raise ValueError(f"bad string length {n} @{self.p - 4}")
            v = self.b[self.p:self.p + 2 * n].decode("utf-16-le", "replace")
            self.p += 2 * n
            return v
        if self.p + n > len(self.b):
            raise ValueError(f"bad string length {n} @{self.p - 4}")
        v = self.b[self.p:self.p + n].decode("utf-8", "replace")
        self.p += n
        return v


def parse_gui_tree(extra, version):
    """解析 `.gui` 的窗口树;返回 (tree, 是否恰好读完, 已用字节)。"""
    r = _GuiReader(extra, version)

    def item(depth):
        it = {"class": r.s(), "name": r.s()}
        # f[0] = style(u32);f[1..4] = x,y,w,h **有符号 int32**
        # 旧版/运行时窗口常用负 x/y 表示左侧/屏幕外锚点,按 u32 会跑到左上角。
        it["f"] = [r.u32()] + [r.i32() for _ in range(4)]
        # <=0x2711 没有 g[0..1];0x271B 仍会走第二个分支读取
        it["g"] = [r.u32() for _ in range(2)] if version > 0x2711 else [0, 0]
        it["h"] = r.u32()
        it["skin"] = r.s()
        it["i"] = [r.u32() for _ in range(4)]
        it["s16"] = r.s()
        # s17/s26 是 0x271D 才有的两个附加字符串;0x271B/0x271C 没有
        it["s17"] = r.s() if version > 0x271C else ""
        it["s24"] = r.s()
        it["s25"] = r.s()
        it["s26"] = r.s() if version > 0x271C else ""
        more_count = 3 if version <= 0x2719 else (6 if version > 0x271D else 4)
        it["more"] = [r.s() for _ in range(more_count)]
        it["f30"] = r.u32()
        it["fade"] = r.s() if version > 0x2717 else ""
        n = r.u32()
        it["children"] = []
        for i in range(1, n + 1):
            ch = {}
            if i != 1:                               # 第 1 个 sub 用窗口自身的矩形
                ch["rect"] = [r.i32() for _ in range(4)]
            ch["lists"] = []
            for _ in range(r.u32()):
                lst = {"a": r.u32(), "b": r.u32(), "c": r.u32()}
                lst["states"] = []
                for _ in range(r.u32()):
                    st = {"tex": r.u32(),
                          "uv": [r.f32() for _ in range(4)],     # 源矩形 (l,t,r,b) texel
                          "dst": [r.f32() for _ in range(4)],    # 目标矩形 (l,t,r,b)
                          "k": r.u32()}
                    if version <= 0x2714:
                        # 旧版(古域2 0x2714)状态只有 44B:
                        # tex + uv + dst + k + u32(u[0])
                        tail = r.u32()
                        st.update({"alpha": 255, "f": 0,
                                   "u": [tail & 0xFFFF, (tail >> 16) & 0xFFFF,
                                         0xFFFF, 0xFFFF],
                                   "u5": 0})
                    else:
                        st.update({"alpha": r.u8(),
                                   "f": struct.unpack("<b", bytes([r.u8()]))[0],
                                   "u": [r.u16() for _ in range(4)], "u5": r.u32()})
                    lst["states"].append(st)
                ng = r.u32() if version > 0x2715 else 0
                lst["groups"] = [r.b[r.p + 20 * j:r.p + 20 * (j + 1)] for j in range(ng)]
                r.p += 20 * ng
                ch["lists"].append(lst)
            it["children"].append(ch)
        it["windows"] = []
        if depth == 0 or version > 0x271A:
            for _ in range(r.u32()):
                nm = r.s()
                it["windows"].append([nm, item(depth + 1)])
        return it

    tree = item(0)
    return tree, r.p == len(extra), r.p


def parse_gui(path):
    data = open(path, "rb").read()
    head, off = CommonFileHead.parse(data, 0)
    deps = {t.rstrip(b"\x00").decode("latin1"): list(ns) for t, ns in head.deps}
    tree, exact, used = parse_gui_tree(data[off:off + head.extra_size], head.version)
    return {"version": head.version, "deps": deps, "tree": tree,
            "exact": exact, "used": used,
            "extra_size": head.extra_size}


def _find_tex(tex_root, name, cache):
    base = os.path.splitext(os.path.basename(name))[0]
    key = name.replace("\\", "/").lower() or base
    if key in cache:
        return cache[key]
    hit = None
    if tex_root:
        # 先按 .gui 依赖里的相对路径找:main01.tex 在 gui/tex/ 与 fx/tex/
        # 可能同名,只按 basename 会拿错 atlas(U→V 越界、平铺判断失真)。
        rel = os.path.splitext(name.replace("\\", "/"))[0] + ".png"
        if rel and not rel.startswith("/") and ".." not in rel:
            cand = os.path.join(tex_root, rel.replace("/", os.sep))
            if os.path.isfile(cand):
                hit = cand
        if hit is None:
            for r, _, fs in os.walk(tex_root):
                if base + ".png" in fs:
                    hit = os.path.join(r, base + ".png")
                    break
    cache[key] = hit
    return hit


def load_gui_dictionary(config_dir):
    """加载 `config/dictionary/*.txt`: UTF-16/UTF-8 的 `id<TAB>文本` 表。

    `.gui` 里窗口的 `name`(去掉首字符标记)就是这里的 key,例如 `̖90000804` → `90000804`。
    """
    out = {}
    d = os.path.join(config_dir, "dictionary")
    if not os.path.isdir(d):
        return out
    for f in sorted(os.listdir(d)):
        if not f.lower().endswith(".txt"):
            continue
        raw = open(os.path.join(d, f), "rb").read()
        if raw[:2] == b"\xff\xfe":
            txt = raw.decode("utf-16-le", "ignore")
        elif raw[:3] == b"\xef\xbb\xbf":
            txt = raw[3:].decode("utf-8", "ignore")
        else:
            try:
                txt = raw.decode("utf-8")
            except Exception:
                txt = raw.decode("gbk", "ignore")
        if txt.startswith("\ufeff"):
            txt = txt[1:]
        for line in txt.splitlines():
            if "\t" not in line:
                continue
            k, v = line.split("\t", 1)
            k = k.strip()
            if k:
                out[k] = v.rstrip("\r\n")
    return out


_RICH_TAG = re.compile(r"#[a-zA-Z][0-9a-fA-F]*")


def rich_to_plain(text):
    """去掉 `#cRRGGBBAA` 这类富文本标记,返回 (纯文本, 首个颜色)。"""
    color = None
    for m in re.finditer(r"#c([0-9a-fA-F]{6,8})", text):
        h = m.group(1)
        try:
            if len(h) >= 6:
                color = tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
        except Exception:
            pass
    return _RICH_TAG.sub("", text), color


def _gui_argb(c):
    """0xAARRGGBB -> (r,g,b,a)。"""
    return ((c >> 16) & 0xFF, (c >> 8) & 0xFF, c & 0xFF, (c >> 24) & 0xFF)


def _tile_source_piece(img, sx0, sy0, sx1, sy1, out_w, out_h):
    """按引擎的 `SRectInfoEx` 语义取一个源图块。

    `sx0..sx1` / `sy0..sy1` 是带方向的有符号纹理坐标:
      - 终点小于起点 = 反向采样(翻转);
      - 越界部分按整张纹理循环(GL_REPEAT)。
    """
    from PIL import Image
    iw, ih = img.size
    if iw <= 0 or ih <= 0 or out_w <= 0 or out_h <= 0:
        return None
    xmin, xmax = sorted((sx0, sx1))
    ymin, ymax = sorted((sy0, sy1))
    # 把负坐标搬到 >=0,同时保留方向的符号
    ox = math.floor(xmin / iw) * iw
    oy = math.floor(ymin / ih) * ih
    nx0, nx1 = xmin - ox, xmax - ox
    ny0, ny1 = ymin - oy, ymax - oy
    cw = max(1, int(math.ceil(nx1)) + 1)
    ch = max(1, int(math.ceil(ny1)) + 1)
    if cw > 16384 or ch > 16384:
        return None
    tiled = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    # 平铺足够覆盖采样范围;源图块通常不超过一两个图集宽度
    for yy in range(0, ch, ih):
        for xx in range(0, cw, iw):
            tiled.paste(img, (xx, yy))
    box = (int(math.floor(nx0)), int(math.floor(ny0)),
           int(math.ceil(nx1)), int(math.ceil(ny1)))
    box = (max(0, box[0]), max(0, box[1]),
           min(cw, max(box[0] + 1, box[2])),
           min(ch, max(box[1] + 1, box[3])))
    piece = tiled.crop(box)
    if piece.width <= 0 or piece.height <= 0:
        return None
    if sx1 < sx0:
        piece = piece.transpose(Image.FLIP_LEFT_RIGHT)
    if sy1 < sy0:
        piece = piece.transpose(Image.FLIP_TOP_BOTTOM)
    if piece.size != (out_w, out_h):
        piece = piece.resize((out_w, out_h), Image.BILINEAR)
    return piece


def render_gui(g, tex_root, out_png, bg=(0, 0, 0, 0), texts=None,
               font_path=None, draw_all_lists=False, flip_uv=True,
               first_sibling_only=True, apply_rotation=False, hide_windows=None,
               tile_wrap=True, widget_bg=True):
    """把 `.gui` 合成为 PNG(需要 Pillow)。rect0=源 texel 矩形,rect1=目标矩形。"""
    from PIL import Image, ImageDraw, ImageFont
    texs = g["deps"].get("tex", [])
    tree = g["tree"]
    texts = texts or {}
    W, H = int(tree["f"][3]), int(tree["f"][4])
    if not (0 < W <= 4096 and 0 < H <= 4096):
        W, H = 1280, 720
    canvas = Image.new("RGBA", (W, H), bg)
    cache = {}
    stats = {"states": 0, "drawn": 0, "skipped": 0, "wrapped": 0, "texts": 0}

    if font_path is None:
        for cand in (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\msyhbd.ttc",
                     r"C:\Windows\Fonts\simhei.ttf"):
            if os.path.exists(cand):
                font_path = cand
                break

    def win_score(it):
        """窗口“内容量”:状态数 + 子窗口递归;用于同矩形备选里挑代表性窗口。"""
        n = sum(len(lst["states"]) for ch in it["children"] for lst in ch["lists"])
        for _, sub in it.get("windows", []):
            n += 1 + win_score(sub)
        return n

    def draw_text(it, x, y, w, h, text_lst=None):
        key = (it.get("name") or "").strip()
        if not key:
            return
        txt = texts.get(key) or texts.get(key[1:])
        if not txt:
            return
        plain, color = rich_to_plain(txt)
        plain = plain.strip()
        if not plain:
            return
        # `.gui` 的文本颜色在 SChildImageList.b(ARGB),不是固定黑色:
        # 例如登录按钮 0xFFFFFBE8(奶白)、普通说明 0xFFA9793C(棕)。
        state_col = None
        bc_col = None
        if text_lst:
            b = int(text_lst.get("b") or 0)
            if b:
                state_col = _gui_argb(b)
            c = int(text_lst.get("c") or 0)
            if c and ((c >> 24) & 0xFF) > 0:
                bc_col = _gui_argb(c)
        if color:
            col = (color[0], color[1], color[2], 255)
        elif state_col:
            col = state_col
        else:
            col = (169, 121, 60, 255)  # 引擎最常见默认棕
        # `item.f[0]` = style: 0x03000000 = 左/中/右, 0x0C000000 = 上/中/下
        # (来自 CGWnd::DrawText 对 GetStyle() 的位测试)
        try:
            style = int(it.get("f", [0])[0])
        except Exception:
            style = 0
        h_align = 1 if (style & 0x01000000) else (2 if (style & 0x02000000) else 0)
        v_align = 1 if (style & 0x04000000) else (2 if (style & 0x08000000) else 0)
        # i[0] = 字号(px), i[1] = 字间距, i[2] = 行间距(加在字号上)
        try:
            fsz = int(it.get("i", [0])[0])
        except Exception:
            fsz = 0
        if not (6 <= fsz <= 200):
            fsz = max(9, min(int(h * 0.55), 40))
        fsz = max(6, min(fsz, int(max(h, 1) * 1.4)))
        try:
            row_dist = float(it.get("i", [0, 0, 0])[2])
        except Exception:
            row_dist = 0.0
        if not (0 < row_dist < 400):
            row_dist = 0.0
        lh = fsz + row_dist if row_dist else fsz * 1.2
        try:
            font = ImageFont.truetype(font_path, fsz) if font_path else ImageFont.load_default()
        except Exception:
            font = ImageFont.load_default()
        # 文本单独画到透明层,才能正确表现 c 的半透明描边/阴影
        # 注意不要覆盖 lh(行高),否则垂直居中会按整窗高度偏移。
        layer_w, layer_h = max(1, int(round(w))), max(1, int(round(h)))
        layer = Image.new("RGBA", (layer_w, layer_h), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)

        def measure(s):
            try:
                return d.textlength(s, font=font)
            except Exception:
                return len(s) * fsz * 0.6

        def wrap_line(s, maxw):
            if not s:
                return [""]
            toks = re.findall(r"[A-Za-z0-9_\-\.'/]+|.", s)
            out, cur = [], ""
            for tok in toks:
                if cur and measure(cur + tok) > maxw:
                    out.append(cur)
                    cur = ""
                if not cur and measure(tok) > maxw:
                    for ch in tok:
                        if cur and measure(cur + ch) > maxw:
                            out.append(cur)
                            cur = ""
                        cur += ch
                else:
                    cur += tok
            if cur:
                out.append(cur)
            return out or [""]

        lines = plain.split("\n")
        if (it.get("class") == "CGRichWnd" or "\n" in plain) and w > 8:
            wrapped = []
            for ln in lines:
                wrapped += wrap_line(ln, w - 4)
            lines = wrapped
        else:
            # 普通单行控件: 超宽时按比例缩小字号(引擎是裁剪, 这里保证可读)
            try:
                widest = max(measure(s) for s in lines)
                if w > 4 and widest > w * 1.1 and widest > 0:
                    fsz = max(8, int(fsz * (w * 1.1) / widest))
                    font = ImageFont.truetype(font_path, fsz) if font_path else font
                    lh = fsz * 1.2
            except Exception:
                pass
        th = lh * len(lines)
        if v_align == 1:
            ty = y + max(0.0, (h - th) / 2)
        elif v_align == 2:
            ty = y + max(0.0, h - th)
        else:
            ty = y + 2
        # c = WndTextBcColor: 引擎的字体顶点同时带主色/底色两色。
        # 预览用 1px 八向描边近似,alpha 保留 c 的高字节。
        outline = None
        if bc_col and bc_col != col:
            outline = [(-1, -1), (0, -1), (1, -1), (-1, 0),
                       (1, 0), (-1, 1), (0, 1), (1, 1)]
        for i, ln in enumerate(lines):
            tw = measure(ln)
            if h_align == 1:
                tx = max(0.0, (w - tw) / 2)
            elif h_align == 2:
                tx = max(0.0, w - tw - 2)
            else:
                tx = 2.0
            ty_line = ty - y + i * lh
            if outline:
                for dx, dy in outline:
                    d.text((tx + dx, ty_line + dy), ln, font=font, fill=bc_col)
            d.text((tx, ty_line), ln, font=font, fill=col)
        canvas.alpha_composite(layer, (int(round(x)), int(round(y))))
        stats["texts"] += 1

    def draw(it, ox, oy):
        x, y = ox + it["f"][1], oy + it["f"][2]
        w, h = it["f"][3], it["f"][4]
        if not all(abs(v) < 8192 for v in (x, y, w, h)) or w <= 0 or h <= 0:
            x, y, w, h = ox, oy, 0, 0
        if w and h and widget_bg:
            canvas.alpha_composite(
                Image.new("RGBA", (int(w), int(h)), (60, 80, 110, 40)), (int(x), int(y)))
        text_lst = None
        for ch in it["children"]:
            ch_lists = ch["lists"]
            if text_lst is None:
                for lst in ch_lists:
                    if lst["a"] == 0x00020001:
                        text_lst = lst
                        break
                if text_lst is None:
                    text_lst = next(iter(ch_lists), None)
            if not draw_all_lists:
                # 引擎每个控件只画一个状态列表(常态/悬停/按下/禁用之一),
                # a = (listIndex<<16)|1,实测 INDEX 2 = 常态
                chosen = None
                for want in (0x00020001, 0x00010001, 0x00030001):
                    for lst in ch_lists:
                        if lst["a"] == want and lst["states"]:
                            chosen = lst
                            break
                    if chosen:
                        break
                if chosen is None:
                    for lst in ch_lists:
                        if lst["states"]:
                            chosen = lst
                            break
                ch_lists = [chosen] if chosen else []
            for lst in ch_lists:
                for st in lst["states"]:
                    stats["states"] += 1
                    ti = st["tex"]
                    tn = texs[ti] if ti < len(texs) else ""
                    dl, dt, dr, db = st["dst"]
                    if not all(abs(v) < 20000 for v in (dl, dt, dr, db)):
                        stats["skipped"] += 1
                        continue
                    dw, dh = int(round(abs(dr - dl))), int(round(abs(db - dt)))
                    if dw <= 0 or dh <= 0:
                        stats["skipped"] += 1
                        continue
                    px, py = int(round(x + min(dl, dr))), int(round(y + min(dt, db)))
                    kcol = st.get("k", 0xFFFFFFFF)
                    ka = ((kcol >> 24) & 0xFF) / 255.0
                    a = st["alpha"] / 255.0 * ka
                    # `tex=-1`/空纹理名: 预览器只把 u1 bit3(0x08) 当纯色块
                    # (登录页米黄底、全屏压暗层);其余是动态控件占位,不画。
                    if not tn:
                        flags = st["u"][1] if len(st.get("u", [])) > 1 else 0
                        if not (flags & 0x08) or a <= 0:
                            stats["skipped"] += 1
                            continue
                        col = _gui_argb(kcol)
                        solid = Image.new("RGBA", (dw, dh), (col[0], col[1], col[2], int(255 * a)))
                        lf, tp = max(0, px), max(0, py)
                        rt, bt = min(W, px + dw), min(H, py + dh)
                        if rt > lf and bt > tp:
                            canvas.alpha_composite(
                                solid.crop((lf - px, tp - py, rt - px, bt - py)), (lf, tp))
                            stats["solid"] = stats.get("solid", 0) + 1
                        else:
                            stats["skipped"] += 1
                        continue
                    path = _find_tex(tex_root, tn, cache)
                    if not path:
                        stats["skipped"] += 1
                        continue
                    img = cache.get("_img_" + path)
                    if img is None:
                        img = Image.open(path).convert("RGBA")
                        cache["_img_" + path] = img
                    sl, stp, sr, sb = st["uv"]
                    if not all(abs(v) < 20000 for v in (sl, stp, sr, sb)):
                        stats["skipped"] += 1
                        continue
                    src_w = abs(sr - sl)
                    src_h = abs(sb - stp)
                    if src_w <= 0 or src_h <= 0:
                        stats["skipped"] += 1
                        continue
                    flags = st["u"][1] if len(st.get("u", [])) > 1 else 0
                    wper = st["u"][2] if len(st.get("u", [])) > 2 else 65535
                    hper = st["u"][3] if len(st.get("u", [])) > 3 else 65535
                    # u1 bit4/bit5 = 反向平铺; u2/u3 = 平铺周期(纹理像素)
                    eff_w = -wper if (flags & 0x10) else wper
                    eff_h = -hper if (flags & 0x20) else hper
                    if tile_wrap and abs(eff_w) < src_w:
                        ratio_w = max(abs(eff_w) / src_w, 1.0 / 16.0)
                    else:
                        ratio_w = 1.0
                    if tile_wrap and abs(eff_h) < src_h:
                        ratio_h = max(abs(eff_h) / src_h, 1.0 / 16.0)
                    else:
                        ratio_h = 1.0
                    if eff_w < 0:
                        sx0 = sr
                        sx1 = sr - (sr - sl) * ratio_w
                    else:
                        sx0 = sl
                        sx1 = sl + (sr - sl) * ratio_w
                    if eff_h < 0:
                        sy0 = sb
                        sy1 = sb - (sb - stp) * ratio_h
                    else:
                        sy0 = stp
                        sy1 = stp + (sb - stp) * ratio_h
                    if not flip_uv and ratio_w >= 1.0 and ratio_h >= 1.0:
                        # 仅用于对照旧预览:关闭负宽/负高翻转
                        sx0, sx1 = min(sl, sr), max(sl, sr)
                        sy0, sy1 = min(stp, sb), max(stp, sb)
                    if (sr < sl) or (sb < stp):
                        stats["flipped"] = stats.get("flipped", 0) + 1
                    if sx0 < 0 or sy0 < 0 or max(sx0, sx1) > img.width or max(sy0, sy1) > img.height:
                        stats["wrapped"] += 1
                    tile_dw = max(1, int(round(dw * ratio_w)))
                    tile_dh = max(1, int(round(dh * ratio_h)))
                    piece = _tile_source_piece(img, sx0, sy0, sx1, sy1,
                                               tile_dw, tile_dh)
                    if piece is None:
                        stats["skipped"] += 1
                        continue
                    if ratio_w < 1.0 or ratio_h < 1.0:
                        tiled = Image.new("RGBA", (dw, dh), (0, 0, 0, 0))
                        start_x = dw if eff_w < 0 else 0
                        step_x = -tile_dw if eff_w < 0 else tile_dw
                        start_y = dh if eff_h < 0 else 0
                        step_y = -tile_dh if eff_h < 0 else tile_dh
                        nx = max(1, int(math.ceil(dw / tile_dw)) + 1)
                        ny = max(1, int(math.ceil(dh / tile_dh)) + 1)
                        for yy in range(ny):
                            ty = int(round(start_y + yy * step_y))
                            top = ty - tile_dh if eff_h < 0 else ty
                            for xx in range(nx):
                                tx = int(round(start_x + xx * step_x))
                                left = tx - tile_dw if eff_w < 0 else tx
                                tiled.alpha_composite(piece, (left, top))
                        piece = tiled
                        stats["tiled"] = stats.get("tiled", 0) + 1
                    # f(signed byte) = 旋转角, 单位“半圈”: 角度 = f/128 * 180°
                    rot = int(st.get("f", 0))
                    if apply_rotation and rot:
                        deg = rot * 180.0 / 128.0
                        piece = piece.rotate(-deg, resample=Image.BICUBIC, expand=True)
                        px = int(round(x + dl + (dw - piece.width) / 2))
                        py = int(round(y + dt + (dh - piece.height) / 2))
                        stats["rotated"] = stats.get("rotated", 0) + 1
                    # state.k = ARGB 染色/透明度(0xFFFFFFFF=白色不变, 0xFFC0C0C0=灰化禁用)
                    if a < 0.996:
                        piece.putalpha(piece.getchannel("A").point(lambda v: int(v * a)))
                    if kcol != 0xFFFFFFFF:
                        tr = (kcol >> 16) & 0xFF
                        tg = (kcol >> 8) & 0xFF
                        tb = kcol & 0xFF
                        rch, gch, bch, ach = piece.split()
                        piece = Image.merge("RGBA", (
                            rch.point(lambda v: v * tr // 255),
                            gch.point(lambda v: v * tg // 255),
                            bch.point(lambda v: v * tb // 255),
                            ach))
                        stats["tinted"] = stats.get("tinted", 0) + 1
                    lf, tp = max(0, px), max(0, py)
                    rt, bt = min(W, px + piece.width), min(H, py + piece.height)
                    if rt > lf and bt > tp:
                        canvas.alpha_composite(
                            piece.crop((lf - px, tp - py, rt - px, bt - py)), (lf, tp))
                        stats["drawn"] += 1
                    else:
                        stats["skipped"] += 1
        if w and h:
            draw_text(it, x, y, w, h, text_lst)
        wins = it["windows"]
        chosen = set()
        groups = {}
        if first_sibling_only:
            def is_overlay(sub):
                if sub.get("class") != "CGButton":
                    return False
                for ch in sub["children"]:
                    for lst in ch["lists"]:
                        for st in lst["states"]:
                            if st["tex"] < len(texs) and st["alpha"] > 0:
                                return False
                return True

            for idx, (nm, sub) in enumerate(wins):
                key = tuple(round(v) for v in sub["f"][1:5])
                groups.setdefault(key, []).append(idx)
            for key, idxs in groups.items():
                if len(idxs) > 1:
                    # 透明点击层(如全屏“点击继续”)始终保留;
                    # 其余同矩形兄弟是模式/状态备选,选内容最多的一个作代表。
                    cand = [i for i in idxs if not is_overlay(wins[i][1])]
                    if cand:
                        best = max(cand, key=lambda i: (win_score(wins[i][1]), -i))
                        chosen.add(best)
                    for i in idxs:
                        if is_overlay(wins[i][1]):
                            chosen.add(i)
        for idx, (nm, sub) in enumerate(wins):
            if hide_windows and nm in hide_windows:
                stats["hidden_windows"] = stats.get("hidden_windows", 0) + 1
                continue
            key = tuple(round(v) for v in sub["f"][1:5])
            if first_sibling_only and len(groups.get(key, [])) > 1 and idx not in chosen:
                stats["hidden_windows"] = stats.get("hidden_windows", 0) + 1
                continue
            draw(sub, x, y)

    draw(tree, -tree["f"][1], -tree["f"][2])
    canvas.save(out_png)
    return W, H, stats


def _parse_bg_color(spec):
    """`transparent` / `RRGGBB` / `RRGGBBAA` -> RGBA 元组。"""
    if not spec or str(spec).lower() in ("transparent", "none", "clear"):
        return (0, 0, 0, 0)
    h = str(spec).strip().lstrip("#")
    if len(h) == 6:
        h += "FF"
    if len(h) != 8:
        raise ValueError(f"bad --bg color: {spec!r} (use transparent/RRGGBB/RRGGBBAA)")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4, 6))


# --------------------------------------------------------------------------
# Godot JSON(gamma2godot `data/gui/<name>.json`)
# --------------------------------------------------------------------------
def _gui_rect(values):
    return {"left": values[0], "top": values[1],
            "right": values[2], "bottom": values[3]}


def _gui_group(raw):
    """20 字节 group: u32 group_id + 4*f32 rect(见 gamma2godot GUI_MODEL)。"""
    if len(raw) < 20:
        return {"group_id": 0, "reserved_u16": 0,
                "rect": _gui_rect((0.0, 0.0, 0.0, 0.0))}
    gid, reserved = struct.unpack_from("<HH", raw, 0)
    rect = struct.unpack_from("<4f", raw, 4)
    return {"group_id": gid, "reserved_u16": reserved, "rect": _gui_rect(rect)}


def _gui_image(state):
    uv = list(state.get("uv") or (0.0, 0.0, 0.0, 0.0))
    dst = list(state.get("dst") or (0.0, 0.0, 0.0, 0.0))
    u = list(state.get("u") or (0, 0, 0xFFFF, 0xFFFF))
    u += [0xFFFF] * (4 - len(u))
    u5 = int(state.get("u5") or 0)
    return {
        "texture_index": int(state.get("tex", 0)),
        "source_rect": _gui_rect(uv),
        "destination_rect": _gui_rect(dst),
        "color_or_flags_u32": int(state.get("k", 0xFFFFFFFF)),
        "param_0x24_raw_u8": int(state.get("alpha", 255)),
        "param_0x28_raw_i8": int(state.get("f", 0)),
        "state": int(u[0]),
        "substate": int(u[1]),
        "state_0x30": int(u[2]),
        "state_0x32": int(u[3]),
        "field_0x34": u5,
        "field_0x34_raw_u32": u5,
    }


def gui_to_json(g):
    """把 `parse_gui()` 的结果转成 gamma2godot 的 JSON 模型。

    顶层: ``{"version": 0x271d, "textures": [...], "window": {...}}``。
    `window.base_fields` 保存原始 this+0x0c/0x10/0x14/0x18/0x1c;
    `child_window_infos[0].image_lists` 保存窗口自身的状态图;
    `children` 是按名字索引的子窗口。
    """
    texs = list(g["deps"].get("tex", []))

    def window(it):
        f = list(it.get("f") or (0, 0, 0, 0, 0))
        f += [0] * (5 - len(f))
        style = list(it.get("i") or (0, 0, 0, 0))
        style += [0] * (4 - len(style))
        more = list(it.get("more") or [])
        slots = (more + [it.get("s17", ""), it.get("s26", "")])[:6]
        slots += [""] * (6 - len(slots))
        infos = []
        for ch in it.get("children", []):
            infos.append({
                "rect": ch.get("rect"),
                "image_lists": [{
                    "header_u32_0x00": int(lst.get("a", 0)),
                    "header_u32_0x04": int(lst.get("b", 0)),
                    "header_u32_0x08": int(lst.get("c", 0)),
                    "images": [_gui_image(st) for st in lst.get("states", [])],
                    "groups": [_gui_group(raw) for raw in lst.get("groups", [])],
                } for lst in ch.get("lists", [])],
            })
        return {
            "class_name": it.get("class", "CGWnd"),
            "wnd_name": it.get("name", ""),
            "window_rect": {"x": f[1], "y": f[2],
                            "width": f[3], "height": f[4]},
            "style_flags": int(f[0]),
            "base_fields": {
                "this+0x0c": int(f[0]), "this+0x10": int(f[1]),
                "this+0x14": int(f[2]), "this+0x18": int(f[3]),
                "this+0x1c": int(f[4]), "this+0x20": 0, "this+0x24": 0,
            },
            "field_0x3c": int(it.get("h", 0)),
            "text": it.get("skin", ""),
            "text_style": {
                "font_size_guess": struct.unpack("<f", struct.pack("<I", style[0] & 0xFFFFFFFF))[0],
                "font_size_raw_u32": int(style[0]),
                "text_color_u32": int(style[1]),
                "outline_color_u32": int(style[2]),
                "shadow_color_u32": int(style[3]),
                "raw_fields": {
                    "this+0x2c": int(style[0]), "this+0x30": int(style[1]),
                    "this+0x34": int(style[2]), "this+0x38": int(style[3]),
                },
            },
            "font_name": it.get("s16", ""),
            "string_0x60": it.get("s24", ""),
            "string_0x64": it.get("s25", ""),
            "version_string_slots": slots,
            "field_0x78": int(it.get("f30", 0)),
            "fade_param": it.get("fade", ""),
            "child_window_infos": infos,
            "children": [{"name": nm, "window": window(sub)}
                         for nm, sub in it.get("windows", [])],
        }

    return {"version": int(g["version"]), "textures": texs,
            "window": window(g["tree"])}

