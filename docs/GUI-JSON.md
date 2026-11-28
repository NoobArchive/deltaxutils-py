# `.gui` -> Godot JSON：调研与导出

> 调研对象：`D:\DevToEnd\26a_rhythmpaintersgodot\rhythmpainters`（gamma2godot）
> 结论：对方已经把 **原始 `.gui` 转成 JSON**，由 Godot 的 `GuiRuntime` /
> `GuiWnd` 重建真实控件树，不再依赖静态 PNG 预览。我们可以直接复用这套模型。

## 1. 对方怎么做的

关键文件（都在 `fsj-orig/`）：

| 文件 | 作用 |
|---|---|
| `GUI_MODEL.md` | JSON 字段说明（最完整的格式文档） |
| `data/gui/*.json` | 213 个 `.gui` 的转换结果 |
| `scripts/gui_runtime.gd` | 读 JSON、建 `GuiWnd`、解析字典文本 |
| `scripts/gui_widgets.gd` | 控件树、状态图、文本、按钮/列表等行为 |
| `scripts/gui_draw.gd` | 原生绘制标志、九宫格/平铺/染色/裁剪 |

他们的转换脚本 `gui2json.py` 在 `mod-work/tools/`，**没有提交到仓库**；
仓库里保留的是产物和运行时代码。因此我们按 `GUI_MODEL.md` + 产物反推字段，
在自己的解析器上实现导出。

### JSON 顶层

```json
{
  "version": 10013,
  "textures": ["", "./../tex/fs_jm009.tex", "..."],
  "window": { "...": "..." }
}
```

- `version` 是 `CCommonFileHead.version`（10013 = `0x271d`）；
- `textures` 与 `.gui` 的 `tex` 依赖顺序一致；`texture_index` 是这里的下标；
- `window` 是根窗口，递归包含 `children`。

### window

核心字段：

```text
class_name / wnd_name
base_fields      this+0x0c style, +0x10 x, +0x14 y, +0x18 w, +0x1c h
field_0x3c       进度条等控件用
text             字体名（"default" / "微软雅黑"）
text_style.raw_fields  this+0x2c 字号, +0x30/+0x34/+0x38 颜色/效果
string_0x64      按钮音效路径（sound\btn_xuanze.mp3）
child_window_infos[0].image_lists   窗口自身的状态图
children         [{ "name": 子窗口名, "window": {...} }]
```

`image_lists[i]`：

```text
header_u32_0x00/0x04/0x08   状态 ID + 两组文字颜色
images[]                    texture_index / source_rect / destination_rect /
                            color_or_flags_u32 / state / substate / ...
groups[]                    group_id(u16) + reserved(u16) + rect(4*f32)
```

运行时只信任 `base_fields`（`gui_widgets.gd` 注释明确说 `window_rect` /
`style_flags` 是推测投影），所以我们的导出也以 `base_fields` + 原始 image list
为准。

## 2. 我们的实现

`deltaxutils/classes/gui.py`：

```python
gui_to_json(g)     # parse_gui() 的结果 -> 上述 dict
```

命令行：

```powershell
# 单个文件
python src\deltaxutils\gamma_formats.py gui-json x.gui out.json

# 整个目录（保留相对路径）
python src\deltaxutils\gamma_formats.py gui-json <gui/cfg> <outdir>

# 产品化流程：PNG + JSON 一起出
python gammaray.py convert <original> --only ui --ui-json
# -> out/converted/ui/gui/**/*.png
# -> out/converted/ui-json/<name>.json
```

## 3. 验证结果

用 gx_dump 的 213 个 `.gui` 与 gamma2godot 的 213 个 JSON 逐字段比较：

```text
files=213 missing=0
version=0 textures=0
image_lists=0 images=0 groups=0 children=0 text_style=0
base_fields 差异=991 项,全部是负坐标:
  我们: -3 (有符号 i32)        对方: 4294967293 (u32 位模式)
```

- 图片状态（`texture_index` / `source_rect` / `destination_rect` /
  `color_or_flags_u32` / `alpha` / `rotation` / `state` / `substate` /
  `field_0x34`）**逐项一致**；
- 状态列表头、group（`group_id` + `reserved_u16` + rect）、子窗口顺序一致；
- 负坐标我们写成有符号数。对方的 `_signed_coordinate()` 同时接受负数与
  u32 位模式，所以两种写法都能跑；有符号更接近 `LoadItem` 实际读取。

## 4. 接到 Godot

1. 把 `ui-json/*.json` 复制到 `fsj-orig/data/gui/`（文件名用 `<name>.json`）；
2. 把转换出的 atlas PNG 按 basename 放到 `fsj-orig/assets/tex/`；
3. 运行时 `GuiRuntime.build("<name>")` 即可；文本字典仍从
   `data/orig/config/dictionary/<首位>.txt` 读取。

这样 UI 不再是“一张截图”，而是可交互的控件树：按钮状态、九宫格、文本换行、
滚动列表都能由 Godot 继续实现。

## 5. 后续

- 把 JSON 导出接进 `gammaray` 的通用 `convert` 已可用（`--ui-json`）；
- 若要做独立预览器，最小方案是复用对方 `gui_runtime.gd` + `gui_widgets.gd`，
  我们只负责产出 JSON 和扁平化贴图；
- **对方运行时的文本层仍有已知问题**（`#c(...)` 链接、`#Y`、`#R`、`#u`、
  `#f`、`#e`），详见 [`GUI-RUNTIME-AUDIT.md`](GUI-RUNTIME-AUDIT.md)；
- 尚未覆盖：`.gui` 的 group/九宫格语义已原样保留，但 Godot 端如何消费由对方
  的 `gui_draw.gd` 决定，我们不在导出阶段做二次解释。
