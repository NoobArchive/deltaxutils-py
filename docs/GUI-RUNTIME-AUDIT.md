# 1184254514-rgb/fenshuajiang-battle UI 运行时审计

> 审计对象：`D:\DevToEnd\26a_rhythmpaintersgodot\rhythmpainters\fsj-orig`
> 运行时：Godot 4.7.2
> 数据：`_agent-sandbox/gx_dump`（粉刷匠 1.3.3.4.7）
> 结论：**JSON 结构解析基本正确，问题集中在文本层和图像颜色状态。**

## 0. 2026-11-30 复测：三张截图对应的根因

这一轮用最新 `fsj-orig` + Godot 4.7.2 实跑，并对照原版截图：

1. **整屏黄/暗滤镜**的根因是 `gui_draw.gd` 把图像状态的
   `param_0x24_raw_u8` 当成“饱和度百分比”：
   - 普通状态 `alpha=255` → `saturation=2.55`，所有图被强制加饱和；
   - `fs_jm001` 全屏遮罩 `alpha=0`、`color_or_flags_u32=0xE0000000`，
     本应完全透明，却因为 alpha 没参与乘法而画成深色全屏遮罩。
   该字节实际是 **alpha，但只在 `u[1] & 1` 时作为透明度使用**；
   像 `fsj_zjm` HUD 顶栏这种 `u[1]=8, alpha=0` 的图，仍应靠
   `color_or_flags_u32` 的 alpha（如 `0x27363636`）显示。
   第一版无条件乘 alpha 会把这些 HUD/赛事背景抹掉，最终按 `u[1] bit0` 门控。
2. **“距离本赛季结束”提前换行 + 数字没放大**：
   - `#f80` 没有应用，数字仍是窗口字号 55；
   - `_draw_rich_text` 用 `size.x - 8.0` 作为换行宽度；该窗口宽 387，
     7 个 55px 汉字正好 385，被 379 的阈值挤成两行。
3. **下方说明文本的对齐**：`900009cd` 的 style 是 `0x65000000`
   （水平/垂直居中），原版/正确行为就是居中；`#P*` 只覆盖对齐位。
   我们第一版误把它改成左/上，已恢复“默认沿用窗口 style”；
   `900009cf` 的 `#P3` 则覆盖为左/垂直中。
4. **长文本溢出且不能滚动**：`CGRichWnd` 的滚动上限只统计子 Control，
   富文本本身的高度没有计入；`_draw_rich_text` 也没有应用 `scroll_y`，
   且 `clip_contents` 对 rich 为 false。金币规则/EULA 长文因此越界。

下面第 2 节保留逐标签审计；第 5 节记录本轮已落地的修复。

## 1. 结构层：没有发现系统性错误

用我们自己的解析器导出 213 个 `.gui`，与对方 `data/gui/*.json` 逐项比较：

```text
version / textures                 0 差异
children 顺序                      0 差异
base_fields                        991 项差异，全部是负坐标：
                                   我们 i32(-3)，对方 u32(4294967293)
image_lists header                 0 差异
images 的 texture/source/dest/     0 差异
  color/alpha/rotation/state
groups                             0 差异
text_style.raw_fields              0 差异
```

负坐标两种写法对方运行时都能通过 `_signed_coordinate()` 处理，不算错误。
`window_rect` / `style_flags` 是推测字段，运行时不用。

## 2. 文本层：已确认的问题

用 Godot 4.7.2 headless 直接调用对方的
`GuiRuntime.resolve_text()` / `GuiWnd._parse_rich_segments()` 做了实测。

### 2.1 `#c(...) ... #c()` 链接/颜色作用域未解析（高优先级）

原始 Lua 里实际使用的是：

```lua
local szMsg = "#u#c("..szHyplink..")"..szContent.."#c()";
```

共 6 处，包括组队邀请、赛事公告、`showplayerinfo` 玩家信息链接：

```text
lua/ShellClientLua/gamestart/CRaceWnd.lua
lua/ShellClientLua/ui_team/CRaceRoomWnd.lua
lua/ShellClientLua/ui_team/CSecretMatchWnd.lua
lua/ShellClientLua/ui_team/CTeamMatchWnd.lua
lua/ShellCommonLua/protocal/PrtShellWorld2Client.lua
```

对方 `_parse_rich_segments()` 只识别 `#cRRGGBBAA`（8 位十六进制），
遇到 `#c(joinroom 2 123)` 会原样输出：

```text
输入: #u#c(joinroom 1 123)队伍邀请#c()
输出: #c(joinroom 1 123)队伍邀请#c()
```

同时 `rich_links` 为空，`#c()` 之后的链接点击逻辑也拿不到目标。
这不是纯视觉问题：赛事公告/组队邀请的点击会失效。

另外，对方实现了 `#l[...]` / `#h{...}` 链接语法，但当前语料和 Lua 里
实际出现的是 `#c(...)`；`#l`/`#h` 看起来是未被使用的猜测实现。

### 2.2 `#Y` 未识别，按字面显示

字典里有 4 条使用 `#Y`，其中 3 个静态界面会直接显示：

| 界面 | 文本 |
|---|---|
| `fsj_jiesuan.gui` | `超过了世界上#Y85.12%#n的玩家！` |
| `fsj_tuanzhankaifangtishi.gui` | `解锁团战，获得#Y战斗技能#n，你hold得住吗？！` |
| `fsj_xianshikaifangtishi.gui` | `时间结束后，按总分（#Y领地分+击杀分+连击分#n）结算排名！` |

Godot 实测：

```text
输入: 超过了世界上#Y85.12%#n的玩家！
输出: 超过了世界上#Y85.12%的玩家！
```

`#n` 能复位颜色，但 `#Y` 没有被消费，文本里留下 `#Y`。
从上下文看 `#Y` 是黄色高亮标签（至少应被消费，不能显示字面量）。

### 2.3 `#R` 被当成换行

字典里 `#r` 出现 521 次，全部是换行；`#R` 只有 1 次：

```text
1c000023  啊哦，你被#R%s#n击杀了!
```

对方把 `#r` 和 `#R` 都当换行：

```text
输入: 啊哦，你被#R%s#n击杀了!
输出: 啊哦，你被\n%s击杀了!
```

这里 `#R` 明显是包住玩家名的红色标签（否则会在“被”后面断行），
不是换行。应只让 **小写 `#r`** 换行。

### 2.4 `#u` 下划线被丢弃

字典里 53 条、106 个 `#u`，典型是：

```lua
"#u#c("..szHyplink..")"..szContent.."#c()"
```

以及：

```text
9c000010  #u游客登录#u
```

对方解析器会消费 `#u`，但没有记录下划线状态，也不画下划线：

```text
输入: #u游客登录#u
输出: 游客登录
```

文本还在，但下划线丢失；如果 `#c(...)` 修好，链接的下划线也需要一起补。

### 2.5 `#fNN` 字号未应用

字典里 22 条、26 个 `#f`，值是 12/15/20/25/27/36/80，`#f0` 是复位。
对方解析器只跳过数字，不改变字号。静态界面里的两个明显例子：

| 界面 | 文本 | 窗口字号 `i[0]` | 期望 |
|---|---|---:|---:|
| `fsj_haoyou_chazhao2.gui` | `扫码下载游戏#P0#f15（要用浏览器打开喔）` | 28 | 括号内 15 |
| `fsj_saijijieshutips.gui` | `距离本赛季结束#P3还有#{#f80#cff5186ff#effead9b1%d#}天` | 55 | 数字 80 |

还有动态文本：

```text
00000273  #f36提前出局！#f0#P0(没有足够空地复活）
```

`#f36` 应该是 36px，对方会继续用窗口字号，结算/死亡提示的字号会偏小。

### 2.6 `#e` 描边色被忽略

字典里 16 条 `#eRRGGBBAA`，例如：

```text
00000336  #f12#cff101010#e13000000#P0(连接中...)
00000404  #{#r#cffdeff08#e3118c529#f20 无需批准#}
900009cf  距离本赛季结束#P3还有#{#f80#cff5186ff#effead9b1%d#}天
```

对方只解析 `#c` 颜色，`#e` 会被跳过但不参与绘制；
描边仍用状态表 `c`（secondary）或透明，深色文字可能失去原本的描边。

### 2.7 `#P` 是对齐，且 `CGRichWnd` 默认不是窗口 style

`#P0`…`#P8` 共 9 条，按 `text-and-formatting.md` 映射到
`0x08000000`…`0x02000000` 的对齐位。对方完全忽略 `#P`。

`CGRichWnd` 默认**沿用窗口 `style_flags`**（例如 `0x65000000` =
水平/垂直居中），`#P` 只覆盖对齐部分，不是把默认改成左/上。
实测 `fsj_saijijieshutips`：

```text
900009cd  style=0x65000000  无 #P  -> 居中（原版一致）
900009cf  style=0x60000000  #P3   -> 左/垂直中
```

第一版把 rich text 默认改成左/上，导致 900009cd 偏离原版；已恢复。

### 2.8 字典解码：已检查，没有 BOM 问题

- 15 个字典是 UTF-16LE + BOM，1 个是 UTF-8 + BOM；
- Godot 的 `get_string_from_utf8()` 会自动去掉 UTF-8 BOM，
  `get_string_from_utf16()` 配合手动 slice 也能正确解码；
- 静态 1251 个 `wnd_name` 全部能在字典里找到，没有缺失；
- 所以“文本乱码/找不到”不是字典 BOM 导致的。

## 3. 建议修复顺序

1. **P0**：加 `#c(...)` / `#c()` 链接作用域；只让 `#r` 换行，`#R` 作为红色；
   `#Y` 至少消费掉，最好映射黄色。
2. **P1**：`#fNN` 按 run 设置字号；`#eRRGGBBAA` 作为描边色传入
   `_draw_text_line()`。
3. **P2**：`#u` 记录下划线并在 run 下画线；链接文本默认下划线。
4. **P1**：`#P0..8` 按表格改对齐；`CGRichWnd` 默认沿用窗口 style，
   `#P` 只覆盖对齐位；清理未使用的 `#l[]`/`#h{}` 分支。
5. 加最小回归：用 Godot headless 调 `_parse_rich_segments()`，
   断言上面 6 组标签不残留、链接能注册、字号/描边/对齐字段正确。

## 4. 复现命令

```powershell
# 直接跑对方解析器（不启动游戏）
Godot_console.exe --headless ^
  --path <...>\fsj-orig ^
  --script test_rich.gd
```

`test_rich.gd` 里：

```gdscript
var w = GuiRuntime.build("fsj_jiesuan")
print(w._parse_rich_segments("超过了世界上#Y85.12%#n的玩家！"))
print(w._parse_rich_segments("啊哦，你被#R%s#n击杀了!"))
print(w._parse_rich_segments("#u#c(joinroom 1 123)队伍邀请#c()"))
```


## 5. 2026-12-04 本地修复（Fork 已提交 `deb846a`，主逻辑 `81f2e88`）

在 `D:\DevToEnd\26a_rhythmpaintersgodot\rhythmpainters` 做了两处代码修改，
提交 `deb846a fix(gui): resolve merge duplicates and keep rich text clipping`
（主逻辑来自 `81f2e88 fix(gui): gate image alpha and preserve rich text alignment`），
仅动 `fsj-orig/scripts/gui_draw.gd` / `gui_widgets.gd`。

### 5.1 图像 alpha / 饱和度

- `decode_image()` 不再把 `param_0x24_raw_u8` 当饱和度、`param_0x28_raw_i8`
  当色相；只在 JSON 显式提供 `saturation` / `hue` 时使用；
- `param_0x24_raw_u8` 作为 alpha **仅当 `u[1] & 1` 时**乘进
  `color_or_flags_u32` 的 alpha：
  - `fs_jm001`（`u1=1, alpha=0`）全屏遮罩正确丢弃；
  - `fsj_zjm` HUD 顶栏（`u1=8, alpha=0, k=0x27363636`）仍按 `k` 显示；
  - 赛事/HUD 背景不会再被无条件 alpha 乘没。

### 5.2 富文本

- 重写 `_parse_rich_segments()`：支持 `#R/#G/#B/#Y/#K/#W/#A/#M/#N/#V`、
  `#cRRGGBB(AA)`、`#c(...)` / `#c()`、`#e`、`#f`（最多两位）、`#P0..8`、
  `#u`、`#b`、`#{/#}`、`##`；
- 新布局 `_layout_rich_text()`：按 run 的字号计算宽度/行高；
- `_draw_rich_text()`：默认沿用窗口 `style_flags`，`#P` 只覆盖对齐位；
  换行宽度改为 `size.x - 2`；按 `scroll_y` 偏移并裁掉不可见行；
- `get_vertical_scroll_max()` 把富文本总高度计入；`CGRichWnd`
  的 `clip_contents` 打开；
- `#u` 画下划线；`#e` 作为描边色；`#c(...)` 注册为 `rich_links`。

### 5.3 验证

用 Godot 4.7.2 直接渲染 `fsj_saijijieshutips`：

- 标题/正文不再有黄/暗滤镜；
- “距离本赛季结束”恢复一行；
- `%d` 占位符按 `#f80` 放大（静态 JSON 没有 Lua 替换，所以显示 `%d`）；
- 下方说明保持 `style=0x65000000` 的居中（与原版一致）。

用 `fsj_jinbitishi` 的长文本验证：

```text
CGRichWnd 940x418, 文本 15 行 / 510px
scroll_max = 92
set_scroll_vertical_pos(60) -> 文本随 scroll_y 上移，越界行被裁掉
```

截图：`_agent-sandbox` 外的临时目录
`C:\Users\Mizukoud\AppData\Local\Temp\opencode\gammaray_refactor\shot.png`
（倒计时）与 `shot2.png`（长文本滚动）。
