# 代码结构

> 当前目标：在**不改变命令行行为**的前提下，把 DeltaXUtils 从单文件逆向工作台
> 拆成可长期维护的格式库；GammaRay 只保留流程编排和面向用户的 CLI。

## 1. 目录

```text
src/
  deltaxutils/
    __init__.py           版本 / 最低 Python 检查
    classes/
      common.py           CCommonFileHead / decode_text / read_text_any
      imaging.py          PNG 写入 / DXT 解码
      tex.py              .tex / ATF / 旧版纹理
      package.py          .r / filelist / 分片
      eqp.py              .eqp 装备表
      gui.py              .gui 解析 / Pillow 渲染 / Godot JSON
      eft.py              .eft 特效
      mtr.py              .mtr 材质
      models/
        common.py         打包顶点 / 法线
        ans.py            骨架 / 绑定
        anf.py            动画 clip / 四元数
        ams.py            模型 piece 树
        glb.py            glTF 2.0 写出
        cli.py            模型工具 CLI
      cli_formats.py      旧版格式 CLI(gui-info / tex-unpack / ...)
    gamma_formats.py      兼容 shim(旧名字 + 旧命令行)
    gamma_models.py       兼容 shim
    # 构建/工具类模块(后续可继续搬进 classes)
    rpack.py              .r 目录封包
    texbuild.py           PNG -> .tex
    pkg_unpack.py / pkg_build.py   .pkg
    gmz_unpack.py         .gmz
    gammahash.py          路径哈希
    hotcache.py           Android 热更新缓存展开
    validate_headersize.py
  gammaray/
    __init__.py           版本 / 最低 Python 检查
    cli.py                unpack / convert / prepare / pack
    legacy.py             DeltaXUtils 导入兼容层
    skin_sheet.py         皮肤表 / 3D 缩略图(前端预览工具)
```

## 2. 分层约定

- `deltaxutils.classes.*`：**格式实现**。只做解析/生成/渲染，不读取 `sys.argv`。
- `deltaxutils.classes.cli_formats` / `models.cli`：逆向调试用命令行，允许打印。
- `gammaray`：产品化流程（默认路径、APK、热更新 cache、批量转换）。
- `gamma_formats.py` / `gamma_models.py`：**只做兼容 re-export**，不再放新实现。
  新代码请直接 `from deltaxutils.classes import ...`。
- 单独格式模块优先于大而全的 `gamma_formats`；新增格式请新建
  `classes/<name>.py`，并在 shim 里补一个旧名字。

## 3. 兼容性

- `python gammaray.py ...`、`python -m gammaray ...`、安装后的 `gammaray` 等价。
- `python src/deltaxutils/gamma_formats.py tex-info ...` 仍可用（shim 会自举
  `src/` 到 `sys.path`）。
- 旧代码里的 `gf.CommonFileHead` / `gf.parse_mtr_file` /
  `gf.cmd_unpack` 等名字继续有效；新增了 `gf.CCommonFileHead` 作为
  libShellClient 对应名。
- `gammaray.legacy` 仍保留“外置 gamma_formats 回退”，但仓库内版本优先。

## 4. Python 版本

最低 **3.10**：

- `pyproject.toml` 的 `requires-python = ">=3.10"`；
- `deltaxutils.MIN_PYTHON` / `gammaray.MIN_PYTHON` 在导入时检查；
- 代码避免 3.11+ 专有特性（`tomllib`、`StrEnum`、`typing.Self` 等）。

## 5. 验证

改动格式代码后至少跑：

```powershell
python -m compileall -q src
python gammaray.py info

# 解析金样本
python src\deltaxutils\gamma_formats.py gui-info <gui> 
python src\deltaxutils\gamma_formats.py eft-info <eft>
python src\deltaxutils\gamma_formats.py mtr-info <mtr>
python src\deltaxutils\gamma_models.py ams2glb <ams> <glb> --ani-root <ani>

# 流程
python gammaray.py convert <small_dir> -o <out> --only tex,models,ui,mat,fx --ui-json
python gammaray.py unpack <assets> -o <out> --only config
```

完整回归仍以 `_agent-sandbox` 的 gx_dump 为准：213 `.gui`、754 `.eft`、
67 `.mtr`、78 role + 59 fx `.ams`。
