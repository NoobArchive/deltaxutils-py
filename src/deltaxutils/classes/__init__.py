"""Gamma 资源格式实现。

按格式拆成独立模块,`gamma_formats.py` 仅保留兼容 re-export;

模块划分:
  common    CCommonFileHead / 文本解码
  imaging   PNG 写入 / DXT 解码
  tex       .tex / ATF / 旧版纹理
  package   .r 包与 filelist
  eqp       .eqp 装备表
  gui       .gui 窗口树 / 渲染 / Godot JSON
  eft       .eft 特效
  mtr       .mtr 材质
  models    .ams/.ans/.anf/GLB
"""



