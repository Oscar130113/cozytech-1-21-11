#!/usr/bin/env python3
"""向 CozyTech 1.21.11 整合包追加 1.21.11 Fabric 可用的性能优化模组（Modrinth 正式版优先），
安装到实例 mods/、更新 staging/client_mods_installed.json，并把服务端相关的模组同步进服务端模板。

用法: python3 tools/add_perf_mods.py
"""
import io
import json
import os
import shutil
import sys
import urllib.parse
import zipfile

TOOLS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TOOLS)
import dl  # noqa: E402
import resolve  # noqa: E402

IDIR = os.environ.get("COZYTECH_INSTANCE", os.path.join(os.environ.get("MC_DIR", os.path.expanduser("~/.minecraft")), "versions", "1.21.11-Fabric-CozyTech"))
ST = os.path.join(dl.ROOT, "staging")
OUT = os.path.join(ST, "mods_downloaded")

MC_VERSION = "1.21.11"
LOADER_VERSION = "0.20.1"
JAVA_MAJOR = "21"

# slug -> 是否同时进服务端模板（按 fabric.mod.json 的 id 判定）
PERF_MODS = [
    ("c2me-fabric", "c2me"),
    ("entityculling", "entityculling"),
    ("moreculling", "moreculling"),
    ("badoptimizations", "badoptimizations"),
    ("clumps", "clumps"),
    ("threadtweak", "threadtweak"),
]
SERVER_MOD_IDS = {"c2me", "clumps", "threadtweak"}


def read_meta(path):
    with zipfile.ZipFile(path) as z:
        m = json.loads(z.read("fabric.mod.json").decode("utf-8-sig"), strict=False)
        nested = []
        for n in z.namelist():
            if n.startswith("META-INF/jars/") and n.endswith(".jar"):
                try:
                    with zipfile.ZipFile(io.BytesIO(z.read(n))) as nz:
                        if "fabric.mod.json" in nz.namelist():
                            nm = json.loads(nz.read("fabric.mod.json").decode("utf-8-sig"), strict=False)
                            nested.append((nm.get("id"), nm.get("version")))
                except Exception:
                    pass
    return m, nested


def installed_mod_versions(mods_dir):
    ids = {}
    for fn in os.listdir(mods_dir):
        if not fn.endswith(".jar"):
            continue
        try:
            m, nested = read_meta(os.path.join(mods_dir, fn))
        except Exception:
            continue
        ver = str(m.get("version"))
        ids[m.get("id")] = ver
        for p in m.get("provides", []) if isinstance(m.get("provides"), list) else []:
            ids[p] = ver
        for nid, nver in nested:
            if nid:
                ids.setdefault(nid, str(nver))
    return ids


def pick_version(slug):
    q = urllib.parse.urlencode({"loaders": json.dumps(["fabric"]), "game_versions": json.dumps([MC_VERSION]), "per_page": 10})
    vs = dl.api_get("project/%s/version?%s" % (slug, q)) or []
    if not vs:
        raise RuntimeError("no 1.21.11 fabric version for " + slug)
    for v in vs:
        if v.get("version_type") == "release":
            return v
    return vs[0]


def audit(slug, m, ids, nested=()):
    issues = []
    # 候选模组自带的嵌套 jar（META-INF/jars）同样算作可用依赖（Fabric Loader 会自动加载）
    avail = dict(ids)
    avail[m.get("id")] = str(m.get("version"))
    for nid, nver in nested:
        if nid:
            avail.setdefault(nid, str(nver))
    deps = m.get("depends", {}) or {}
    for pkg, rng in deps.items():
        if pkg == "minecraft":
            if not resolve.sat_range(MC_VERSION, rng):
                issues.append("minecraft 版本不满足: %s (需要 %s)" % (MC_VERSION, rng))
        elif pkg == "fabricloader":
            if not resolve.sat_range(LOADER_VERSION, rng):
                issues.append("fabricloader 版本不满足: %s (需要 %s)" % (LOADER_VERSION, rng))
        elif pkg == "java":
            if not resolve.sat_range(JAVA_MAJOR, rng):
                issues.append("java 版本不满足: %s (需要 %s)" % (JAVA_MAJOR, rng))
        elif pkg == "fabric":
            continue
        else:
            if pkg not in avail:
                issues.append("缺少依赖: %s %s" % (pkg, rng))
            elif not resolve.sat_range(avail[pkg], rng):
                issues.append("依赖版本不满足: %s 需要 %s，已装 %s" % (pkg, rng, avail[pkg]))
    for target, rng in (m.get("breaks") or {}).items():
        if target in avail and resolve.sat_range(avail[target], rng):
            issues.append("breaks 冲突: 已装 %s %s 命中 %s" % (target, avail[target], rng))
    for target, rng in (m.get("conflicts") or {}).items():
        if target in avail:
            issues.append("conflicts: 已装 %s %s" % (target, avail[target]))
    return issues


def main():
    manifest_path = os.path.join(ST, "client_mods_installed.json")
    with open(manifest_path, encoding="utf-8") as f:
        manifest = json.load(f)
    ids = installed_mod_versions(os.path.join(IDIR, "mods"))
    report = []
    ok = True
    for slug, _ in PERF_MODS:
        v = pick_version(slug)
        f = resolve.pick_jar_file(v)
        out = os.path.join(OUT, f["filename"])
        if not os.path.exists(out):
            dl.download_file(f["url"], out, f["hashes"], f.get("size"), workers=10)
        m, nested = read_meta(out)
        issues = audit(slug, m, ids, nested)
        print("%-16s %-12s %-46s id=%-18s env=%-6s %s" % (
            slug, v["version_number"], f["filename"], m.get("id"), m.get("environment"),
            "OK" if not issues else "ISSUES: " + "; ".join(issues)), flush=True)
        report.append({"slug": slug, "version": v["version_number"], "version_type": v.get("version_type"),
                       "filename": f["filename"], "fm_id": m.get("id"), "env": m.get("environment"),
                       "issues": issues, "depends": m.get("depends")})
        if issues:
            ok = False
            continue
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
        if m.get("id") in SERVER_MOD_IDS:
            sdir = os.path.join(ST, "server_pkg_clean", "mods")
            shutil.copy2(out, os.path.join(sdir, f["filename"]))
            print("    -> 同步到服务端模板 server_pkg_clean/mods/", flush=True)
    if not ok:
        print("存在审计问题，未写入清单！", file=sys.stderr)
        return 1
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    with open(os.path.join(ST, "perf_mods_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print("manifest entries:", len(manifest))
    return 0


if __name__ == "__main__":
    sys.exit(main())
