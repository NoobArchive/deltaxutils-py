#!/usr/bin/env python3
"""Gamma(GammaKernel)资源格式工具 —— 兼容入口。

实现已按格式迁移到 :mod:`deltaxutils.classes`:

  common.py    CCommonFileHead / 文本解码
  imaging.py   PNG 写入 / DXT 解码
  tex.py       .tex / ATF / 旧版纹理
  package.py   .r 包与 filelist
  eqp.py       .eqp 装备表
  gui.py       .gui 窗口树 / 渲染 / Godot JSON
  eft.py       .eft 特效
  mtr.py       .mtr 材质

本文件保留旧名字与直接运行方式:

  python gamma_formats.py tex-info a.tex
  python gamma_formats.py fl-verify <assets_dir>
  python gamma_formats.py unpack <assets_dir> <out_dir>
"""

import os
import sys

if __package__ in (None, ""):
    # 直接 `python gamma_formats.py ...` 时让 deltaxutils 成为可导入包
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# 旧 CLI 命令仍从这里导出,方便脚本调用
from deltaxutils.classes.cli_formats import (  # noqa: E402
    cmd_deps,
    cmd_eft_info,
    cmd_eft_preview,
    cmd_eft_tex,
    cmd_eqp,
    cmd_fl_list,
    cmd_fl_verify,
    cmd_gui_batch,
    cmd_gui_info,
    cmd_gui_json,
    cmd_gui_render,
    cmd_mtr_info,
    cmd_r_pack,
    cmd_r_types,
    cmd_r_unpack,
    cmd_skins,
    cmd_tex_batch,
    cmd_tex_info,
    cmd_tex_pack,
    cmd_tex_unpack,
    cmd_unpack,
    main,
)
from deltaxutils.classes.common import CCommonFileHead, CommonFileHead, decode_text, read_text_any  # noqa: E402
from deltaxutils.classes.eft import parse_eft, parse_eft_file  # noqa: E402
from deltaxutils.classes.eqp import parse_eqp, parse_eqp_names, parse_eqp_skins  # noqa: E402
from deltaxutils.classes.gui import (  # noqa: E402
    GUI_CLASSES,
    gui_to_json,
    load_gui_dictionary,
    parse_gui,
    parse_gui_tree,
    render_gui,
    rich_to_plain,
)
from deltaxutils.classes.imaging import decode_dxt1, decode_dxt5, write_png  # noqa: E402
from deltaxutils.classes.mtr import parse_mtr_extra, parse_mtr_file  # noqa: E402
from deltaxutils.classes.package import (  # noqa: E402
    CATEGORY_PREFIXES,
    build_package,
    load_package_bytes,
    member_path,
    parse_filelist,
    parse_package,
    path_selected,
    r_path_from_z,
    read_filelist_records,
)
from deltaxutils.classes.tex import (  # noqa: E402
    ATF_FORMAT,
    BPP,
    COMPRESSED,
    FORMAT_GUESS,
    LEGACY_FORMAT_GUESS,
    MAGIC_TEX,
    STORAGE_ATF,
    STORAGE_RAW,
    TexFile,
    atf_block_and_codec,
    atf_jxr_blocks,
    atf_to_rgba,
    convert_tex,
    extract_jxr,
    parse_atf,
)

__all__ = [
    "ATF_FORMAT",
    "BPP",
    "CATEGORY_PREFIXES",
    "COMPRESSED",
    "FORMAT_GUESS",
    "GUI_CLASSES",
    "LEGACY_FORMAT_GUESS",
    "MAGIC_TEX",
    "STORAGE_ATF",
    "STORAGE_RAW",
    "CCommonFileHead",
    "CommonFileHead",
    "TexFile",
    "atf_block_and_codec",
    "atf_jxr_blocks",
    "atf_to_rgba",
    "build_package",
    "cmd_deps",
    "cmd_eft_info",
    "cmd_eft_preview",
    "cmd_eft_tex",
    "cmd_eqp",
    "cmd_fl_list",
    "cmd_fl_verify",
    "cmd_gui_batch",
    "cmd_gui_info",
    "cmd_gui_json",
    "cmd_gui_render",
    "cmd_mtr_info",
    "cmd_r_pack",
    "cmd_r_types",
    "cmd_r_unpack",
    "cmd_skins",
    "cmd_tex_batch",
    "cmd_tex_info",
    "cmd_tex_pack",
    "cmd_tex_unpack",
    "cmd_unpack",
    "convert_tex",
    "decode_dxt1",
    "decode_dxt5",
    "decode_text",
    "extract_jxr",
    "gui_to_json",
    "load_gui_dictionary",
    "load_package_bytes",
    "main",
    "member_path",
    "parse_atf",
    "parse_eft",
    "parse_eft_file",
    "parse_eqp",
    "parse_eqp_names",
    "parse_eqp_skins",
    "parse_filelist",
    "parse_gui",
    "parse_gui_tree",
    "parse_mtr_extra",
    "parse_mtr_file",
    "parse_package",
    "path_selected",
    "r_path_from_z",
    "read_filelist_records",
    "read_text_any",
    "render_gui",
    "rich_to_plain",
    "write_png",
]


if __name__ == "__main__":
    main()
