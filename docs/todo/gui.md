# GUI 编辑/查询 CLI 规划

目标:让 Agent 和人都能安全地读取、比较、修改 `.gui`,
而不是靠“在二进制里找一个唯一的整数”这种一次性手段。

## 1. 现状

`deltaxutils.classes.gui` 已有:

- `parse_gui()` / `parse_gui_tree()`;
- `gui-info` 输出窗口树/class/name/rect/state/deps;
- `gui-render` 用 Pillow 合成预览;
- `gui-json` 导出 Godot JSON。

还没有:

- 节点在原始 `.gui` 里的字节偏移;
- 字符串/状态/children 的可写模型;
- writer / round-trip 校验;
- 针对单个控件的 CLI 修改接口。

### 1.1 实际案例

`1.1.6.10` 的 `gui/cfg/fsj_shezhi.gui`:

```text
B_xinshouyindao rect = (754000, 456, 162, 62)
画布 = 1280×720
```

`754000` 是画布外坐标,按钮实际不可见。手工修改:

```text
offset 0x168d: 754000 -> 754
```

可以显示,但只是一次性 byte patch;没有通用性。

## 2. 数据模型

建议新增 `GuiDocument`,不要只返回裸 dict:

```python
class GuiDocument:
    raw: bytes
    head: CommonFileHead
    extra_off: int
    extra_size: int
    tree: dict
    offsets: dict[str, int]   # 稳定路径 -> 关键字段偏移
```

每个节点建议保留:

```text
path             root/B_xinshouyindao
class            CGButton
name             9000009d
rect             [x, y, w, h]
rect_off         0x168d
style/f/g/h      u32
skin             str
text             dictionary 解析后的文本
children[]       sub state
windows[]        child windows
raw_start/end    原始记录范围
```

### 2.1 两条编辑路线

**Patch-only(先做)**

- 只改固定宽度字段:`f[1..4]`、`g`、`h`、`i`、`f30`;
- 不改变文件长度/结构;
- 写入后重新 parse,要求 `exact == True` 且 `used == extra_size`;
- 失败自动回滚。

**Rebuild(后做)**

- 修改任意字符串、state、children;
- 重新序列化 extra;
- 更新 `CCommonFileHead.extra_size` 和 main 偏移;
- 需要 `GuiWriter` + round-trip 测试。

## 3. CLI 设计

建议挂在 `gammaray gui ...` 下,复用现有入口:

```text
gammaray gui list    <gui> [--json] [--flat] [--hidden]
gammaray gui get     <gui> <selector> [--json]
gammaray gui set     <gui> <selector> --x 754 --y 456 [--w 162 --h 62]
gammaray gui move    <gui> <selector> --dx 10 --dy -5
gammaray gui hide    <gui> <selector>
gammaray gui show    <gui> <selector>
gammaray gui diff    <a.gui> <b.gui> [--json]
gammaray gui audit   <gui> [--json]
gammaray gui apply   <patch.json> [--dry-run] [--pack]
gammaray gui render  <gui> -o preview.png ...
```

### 3.1 Selector

优先名字,重复时用路径/索引:

```text
--name B_xinshouyindao
--path root/B_xinshouyindao
--index 0
```

### 3.2 JSON 输出

```json
{
  "path": "root/B_xinshouyindao",
  "class": "CGButton",
  "name": "9000009d",
  "text": "新手引导",
  "rect": [754, 456, 162, 62],
  "raw_rect": [754000, 456, 162, 62],
  "visible": true,
  "offsets": {"rect": "0x168d"}
}
```

`visible` 不能只看某个 flag:Gamma 不少 UI 通过 **画布外坐标**
隐藏控件,所以 audit 必须同时看 rect 和 class。

### 3.3 Agent 友好的规则

- 所有命令支持 `--json`;
- 写操作默认 `--backup`,支持 `--dry-run`;
- 不交互、不弹确认;
- 出错返回非 0,JSON 里带 `error`/`hint`;
- 写入原子化:临时文件 + rename;
- 修改后自动 `validate`;
- `--pack` 调 `gammaray pack`,而不是自己复制 `.r`。

## 4. `gui apply` 补丁格式

```json
{
  "edits": [
    {
      "file": "gui/cfg/fsj_shezhi.gui",
      "select": {"name": "B_xinshouyindao"},
      "set": {"x": 754, "y": 456}
    }
  ]
}
```

```text
gammaray gui apply patch.json --dry-run
gammaray gui apply patch.json --backup
gammaray gui apply patch.json --pack
```

适合 Agent 生成小补丁,不需要理解整个 GUI 二进制。

## 5. 可以做哪些 UI 配置

### 5.1 布局/可见性

- 调整控件 rect;
- 把 debug/未完成按钮移入或移出画布;
- 适配 16:9 / 18:9 / 刘海屏;
- 调整窗口层级/显示顺序;
- 统一缩放/锚点。

### 5.2 文案/多语言

- 通过 dictionary id 找到控件文本;
- 修改 `name` 引用或 dictionary;
- 批量导出/导入文本表;
- 对比不同版本文案差异。

### 5.3 皮肤/图集

- 替换 state 的 `tex` 依赖;
- 调整 `uv`/`dst`/`alpha`;
- 检查 atlas 越界/缺失;
- 为 gamma-next/Godot 导出 UI JSON。

### 5.4 审计

`gui audit` 可以专门找:

- 画布外控件(`x`/`y` > 画布);
- 代码已不引用的 dead control;
- 重名窗口;
- 缺失 texture/state;
- 负宽/负高/翻转;
- 全透明/无 state 的控件;
- 不同版本之间的 UI 差异。

`B_xinshouyindao` 就是“画布外 + 死功能”的典型。

## 6. 实现阶段

### Phase 1

- 给 `_GuiReader` 增加 offset 记录;
- `GuiDocument` 保存 raw/offset;
- `gui list/get/set/move/hide/show/audit`;
- 只支持固定字段,不做 rebuild;
- 单元测试覆盖:
  - 1.1.6.10 `fsj_shezhi.gui`;
  - 1.3.3 `fsj_xinshouzhiyin_duihua.gui`;
  - 古域2 `gui` 版本 0x2714。

### Phase 2

- 字符串长度不变/变化支持;
- state 编辑;
- `gui diff/apply`;
- `--pack`。

### Phase 3

- 结构编辑/复制/删除窗口;
- `gui build` 从 JSON 重建;
- round-trip 全量回归。

## 7. 开放问题

- 0x2714 旧版与 0x271d 新版 state 大小不同,writer 要按 version 分支;
- `windows` 顺序是否影响命中/焦点;
- `h`/`g`/`f[0]` 的准确语义仍不完全清楚;
- 部分控件用画布外坐标隐藏,`hide/show` 需要记录原始 rect;
- 文本 `name` 首字符是字典标记,不能当普通字符串写回;
- `gui pack` 可能包含全量资源,后续可考虑只打包变化的 `.gui`。

## 8. 当前一次性操作记录

`1.1.6.10`:

```text
fsj_shezhi.gui @ 0x168d
B_xinshouyindao x: 754000 -> 754
```

打包:

```text
gammaray pack <out/original> --version 1.1.6.10
```

产物:

```text
out/datarel-20261212211349
```

注意:该按钮的 `StartGuide` 实际打开 `CHelpWnd`,
不是 `guide.xml` 教程;布局修复只恢复“简单指引图”入口。
