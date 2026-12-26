#!/usr/bin/env python3
"""隔离实机测试动作优化/小地图增强模组：从 overrides + 实例模组构建干净游戏目录，
用 TestAgent 进入新世界并优雅退出，检查加载、崩溃与纹理警告。"""
import os
import shutil
import signal
import subprocess
import sys
import time

TOOLS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TOOLS)
import launch_helper as lh  # noqa: E402

WORK = os.path.dirname(TOOLS)
GD = os.path.join(WORK, "staging", "anim_map_gamedir")
OV = os.path.join(WORK, "staging", "pack_overrides")
INST = lh.IDIR
AGENT = os.path.join(TOOLS, "testdriver", "test-agent.jar")
WORLD = "PackCheckWorld"
SEED_WORLD = os.path.join(WORK, "staging", "seed_world", "PackCheckWorld")

NEW_MODS = [
    "notenoughanimations-fabric-1.12.8-mc1.21.11.jar",
    "emf_compat_core_fabric_1.21.11_2.4.0.jar",
    "emf_compat_not_enough_animations_fabric_1.21.11_1.2.1.jar",
    "waveycapes-fabric-1.11.4-mc1.21.11.jar",
    "skinlayers3d-fabric-1.12.0-mc1.21.11.jar",
    "fwa+1.21.11-1.3.15.jar",
    "smooth_steps-fabric-1.1.0.jar",
    "XaeroPlus-2.37.4+fabric-1.21.11-WM1.47.2-MM26.6.2.jar",
    "xaeros-playerposition-fabric-1.3.0-1.21.11.jar",
]
EXCLUDE_NEW = "--exclude-new" in sys.argv


def build_gamedir():
    if os.path.isdir(GD):
        shutil.rmtree(GD)
    os.makedirs(GD)
    for top in ("config", "options.txt", "schematics", "backup.py", "README-CozyTech.txt"):
        src = os.path.join(OV, top)
        dst = os.path.join(GD, top)
        if os.path.isdir(src):
            shutil.copytree(src, dst)
        else:
            shutil.copy2(src, dst)
    shutil.copytree(os.path.join(INST, "mods"), os.path.join(GD, "mods"))
    if EXCLUDE_NEW:
        for m in NEW_MODS:
            os.remove(os.path.join(GD, "mods", m))
    for folder in ("resourcepacks", "shaderpacks"):
        src = os.path.join(INST, folder)
        dst = os.path.join(GD, folder)
        os.makedirs(dst, exist_ok=True)
        for fn in sorted(os.listdir(src)):
            sp = os.path.join(src, fn)
            if os.path.isfile(sp):
                shutil.copy2(sp, os.path.join(dst, fn))
    # 用现成的测试存档（TestAgent 新建存档在无头环境下可能不进入世界）
    if os.path.isdir(SEED_WORLD):
        os.makedirs(os.path.join(GD, "saves"), exist_ok=True)
        shutil.copytree(SEED_WORLD, os.path.join(GD, "saves", WORLD))
    # 使用轻量光影 MakeUp 加速软件渲染下的着色器编译
    iris = os.path.join(GD, "config", "iris.properties")
    txt = open(iris, encoding="utf-8").read().replace(
        "shaderPack=ComplementaryReimagined_r5.10.1 + EuphoriaPatches_1.11.8",
        "shaderPack=MakeUp-UltraFast-9.6b.zip")
    open(iris, "w", encoding="utf-8").write(txt)


def main():
    build_gamedir()
    log = os.path.join(GD, "logs", "latest.log")
    out = os.path.join(GD, "test_stdout.log")
    cmd = lh.client_base_args(extra_jvm=[
        "-javaagent:" + AGENT,
        "-Dtest.world=" + WORLD, "-Dtest.hold=8", "-Dtest.menuWait=10",
    ])
    idx = cmd.index("--gameDir")
    cmd[idx + 1] = GD
    t0 = time.time()
    with open(out, "w") as f:
        p = subprocess.Popen(cmd, cwd=GD, stdout=f, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            rc = p.wait(timeout=240)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            p.wait(timeout=10)
            rc = -9
    elapsed = round(time.time() - t0, 1)
    txt = ""
    for fp in (out, log):
        if os.path.exists(fp):
            txt += open(fp, encoding="utf-8", errors="replace").read() + "\n"
    print("elapsed", elapsed, "rc", rc, "exclude_new", EXCLUDE_NEW)
    for key in ("TEST_DRIVER_IN_WORLD", "TEST_DRIVER_HOLD_DONE", "Minecraft has crashed",
                "Incompatible mods found", "Missing textures in model", "Using shaderpack"):
        print(key, txt.count(key))
    for m in NEW_MODS:
        print("  loaded", m, txt.count(m))
    bed = txt.count("bed_head-ctm") + txt.count("bed_occupied") + txt.count("bed_foot-ctm")
    print("bed missing-texture warnings:", bed)
    ok = (rc == 0 and "TEST_DRIVER_IN_WORLD" in txt and "TEST_DRIVER_HOLD_DONE" in txt
          and "Minecraft has crashed" not in txt and "Incompatible mods found" not in txt and bed == 0)
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
