CozyTech 温馨生电 1.21.11  (v1.0.4)
=====================================
基于原「1.21.1-Fabric 0.16.14」生电整合包升级重制：Minecraft 1.21.11 + Fabric Loader 0.20.1（需要 Java 21）

一、已配置好的默认项
- 光影：默认 Complementary Reimagined r5.10.1 + Euphoria Patches 1.11.8
  * 首次启动时 EuphoriaPatcher 会自动生成 "ComplementaryReimagined_r5.10.1 + EuphoriaPatches_1.11.8" 文件夹，属于正常现象，请勿删除
  * 另附轻量 MakeUp Ultra Fast 9.6b（低配首选），可在「选项 → 视频设置 → 光影包」中切换（O 键可快捷打开）
- 材质（精简为 8 个启用，聚焦 3D 与丝滑动作）：
  * 3D 底层：3D Default v1.16.1（原版风 3D 方块/物品模型，含 1.21.11 专用 overlay）、§6Dimensionalized 3D Essentials 1.7.1（凸出式 3D 方块，1.21.11 原生）
  * 矿物发光：Emissive Glowing Ores 26.4（纯 `_e` 自发光叠加层，让矿石矿点在暗处发亮；由已装的 Continuity 提供 OptiFine 自发光支持，不改基础贴图与模型，与 3D Default 无冲突）
  * 无缝玻璃：Seamless Glass（本地生成的小覆盖包，仅还原原版玻璃方块 / 染色玻璃 / 玻璃板模型；3D Default 的 3D 玻璃模型会在每个方块边界露出厚度边并遮住 Continuity 的连通纹理，本包排在 3D Default 之上即可恢复无缝玻璃；关掉它则回到 3D 玻璃）
  * 必需汉化：Xaero 汉化、Sodium 汉化
  * 玩家动作与 3D 床：FA+Player v1.1（Fresh Animations 官方玩家动作扩展，EMF CEM）、§lBetter Beds 3.0（3D 床模型）
  * 其余材质包已取消启用、文件名前加 `Z` 留在本地资源包文件夹，按字母序排在最底部；整合包不再附带，需要时可在「资源包」界面自行启用
- 调试快捷键（1.21.11 新机制）：先按住「调试修饰键」(F3) 再按对应键 —— F3 切换调试叠加层、F3+B 显示判定箱、F3+G 显示区块边界、F3+H 显示高级提示框、F3+F6 打开调试选项界面、F3+F4 游戏模式切换器、F3+N 循环旁观模式、F3+C 复制位置；macOS 若 F3 被调度中心占用，请在 系统设置 → 键盘 → 键盘快捷键 → 功能键 中开启「将 F1、F2 等键用作标准功能键」
- 魔改铁砧：NoExpensive（MineConf 配置：11 组互斥附魔共存、最大修理等级 39）+ TaxFreeLevels（砂轮不耗原装备、铁砧不涨惩罚）+ Grind Enchantments
- 连锁挖矿：FTB Ultimine 默认开启（64 格 / 20.0）；搬运：Carry On 默认开启
- Carpet 默认规则（config/carpet/default_carpet.conf）：语言 zh_cn、fakePlayerResident=true（假人驻留）、openFakePlayerInventory=true
- ReplayMod：单人自动录像（recordServer=false，进服不自动录）
- MASA 系配置沿用原包：Tweakeroo 精准放置、Litematica easyPlaceHold 等
- 性能优化：Sodium 0.8.15 + Iris 1.10.8 + Sodium Extra（含 macOS 降低分辨率）+ Lithium + FerriteCore + Krypton + ImmediatelyFast 1.14.5 + Gnetum 4.8.0（HUD 分帧缓存，与 ImmediatelyFast 官方声明完全兼容）+ Dynamic FPS + EMF/ETF
  * 追加：C2ME 0.3.6（区块生成/加载并发）、EntityCulling 1.12.3（遮挡剔除）、More Culling 1.6.2（树叶/方块面剔除）、BadOptimizations 3.0.1、Clumps（经验球合并）、ThreadTweak（线程优先级）
  * 低配建议：视频设置里渲染距离 10~12、模拟距离 8、实体阴影关、粒子「减少」，光影用 MakeUp Ultra Fast
- 动作优化（均为客户端视觉向，不改玩法）：
  * **SmoothPlayerAnimations 2.1.0（核心，真正的丝滑人物动作）**：四肢与脊柱可弯曲的分段模型，走路/奔跑/潜行/跳跃/游泳/攀爬各自流畅过渡、脚不滑步、头部与上半身跟随视线、起跑与转身身体倾斜、二连击与从腰间/肩部取物动画，内置 CEM 引擎可播放玩家动画资源包
  * **FA+Player v1.1（资源包，已默认启用）**：Fresh Animations 官方玩家扩展，配合 SPA/EMF 呈现丝滑的第一/第三人称玩家动作
  * 细节补强：Not Enough Animations 1.12.8（第一/第三人称动作同步，含 EMF 兼容补丁）、Wavey Capes 1.11.4（披风物理摆动）、3D Skin Layers 1.12.0（3D 皮肤层）、Fancy World Animations 1.3.15（门/活板门/拉杆/按钮平滑动画）、Countered's Smooth Steps 1.1.0（上下台阶平滑镜头）
- 小地图：Xaero's Minimap 26.6.2 + Xaero's World Map 1.47.2（已带 Xaero 汉化材质与默认配置，进游戏即显示坐标/区块坐标/实体雷达，; 键打开世界地图，B 键放路径点）+ XaeroPlus 2.37.4（雷达/区块网格等扩展）+ Xaeros playerposition 1.3.0（地图显示玩家精确坐标）
  * 路径点按存档独立保存，不随整合包分发

二、与原 1.21.1 包的差异
- 新增：Jade（替代 VisibleTraders）、GCA 2.12.11（Carpet TIS Addition 继任版，已含其功能）、Sodium Extra 0.9.6（需要 Loader ≥ 0.20.1，已恢复启用）等
- Satin 不再兼容 1.21.11，已移除
- ViaFabricPlus 4.4.15 移至 optional-mods/（默认不加载；需要连接老版本服务器时再移入 mods/，详见 optional-mods/README.txt）
- QuickBackupMulti 已移除（1.21.11 停机时会空指针），改用游戏外备份脚本 backup.py
- 原包里的「Shooting Star Demo」未移植

三、联机 / 自建服务器
- 服务端为独立压缩包 CozyTech-1.21.11-1.0.4-server.zip（服务端模组 + 启动脚本 + authlib-injector）
- 服务器 online-mode=true，并通过 authlib-injector 指向 LittleSkin 外置验证：玩家在启动器用 LittleSkin 账号登录即可进服
- 默认端口 25599（可在 server.properties 修改）；首次启动前需把 eula.txt 改为 eula=true
- 客户端与服务端模组版本需一致（FTB Library / Ultimine 2111.1.1、Carpet 1.4.194、GCA 2.12.11 等）

四、游戏外备份（backup.py）
- macOS：双击 backup.command；其它系统：python3 backup.py --profile client
- 备份 saves / config / schematics / xaero / options.txt 到 backups/，自动跳过 session.lock 与日志，默认保留最近 10 份（--keep 可调）
- 检测到存档正被游戏占用时会拒绝备份（请先退出游戏；--force 可强制）
- 还原：关闭游戏后，把备份 zip 解压覆盖到游戏目录即可
- 建议配合系统计划任务（cron / launchd / 任务计划程序）定期自动执行

五、常见问题
- 首次启动稍慢属正常（Fabric 需要建立缓存；.fabric 缓存目录不要删）
- 光影卡顿：视频设置里换 MakeUp Ultra Fast，或按 O 键关闭光影
- 假人：/player <名字> spawn 生成，/player <名字> kill 移除；开启驻留后重启存档假人会自动回到游戏
- 铁砧太贵：MineConf 已把修理等级上限提到 39，且互斥附魔可共存，仍不满意可编辑 MineConf/NoExpensive.json
