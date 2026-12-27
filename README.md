# CozyTech 温馨生电 1.21.11

基于原 `1.21.1-Fabric 0.16.14` 生电整合包升级重制的 **Minecraft 1.21.11 + Fabric Loader 0.20.1（Java 21）** 整合包工程，兼顾生电效率与温馨原版观感。支持单人游玩与 LittleSkin 外置验证自建服。

## 亮点

- **生电核心**：Carpet 1.4.194、GCA 2.12.11、Litematica 0.26.17 / Printer 3.2.1B、MaLiLib、Syncmatica、Tweakeroo、MiniHUD、Item Scroller；假人默认驻留（`fakePlayerResident=true`）
- **魔改铁砧**：NoExpensive（11 组互斥附魔共存、`max_leve=39`）+ TaxFreeLevels + Grind Enchantments，砂轮不耗原装备、铁砧不涨惩罚
- **连锁与搬运**：FTB Ultimine 默认开启、Carry On、Inventory Profiles Next、Mouse Tweaks 等
- **视觉**：Complementary Reimagined r5.10.1 + Euphoria Patches 1.11.8（默认）+ MakeUp Ultra Fast 9.6b（低配）；精简为 8 个启用材质（3D Default / Dimensionalized 3D Essentials / FA+Player / Better Beds / Emissive Glowing Ores / Seamless Glass / Xaero 汉化 / Sodium 汉化）；ReplayMod 自动录像
- **丝滑动作**：SmoothPlayerAnimations 2.1.0 + FA+Player + Not Enough Animations + Wavey Capes + 3D Skin Layers + Fancy World Animations
- **小地图**：Xaero's Minimap / World Map + 汉化 + XaeroPlus + playerposition，默认配置随包分发
- **性能优化**：Sodium / Iris / Lithium / FerriteCore / C2ME / EntityCulling / More Culling / BadOptimizations / Clumps / ThreadTweak
- **游戏外备份**：`backup.py` 替代已移除的 QuickBackupMulti，客户端/服务端双 profile、文件锁检测、原子写、轮换保留

## 规模

| 项目 | 数量 |
|---|---|
| 客户端模组 | 79（全部实测加载） |
| 服务端模组 | 28 |
| 启用材质包 | 8（聚焦 3D 与丝滑动作，含矿物发光与无缝玻璃覆盖包） |
| 光影 | 2 套 |
| 自动化测试 | 73 项全部通过 |

## 使用

整合包本体以 Modrinth `.mrpack` 形式发布在 [Releases](../../releases)，拖入 HMCL / Modrinth App / Prism 即可自动下载 1.21.11 + Fabric Loader 0.20.1 与全部依赖。服务端包见 Release 附件。

从源码重新构建（需 Java 21、Python 3，并配置好本地 Minecraft/HMCL 目录）：

```bash
export MC_DIR="/path/to/.minecraft"          # 可选，默认 ~/.minecraft
export COZYTECH_INSTANCE="1.21.11-Fabric-CozyTech"  # 可选
python3 tools/build_pack.py                  # 确定性生成 .mrpack 与服务端 zip 并校验
python3 tools/build_pack.py --check          # 仅校验已有产物
python3 -m unittest discover -s tools/tests -v  # 73 项测试
```

## 仓库结构

- `tools/`：构建、装配、依赖解析、备份、实机测试驱动与自动化测试
- `manifests/`：客户端模组与资源清单（含 Modrinth 哈希与下载地址）
- `reports/`：构建报告与测试输出
- `docs/交付说明.md`：完整说明（配置、隐私清理、测试结果、已知现象、维护方法）

## 说明

本仓库仅包含自制脚本、配置、清单与文档，**不含任何第三方模组、材质、光影或投影的二进制文件**；这些资源按各自原作者的许可从 Modrinth 等平台获取，版权归原作者所有。整合包内的 LittleSkin 外置验证配置仅用于自建服，不含任何账户凭据。
