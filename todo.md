# gammaray-py TODO

> 最新条目在最上面。状态记号：`[ ]` 未做 ｜ `[~]` 进行中/部分 ｜ `[x]` 已完成。
> 请登记新条目的时间和状态发生变化的条目相应时间及其更改哈希

> 不执行 Markdown 严格换行：在编辑器下排版易用即可，当前不追求在要求严格的渲染器中完美渲染

> 261212: docs 下 放置了专门的 todo 目录，可以用来放置新功能的功能布局设计文档


## 已完成(第一版)

- [x] `gammaray unpack`(目录 / `.apk` / `-c` / **热更新 cache**) 261120
- [x] 默认输出改为目标旁边的 `out/`(不依赖 pwd) 261120
- [x] `gammaray convert`(tex / models / ui / mat / fx) 261107
- [x] `gammaray prepare`(PNG → raw BGRA `.tex`) 261107
- [x] `gammaray pack`(目录 → `.r` + `filelist_<ver>.r`,200 KiB 分组/分片) 261107
- [x] `gammaray pack-records`(旧记录级 `.r`) 261107
- [x] `gammaray info`
- [x] legacy 定位/导入(`src/gammaray/legacy.py`)

## 回打包/预处理后续

- [ ] `pack` 复刻官方分组(需要服务器打包清单;当前只按 200 KiB 贪心)
- [ ] `pack` 生成服务器 `.z` 并写入准确的 `csize`
- [ ] `prepare --tex-format` 支持 ATF/ETC2/DXT(先确认 shader/格式映射)
- [ ] `prepare` 生成 mip 链
- [ ] GLB → `.ams`(动画/蒙皮/材质字段缺口)
- [ ] APK 重打包/签名(暂不实现)

## 迁移

261104：已经计划将原始工具更名为 deltaxutils 并作为后端工具迁移到该 repo，GammaRay 作为前端，似乎以下迁移意义不大？
deltaxutils 准备不再弃用。

261128: DeltaXUtils 重构已开始，格式实现移入 `deltaxutils/classes`，旧路径保留 shim。

- [x] `classes/common.py`(CCommonFileHead / decode_text / read_text_any) 261128
- [x] `classes/package.py`(.r / filelist / 分片) 261128
- [x] `classes/tex.py`(.tex / ATF / 旧版) 261128
- [x] `classes/models/{ams,ans,anf,glb}.py` 261128
- [x] `classes/gui.py` / `eft.py` / `mtr.py` / `eqp.py` 261128
- [x] `skin_sheet.py` 从 deltaxutils 移到 GammaRay 261128
- [ ] 把构建侧 `rpack.py` / `texbuild.py` 也移入 `classes`(保留 shim)
- [ ] 把 `pkg_*` / `gmz_unpack` 移入 `classes`(保留 shim)
- [ ] `gamma_formats.py` 的 P0 lint(SIM115 / BLE001 / RUF046) 261128 已评估，未批量改

## 功能

- [ ] `convert --jobs N` 并行(先保证串行正确)
- [ ] `convert` 输出 manifest.json(输入/输出/失败清单)
- [x] `convert --ui-json` 导出 gamma2godot `data/gui` JSON 261128
- [x] 目录封包 + filelist(200 KiB 分组/分片) 261107
- [x] `pack` 从根 `version.inf` 推断 filelist 版本,并复制 `etc/`、`version.inf` 到输出 261107
- [x] 输出目录中清理旧的 `filelist_*.r`,避免游戏加载旧表 261107
- [ ] `pack --replace`(只替换指定包、保持原成员顺序)
- [x] `pack` 的成员顺序/大小校验(生成后 `size` 全量自检) 261107
- [x] `unpack` 支持直接读取 APK(zip) 261107
- [ ] 失败重试/断点续跑

## 测试

- [x] `gui-json` 213/213（与 gamma2godot JSON 对照） 261128
- [x] `ruff check src`（pyproject 配置）通过 261128
- [x] `fl-verify` 636/636 261107
- [x] `.eft` 754/754 prop 261107
- [x] `.mtr` 12/12 261107
- [x] `.gui` 213/213 261107
- [x] `ams2glb` role 78/78、fx 59/59 261107
- [x] `convert` smoke test(小目录) 261107
- [x] `pack` gx_dump:成员 2515/2515、内容差异 0 261107
- [x] `prepare` PNG→TEX→PNG 像素差异 0 261107
