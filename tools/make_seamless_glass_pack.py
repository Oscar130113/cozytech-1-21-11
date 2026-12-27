#!/usr/bin/env python3
"""生成「Seamless Glass」覆盖材质包：恢复原版玻璃模型，让 Continuity 的无缝玻璃重新生效。

背景：3D Default 把 glass / *_stained_glass / tinted_glass 的方块模型换成了
「每个方块 6 片 0.1 厚薄板」的 3D 模型，每个方块边界都会露出厚度边，且不是
原版 cube_all 整面，Continuity 内置 default 包的连通纹理（method=ctm）无法
把它渲染成无缝玻璃。本脚本从原版 1.21.11.jar 原样提取玻璃方块与玻璃板模型，
打包成一个体积很小、优先级位于 3D Default 之上的覆盖材质包。

用法:
  python3 tools/make_seamless_glass_pack.py              # 生成到实例 resourcepacks/
  python3 tools/make_seamless_glass_pack.py --out DIR    # 另存一份到指定目录
"""
import argparse
import json
import os
import shutil
import zipfile

MC_DIR = os.environ.get("MC_DIR", os.environ.get("MC_DIR", os.path.join(os.path.expanduser("~"), ".minecraft")))
INSTANCE = os.environ.get(
    "COZYTECH_INSTANCE",
    os.path.join(MC_DIR, "versions", "1.21.11-Fabric-CozyTech"),
)
VANILLA_JAR = os.path.join(MC_DIR, "versions", "1.21.11", "1.21.11.jar")
PACK_NAME = "Seamless Glass.zip"
FIXED_DT = (2026, 12, 27, 0, 0, 0)

COLORS = [
    "white", "orange", "magenta", "light_blue", "yellow", "lime", "pink", "gray",
    "light_gray", "cyan", "purple", "blue", "brown", "green", "red", "black",
]

# 3D Default 覆盖了哪些玻璃模型，这里就原样还原哪些（其余模型保持 3D Default 的 3D 效果）
BLOCK_MODELS = ["glass.json", "tinted_glass.json"] + ["%s_stained_glass.json" % c for c in COLORS]
PANE_TEMPLATES = [
    "template_glass_pane_post.json",
    "template_glass_pane_side.json",
    "template_glass_pane_side_alt.json",
    "template_glass_pane_noside.json",
    "template_glass_pane_noside_alt.json",
]

PACK_META = {
    "pack": {
        "pack_format": 75,
        "supported_formats": [69, 104],
        "min_format": [69, 0],
        "max_format": [104, 114514],
        "description": "CozyTech 无缝玻璃：恢复原版玻璃模型，让 Continuity 连通纹理生效（覆盖 3D Default 的 3D 玻璃）",
    }
}


def build_pack(dst_zip, vanilla_jar=VANILLA_JAR):
    entries = []  # (arcname, bytes)
    entries.append(("pack.mcmeta", (json.dumps(PACK_META, ensure_ascii=False, indent=2) + "\n").encode("utf-8")))
    with zipfile.ZipFile(vanilla_jar) as src:
        for name in BLOCK_MODELS + PANE_TEMPLATES:
            arc = "assets/minecraft/models/block/" + name
            if arc not in src.namelist():
                raise SystemExit("原版 jar 缺少模型: " + arc)
            entries.append((arc, src.read(arc)))

    os.makedirs(os.path.dirname(dst_zip), exist_ok=True)
    tmp = dst_zip + ".tmp"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
        for arc, data in entries:
            zi = zipfile.ZipInfo(arc, date_time=FIXED_DT)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            zf.writestr(zi, data)
    os.replace(tmp, dst_zip)
    return entries


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None, help="额外另存到的目录")
    ap.add_argument("--instance", default=INSTANCE)
    args = ap.parse_args()

    dst = os.path.join(args.instance, "resourcepacks", PACK_NAME)
    entries = build_pack(dst)
    print("written %s (%d bytes, %d entries)" % (dst, os.path.getsize(dst), len(entries)))
    if args.out:
        alt = os.path.join(args.out, PACK_NAME)
        shutil.copyfile(dst, alt)
        print("copied to %s" % alt)


if __name__ == "__main__":
    main()
