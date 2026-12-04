# gamma2godot GLB 与 DeltaXUtils GLB 对比

> 对象：`D:\DevToEnd\26a_rhythmpaintersgodot\rhythmpainters\fsj-orig\assets\models`
> 对照：`D:\粉刷匠大作战\2608新的逆向计划！\V3-1.3.3\out\converted\models`
> 数据基准：粉刷匠 1.3.3.4.7，132 个同名模型
> 日期：2026-12-04

## 1. 结论

两边**顶点/UV/蒙皮数据一致**，主要差异在：

1. 对方的顶点坐标是 **ours / 64、Z 取反**，法线 Z 取反，三角形绕序反转；
2. 对方默认写入**全部动画 clip**，我们的 `convert` 默认不写动画；
3. 对方所有材质固定 `alphaMode: MASK`，且每个 primitive 一个材质；
   我们的材质来自 `.mtr`，`OPAQUE/BLEND/ADDITIVE` 和 `doubleSided` 会更准确；
4. 对方模型贴图有 **12 个 R/B 通道对调**，全部是 `.tex format=3` 的裸 BGRA；
   我们这 12 个是正确的。`p_001`（节奏粉刷匠 1 号）就在其中。

## 2. 几何：同一份顶点，不同坐标约定

以 `p_001` 为例（435 + 8 顶点，两个 primitive）：

```text
             ours                         theirs
POSITION     原始引擎单位                 ours / 64，Z 取反
NORMAL       原始                          Z 取反
TEXCOORD_0   相同                          相同
JOINTS_0     相同                          相同
WEIGHTS_0    相同                          相同
索引          [0,1,2, 1,0,3, ...]          [0,2,1, 1,3,0, ...]（绕序反转）
```

映射关系实测：

```text
theirs.position = (ours.x/64, ours.y/64, -ours.z/64)   max diff 0.0039
theirs.normal   = (ours.x, ours.y, -ours.z)            max diff 7.3e-6
```

顶点数、UV、joint/weight 完全一致，说明**蒙皮和 UV 拆分没有差别**。
如果直接拿两套 GLB 混在同一场景里，会出现 **64 倍尺寸差异和镜像方向**；
对方项目应当是按 1/64 单位 + Z 取反的约定使用这些模型。

## 3. 动画：对方默认全量，我们默认不带

`p_001`：

| | 我们（`convert` 默认） | 我们（`--clips`） | 对方 |
|---|---:|---:|---:|
| GLB 大小 | 138 KB | 503 KB | 696 KB |
| 动画数 | 0 | 10 | 10 |
| 名称 | — | bind/chat/fly_die/rb1/run_w/sprint/stand/stand1/stand2/stand_rest1 | 相同 |

`p_002` 对方 8 clip、`box01` 3 clip、`dichonglang3` 1 clip；我们默认都不写。
对方动画里会给每根骨同时写 rotation/translation/scale（p_001 87 channels），
我们只写实际存在的轨道（29 channels），视觉结果相同但文件更小。

如果要在 Godot 里对比动画，请用：

```powershell
python gammaray.py convert <original> --only models --clips
```

## 4. 材质

| 项目 | 我们 | 对方 |
|---|---|---|
| 材质数量 | 按纹理共用（p_001: 1） | 每个 primitive 一个（p_001: 2） |
| alphaMode | 读 `.mtr`：OPAQUE/BLEND/ADDITIVE | 固定 `MASK` |
| doubleSided | 读 `.mtr` + 绕序检查 | 固定 `false` |
| 材质名 | 纹理名（`p_001_t01.tex`） | 无 |

`p_045` 是明显例子：我们的 GLB 是 `doubleSided: true`，对方是 `false`；
对方固定 `MASK` 也会让带 alpha 的材质出现硬切边，而不是 `.mtr` 指定的混合模式。

## 5. 贴图：12 个模型 R/B 对调

对 132 个同名模型逐个提取 GLB 内嵌 PNG，比较通道：

```text
完全一致或仅轻微差异：120
R/B 对调：12
```

R/B 对调的模型：

```text
p_001
p_021
p_028c
p_044
l_p_003a
l_p_003b
l_p_003c
l_p_004b
l_p_004c
obj_05
obj_06
jiezouxian
`

对应源纹理：p_001_t01.tex、p_021_t01.tex、p_028c_t01.tex、
p_044_t01.tex、l_p_003{a,b,c}_t01.tex、l_p_004{b,c}_t01.tex、
obj_05_t01.tex、obj_06_t01.tex、jiezouxian.tex。``

这 12 个的源 `.tex` 全部是：

```text
version 0x2717
format  3      # raw RGBA/BGRA
storage 0
```

而 `p_002`、`p_004`、`p_022`、`p_045`、`box01` 等是
`format=0, storage=4`（ATF/压缩块），对方解出来是正常的。

以 `p_001` 为例：

```text
ours   mean RGB = 134.5, 87.6, 83.8
theirs mean RGB = 83.8, 87.6, 134.5   # R/B 对调
外部 p_001_0.png 与 GLB 内嵌图一致
```

结论：**对方的解包器把 `format=3` 的裸 BGRA 当成 RGBA 写 PNG 了**，
不是 GLB 导出器的问题。我们的 `TexFile.first_level_rgba()` 对 `format=3`
走 `_swap32`，所以输出正确。

### 修复方式

1. 修对方解包器：`format=3` 写 PNG 前交换 R/B；
2. 已导出的 12 个模型重新生成 GLB；
3. 如果只想救当前 Godot 工程：把 GLB 内嵌 PNG 换成我们的
   `V3-1.3.3/out/converted/tex/...` 同名 PNG，再重写 GLB 的
   `bufferViews`/`buffers` 长度（不能只换外部 `_0.png`，
   Godot 的 `.glb` 使用的是内嵌图）。

## 6. 复现

```powershell
# 生成带全部 clip 的对照
python src\deltaxutils\gamma_models.py ams2glb ^
  <gx_dump>\role\mod\p_001.ams <out>\p_001_clips.glb ^
  --ani-root <gx_dump>\role\ani ^
  --tex-root <V3-1.3.3>\out\converted\tex ^
  --clips
```

对比脚本思路：

1. 解析 GLB 的 JSON chunk 和 BIN chunk；
2. 用 `accessors` 读取 POSITION/NORMAL/TEXCOORD/JOINTS/WEIGHTS；
3. 提取 `images[bufferView]` 的 PNG，比较 R/B；
4. 对比 `animations[].name`、`materials[].alphaMode/doubleSided`。
