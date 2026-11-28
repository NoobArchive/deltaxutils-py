#!/usr/bin/env python3
"""Gamma 模型工具: `.ams` -> GLB(兼容入口)。

实现位于 :mod:`deltaxutils.classes.models`:

  common.py  打包顶点/法线解码
  ans.py     骨架与绑定数据
  anf.py     动画 clip
  ams.py     模型 piece 树
  glb.py     glTF 2.0 写出

用法:
  python gamma_models.py ams2glb <in.ams|dir> <out.glb|outdir>
"""

import os
import sys

if __package__ in (None, ""):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from deltaxutils.classes.models import (  # noqa: E402
    anf_quat,
    ans_clip_paths,
    load_textures,
    parse_ams,
    parse_ams_extra,
    parse_anf,
    parse_ans_anf_table,
    parse_ans_bind,
    parse_ans_skeleton,
    write_glb,
)
from deltaxutils.classes.models.cli import cmd_ams2glb, cmd_anf_info, cmd_anf_table, main  # noqa: E402
from deltaxutils.classes.models.glb import _find_dep_file, _winding_consistent, _write_anim_manifest  # noqa: E402

__all__ = [
    "_find_dep_file",
    "_winding_consistent",
    "_write_anim_manifest",
    "anf_quat",
    "ans_clip_paths",
    "cmd_ams2glb",
    "cmd_anf_info",
    "cmd_anf_table",
    "load_textures",
    "main",
    "parse_ams",
    "parse_ams_extra",
    "parse_anf",
    "parse_ans_anf_table",
    "parse_ans_bind",
    "parse_ans_skeleton",
    "write_glb",
]


if __name__ == "__main__":
    main()
