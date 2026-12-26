#!/usr/bin/env python3
"""隔离实机测试 3D 材质 + 丝滑人物动作优化组合（可传 --packs 指定启用列表）。

用法:
  python3 tools/run_3d_anim_test.py --tag comboA --packs "3D Default 1.21.2+ v1.16.1.zip|Dimensionalized 3D Essentials.zip|FA+Player-v1.1.zip"
"""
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
GD = os.path.join(WORK, "staging", "test_3d_gamedir")
OV = os.path.join(WORK, "staging", "pack_overrides")
INST = lh.IDIR
AGENT = os.path.join(TOOLS, "testdriver", "test-agent.jar")
SEED_WORLD = os.path.join(WORK, "staging", "seed_world", "PackCheckWorld")
WORLD = "PackCheckWorld"

BASE_PACKS = [
    "file/Xaero-Maps-zh_CN-26.6.3+1.47.4.zip",
    "file/Sodium(钠)模组汉化包8.zip",
    "file/Better-Leaves-9.6.zip",
    "file/CozyUI+_v1.11_no-fonts.zip",
    "file/FreshAnimations_v1.11.3_1.20+.zip",
    "file/FA+All_Extensions-v1.10.3.zip",
    "file/Simple Grass Flowers v2.0.0.zip",
    "file/Fancy Crops v1.3.zip",
    "file/LowOnFire v26.2§8.zip",
    "file/Redstone Tweaks 2.5.3.zip",
    "file/XK redstone display 26.4.zip",
]


def parse_args():
    tag, packs = "combo", []
    argv = sys.argv[1:]
    for i, a in enumerate(argv):
        if a == "--tag" and i + 1 < len(argv):
            tag = argv[i + 1]
        elif a == "--packs" and i + 1 < len(argv):
            packs = [p for p in argv[i + 1].split("|") if p]
    return tag, packs


def build_gamedir(extra_packs, bottom_3d, top_3d):
    if os.path.isdir(GD):
        shutil.rmtree(GD)
    os.makedirs(GD)
    for top in ("config", "schematics"):
        shutil.copytree(os.path.join(OV, top), os.path.join(GD, top))
    shutil.copytree(os.path.join(INST, "mods"), os.path.join(GD, "mods"))
    for folder in ("resourcepacks", "shaderpacks"):
        src = os.path.join(INST, folder)
        dst = os.path.join(GD, folder)
        os.makedirs(dst, exist_ok=True)
        for fn in sorted(os.listdir(src)):
            sp = os.path.join(src, fn)
            if os.path.isfile(sp):
                shutil.copy2(sp, os.path.join(dst, fn))
    # 构造 options.txt 的 resourcePacks 顺序（底→顶覆盖）
    opt = open(os.path.join(OV, "options.txt"), encoding="utf-8").read()
    order = ["vanilla"] + ["file/" + p for p in bottom_3d] + list(BASE_PACKS) + ["file/" + p for p in top_3d]
    order += ["continuity:default", "continuity:glass_pane_culling_fix"]
    lines = opt.splitlines()
    for i, l in enumerate(lines):
        if l.startswith("resourcePacks:"):
            lines[i] = "resourcePacks:[" + ",".join('"%s"' % p for p in order) + "]"
    open(os.path.join(GD, "options.txt"), "w", encoding="utf-8").write("\n".join(lines) + "\n")
    iris = os.path.join(GD, "config", "iris.properties")
    t = open(iris, encoding="utf-8").read().replace(
        "shaderPack=ComplementaryReimagined_r5.10.1 + EuphoriaPatches_1.11.8",
        "shaderPack=MakeUp-UltraFast-9.6b.zip")
    open(iris, "w", encoding="utf-8").write(t)
    if os.path.isdir(SEED_WORLD):
        os.makedirs(os.path.join(GD, "saves"), exist_ok=True)
        shutil.copytree(SEED_WORLD, os.path.join(GD, "saves", WORLD))


def main():
    tag, packs = parse_args()
    bottom_3d = [p for p in packs if p.startswith("BOTTOM:")]
    bottom_3d = [p[len("BOTTOM:"):] for p in bottom_3d]
    top_3d = [p for p in packs if not p.startswith("BOTTOM:")]
    build_gamedir(packs, bottom_3d, top_3d)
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
    dst = os.path.join(WORK, "staging", "test_3d_" + tag + ".log")
    shutil.copy2(out, dst)
    print("tag", tag, "elapsed", elapsed, "rc", rc, "log", dst)
    for key in ("TEST_DRIVER_IN_WORLD", "TEST_DRIVER_HOLD_DONE", "Minecraft has crashed",
                "Incompatible mods found", "Missing textures in model", "spa_packs", "Using shaderpack"):
        print(" ", key, txt.count(key))
    bed = txt.count("bed_head-ctm") + txt.count("bed_occupied") + txt.count("bed_foot-ctm") + txt.count("bed.jem")
    print("  bed warnings:", bed)
    # 收集缺失纹理的模型名
    miss = sorted({l.split("Missing textures in model ")[1].strip().rstrip(":")
                   for l in txt.splitlines() if "Missing textures in model " in l})
    print("  missing models (%d):" % len(miss), miss[:20])
    ok = (rc == 0 and "TEST_DRIVER_IN_WORLD" in txt and "Minecraft has crashed" not in txt
          and "Incompatible mods found" not in txt and len(miss) <= 12)
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
