CozyTech 1.21.11 服务端说明 (v1.0.1)
=====================================
环境要求：Java 21（与客户端一致）。Linux / macOS 直接运行 start-server.sh；Windows 请使用 WSL，或参照 start-server.sh 里的启动参数自行编写脚本。

1. 首次启动
   - 阅读 https://aka.ms/MinecraftEULA 后，把 eula.txt 改成 eula=true
   - 运行 ./start-server.sh：缺少 server.jar 时会自动下载官方 1.21.11 服务端并校验 sha1；网络不便时可自行放置同版本 server.jar
   - 默认端口 25599，可在 server.properties 修改

2. 外置验证（LittleSkin）
   - start-server.sh 已带 -javaagent:authlib-injector.jar=https://littleskin.cn/api/yggdrasil/
   - server.properties 已设 online-mode=true、enforce-secure-profile=false
   - 玩家在 HMCL 等启动器用 LittleSkin 账号登录后即可进服

3. 服务端模组与配置
   - Carpet / GCA（假人、规则）、NoExpensive + MineConf（互斥附魔共存、修理等级 39）、TaxFreeLevels、Grind Enchantments、FTB Ultimine、Carry On、Trade Cycling
   - Lithium、FerriteCore、Krypton、spark（/spark profiler 性能分析）
   - 性能补充：C2ME 0.3.6（区块生成/IO 并发）、Clumps（经验球合并，利好刷怪塔）、ThreadTweak（服务端线程优先级）
   - 性能补充：C2ME 0.3.6（区块生成/IO 并发）、Clumps（经验球合并，利好刷怪塔）、ThreadTweak（服务端线程优先级）
   - Servux、Syncmatica（供 Litematica 投影同步 / 服务端数据同步）、Jade、AppleSkin
   - better-fabric-console、adventure-platform-fabric（控制台与文本组件支持）
   - 默认配置：config/ftbultimine-server.json5（64 格 / 20.0）、config/carpet/default_carpet.conf（fakePlayerResident=true 等）、config/grindenchantments/server.json、config/taxfreelevels.json、MineConf/NoExpensive.json
   - 客户端模组版本需与本服务端一致

4. 备份
   - 运行 ./backup.sh（或 python3 backup.py --profile server）：备份 world/ 与配置到 backups/，默认保留最近 10 份
   - 检测到服务端仍在运行（world/session.lock 被占用）时会拒绝备份，请先停服
   - 还原：停服后把备份 zip 解压覆盖到服务端目录即可

5. 管理提示
   - 白名单：server.properties 设 white-list=true 后，在控制台 /whitelist add <玩家名>
   - 假人：/player <名字> spawn、/player <名字> kill；fakePlayerResident=true 时重启服务器假人自动回归
   - 客户端 ReplayMod 默认不录服务器，需要时在客户端 ReplayMod 设置里自行开启
