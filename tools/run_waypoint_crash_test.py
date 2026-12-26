#!/usr/bin/env python3
"""验证 Xaero 路径点界面崩溃的修复：用测试驱动打开 GuiWaypoints，对照 repaired / original 汉化包。

用法:
  python3 tools/run_waypoint_crash_test.py --variant fixed
  python3 tools/run_waypoint_crash_test.py --variant broken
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
OV = os.path.join(WORK, "staging", "pack_overrides")
INST = lh.IDIR
AGENT = os.path.join(TOOLS, "testdriver", "test-agent.jar")
SEED_WORLD = os.path.join(WORK, "staging", "seed_world", "PackCheckWorld")
WORLD = "PackCheckWorld"
ZH = "Xaero-Maps-zh_CN-26.6.3+1.47.4.zip"
ORIG_ZH = os.path.join(WORK, "staging", "Xaero-Maps-zh_CN-original.zip")
WAYPOINTS = (
    "#\n"
    "#waypoint:name:initials:x:y:z:color:disabled:type:set:rotate_on_tp:tp_yaw:visibility_type:destination\n"
    "#\n"
    "waypoint:gui.xaero_deathpoint:D:205:87:-222:0:false:1:gui.xaero_default:false:0:1:true\n"
    "waypoint:村庄:村:276:88:-250:7:false:0:gui.xaero_default:false:0:0:false\n"
)


def build_gamedir(variant):
    gd = os.path.join(WORK, "staging", "wp_crash_" + variant)
    if os.path.isdir(gd):
        shutil.rmtree(gd)
    os.makedirs(gd)
    for top in ("config", "schematics"):
        shutil.copytree(os.path.join(OV, top), os.path.join(gd, top))
    shutil.copytree(os.path.join(INST, "mods"), os.path.join(gd, "mods"))
    for folder in ("resourcepacks", "shaderpacks"):
        src = os.path.join(INST, folder)
        dst = os.path.join(gd, folder)
        os.makedirs(dst, exist_ok=True)
        for fn in sorted(os.listdir(src)):
            sp = os.path.join(src, fn)
            if os.path.isfile(sp):
                if folder == "resourcepacks" and fn == ZH and variant == "broken":
                    shutil.copy2(ORIG_ZH, os.path.join(dst, fn))
                else:
                    shutil.copy2(sp, os.path.join(dst, fn))
    shutil.copy2(os.path.join(OV, "options.txt"), os.path.join(gd, "options.txt"))
    iris = os.path.join(gd, "config", "iris.properties")
    t = open(iris, encoding="utf-8").read().replace(
        "shaderPack=ComplementaryReimagined_r5.10.1 + EuphoriaPatches_1.11.8",
        "shaderPack=MakeUp-UltraFast-9.6b.zip")
    open(iris, "w", encoding="utf-8").write(t)
    shutil.copytree(SEED_WORLD, os.path.join(gd, "saves", WORLD))
    # 复现用户的路径点数据（2 个路径点，均为启用状态 -> allWaypointsAre 为 true -> 触发索引 1）
    wp_dir = os.path.join(gd, "xaero", "minimap", WORLD, "dim%0")
    os.makedirs(wp_dir, exist_ok=True)
    open(os.path.join(wp_dir, "waypoints.txt"), "w", encoding="utf-8").write(WAYPOINTS)
    return gd


def main():
    variant = "fixed"
    argv = sys.argv[1:]
    if "--variant" in argv:
        variant = argv[argv.index("--variant") + 1]
    assert variant in ("fixed", "broken")
    gd = build_gamedir(variant)
    out = os.path.join(gd, "test_stdout.log")
    cmd = lh.client_base_args(extra_jvm=[
        "-javaagent:" + AGENT,
        "-Dtest.world=" + WORLD, "-Dtest.hold=10", "-Dtest.menuWait=10",
        "-Dtest.openWaypoints=true",
    ])
    idx = cmd.index("--gameDir")
    cmd[idx + 1] = gd
    t0 = time.time()
    with open(out, "w") as f:
        p = subprocess.Popen(cmd, cwd=gd, stdout=f, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            rc = p.wait(timeout=240)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            p.wait(timeout=10)
            rc = -9
    elapsed = round(time.time() - t0, 1)
    txt = ""
    for fp in (out, os.path.join(gd, "logs", "latest.log")):
        if os.path.exists(fp):
            txt += open(fp, encoding="utf-8", errors="replace").read() + "\n"
    crash_reports = [n for n in os.listdir(os.path.join(gd, "crash-reports"))] if os.path.isdir(os.path.join(gd, "crash-reports")) else []
    aioobe = ("ArrayIndexOutOfBoundsException" in txt and "GuiWaypoints.updateButtons" in txt)
    crashed = ("Minecraft has crashed!" in txt) or bool(crash_reports) or aioobe
    print("variant=%s elapsed=%s rc=%s" % (variant, elapsed, rc))
    for key in ("TEST_DRIVER_IN_WORLD", "TEST_DRIVER_OPENED_WAYPOINTS_GUI",
                "ArrayIndexOutOfBoundsException", "GuiWaypoints.updateButtons", "Minecraft has crashed!"):
        print("  %-40s %d" % (key, txt.count(key)))
    print("  crash_reports:", crash_reports)
    # 期望：fixed 不崩溃；broken 复现崩溃
    ok = (("TEST_DRIVER_IN_WORLD" in txt and "TEST_DRIVER_OPENED_WAYPOINTS_GUI" in txt and not crashed)
          if variant == "fixed" else aioobe)
    print("EXPECTED:", "no crash (fixed)" if variant == "fixed" else "crash reproduced (broken)")
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
