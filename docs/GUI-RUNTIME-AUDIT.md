# 1184254514-rgb/fenshuajiang-battle UI 运行时审计

> 审计对象：`D:\DevToEnd\26a_rhythmpaintersgodot\rhythmpainters\fsj-orig`
> 运行时：Godot 4.7.2
> 数据：`_agent-sandbox/gx_dump`（粉刷匠 1.3.3.4.7）
> 结论：**JSON 结构解析基本正确，问题集中在文本层（富文本标签/字典/字体）**。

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

### 2.7 `#P` 未确认

`#P0` / `#P3` 共 9 条。对方会跳过数字，所以不会显示标签；
但语义尚未确认（可能是调色板/段落/间距）。这一项先标为“待定”，
不影响前面几项。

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
4. **P3**：确认 `#P0/#P3` 语义；清理未使用的 `#l[]`/`#h{}` 分支。
5. 加最小回归：用 Godot headless 调 `_parse_rich_segments()`，
   断言上面 6 组标签不残留、链接能注册、字号/描边字段正确。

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
