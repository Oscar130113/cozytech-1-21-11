#!/usr/bin/env python3
"""向 CozyTech 1.21.11 追加「动作优化」与「小地图增强」模组（Modrinth 1.21.11 Fabric 正式版）。

全部为客户端模组，安装到实例 mods/、更新 staging/client_mods_installed.json，
并在安装前做 fabric.mod.json 依赖/冲突审计（含 META-INF/jars 嵌套 jar）。

用法: python3 tools/add_anim_map_mods.py
"""
import json
import os
import shutil
import sys
import urllib.parse

TOOLS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TOOLS)
import dl  # noqa: E402
import resolve  # noqa: E402
import add_perf_mods as apm  # noqa: E402

IDIR = apm.IDIR
ST = apm.ST
OUT = apm.OUT
MC_VERSION = apm.MC_VERSION
LOADER_VERSION = apm.LOADER_VERSION
JAVA_MAJOR = apm.JAVA_MAJOR

# (slug, 分类) —— 全部客户端侧，服务端模板不变
ANIM_MAP_MODS = [
    ("not-enough-animations", "动作优化"),
    ("emf-compat-core", "动作优化"),
    ("not-enough-animations-emf-compat", "动作优化"),
    ("wavey-capes", "动作优化"),
    ("3dskinlayers", "动作优化"),
    ("fwa", "动作优化"),
    ("countereds-smooth-steps", "动作优化"),
    ("xaeroplus", "小地图增强"),
    ("xaeros-playerposition", "小地图增强"),
]


def required_modrinth_deps(v):
    """Modrinth 版本元数据里声明的 required 依赖 project_id。"""
    return [d["project_id"] for d in (v.get("dependencies") or [])
            if d.get("dep_type") == "required"]


def main():
    manifest_path = os.path.join(ST, "client_mods_installed.json")
    with open(manifest_path, encoding="utf-8") as f:
        manifest = json.load(f)
    ids = apm.installed_mod_versions(os.path.join(IDIR, "mods"))
    installed_pids = {e.get("project_id") for e in manifest}
    versions = {slug: apm.pick_version(slug) for slug, _ in ANIM_MAP_MODS}
    batch_pids = {v["project_id"] for v in versions.values()}
    report = []
    staged = []
    ok = True

    for slug, category in ANIM_MAP_MODS:
        v = versions[slug]
        f = resolve.pick_jar_file(v)
        out = os.path.join(OUT, f["filename"])
        if not os.path.exists(out):
            dl.download_file(f["url"], out, f["hashes"], f.get("size"), workers=10)
        m, nested = apm.read_meta(out)
        issues = apm.audit(slug, m, ids, nested)
        # 检查 Modrinth 声明的 required 依赖是否已在实例或本批次内
        for pid in required_modrinth_deps(v):
            if pid not in installed_pids and pid not in batch_pids:
                issues.append("Modrinth required 依赖缺失: %s" % pid)
        print("%-34s %-14s %-56s id=%-22s env=%-6s %s" % (
            slug, v["version_number"], f["filename"], m.get("id"), m.get("environment"),
            "OK" if not issues else "ISSUES: " + "; ".join(issues)), flush=True)
        report.append({"slug": slug, "category": category, "version": v["version_number"],
                       "version_type": v.get("version_type"), "filename": f["filename"],
                       "fm_id": m.get("id"), "env": m.get("environment"),
                       "issues": issues, "depends": m.get("depends")})
        if issues:
            ok = False
            continue
        staged.append((slug, category, v, f, out, m))
        # 本批次已通过的模组同样算作后续模组的可用依赖
        ids[m.get("id")] = str(m.get("version"))
        for p in m.get("provides", []) if isinstance(m.get("provides"), list) else []:
            ids[p] = str(m.get("version"))
        installed_pids.add(v["project_id"])

    if not ok:
        print("存在审计问题，未写入清单！", file=sys.stderr)
        return 1

    for slug, category, v, f, out, m in staged:
        dst = os.path.join(IDIR, "mods", f["filename"])
        shutil.copy2(out, dst)
        manifest = [e for e in manifest if e.get("slug") != slug]
        manifest.append({
            "slug": slug, "filename": f["filename"], "path": dst,
            "fm_id": m.get("id"), "fm_version": m.get("version"), "env": m.get("environment"),
            "from_modrinth": True, "file_meta": f,
            "version_id": v["id"], "project_id": v["project_id"], "version_number": v["version_number"],
        })
        ids[m.get("id")] = str(m.get("version"))

    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    with open(os.path.join(ST, "anim_map_mods_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print("manifest entries:", len(manifest))
    return 0


if __name__ == "__main__":
    sys.exit(main())
