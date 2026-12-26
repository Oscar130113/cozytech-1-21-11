import io
import json
import os
import sys
import urllib.parse
import zipfile
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dl

ROOT = dl.ROOT
MOD_OUT = os.path.join(ROOT, "staging", "mods_downloaded")
os.makedirs(MOD_OUT, exist_ok=True)

MC_VERSION = "1.21.11"
LOADER_VERSION = "0.20.1"

# Verified Modrinth slugs for the client pack
CURATED = [
    "fabric-api", "fabric-language-kotlin", "cloth-config", "yacl", "architectury-api",
    "forge-config-api-port", "puzzles-lib", "modmenu", "placeholder-api",
    "carpet", "gca", "malilib", "litematica", "litematica-printer", "syncmatica",
    "tweakeroo", "minihud", "item-scroller",
    "carry-on", "trade-cycling", "grind-enchantments", "noexpensive", "tax-free-levels",
    "oneclickcrafting", "inventory-profiles-next", "libipn", "mouse-tweaks", "appleskin",
    "shulkerboxtooltip", "jade", "jei", "pro-placer", "next-fabric-bedrock-miner",
    "bridging-mod", "auto-attack", "x-plus-autofish", "advancement-plaques", "iceberg",
    "no-resource-pack-warnings",
    "sodium", "iris", "reeses-sodium-options", "entity-model-features", "entitytexturefeatures",
    "continuity", "lambdynamiclights",
    "customskinloader", "in-game-account-switcher", "xaeros-minimap", "xaeros-world-map", "replaymod",
    "viafabricplus", "quickbackupmulti",
    "lithium", "ferrite-core", "krypton", "immediatelyfast", "dynamic-fps", "spark",
    "euphoria-patches",
    # 1.21.11 可用的性能优化补充（tools/add_perf_mods.py）
    "c2me-fabric", "entityculling", "moreculling", "badoptimizations", "clumps", "threadtweak",
]

PINS = {
    "malilib": "0.27.21",
    "litematica": "0.26.17",
    "litematica-printer": "3.2.1B+1.21.11",
    "syncmatica": "0.3.20",
    "tweakeroo": "0.27.16",
    "minihud": "0.38.17",
    "item-scroller": "0.30.8",
}

# Slugs we do NOT want auto-added even if listed as required dep of some mod
BLOCKLIST_SLUGS = set()


def project_info(slug_or_id):
    return dl.api_get("project/" + slug_or_id)


def resolve_version_for_project(proj_id_or_slug, mc=MC_VERSION, loader="fabric", pin=None, exact_vid=None):
    if exact_vid:
        return dl.api_get("version/" + exact_vid)
    proj = project_info(proj_id_or_slug)
    if not proj or "_err" in proj:
        raise RuntimeError("Project not found: " + str(proj_id_or_slug))
    slug = proj["slug"]
    params = {"loaders": json.dumps([loader]), "game_versions": json.dumps([mc]), "per_page": 100}
    vs = dl.api_get("project/%s/version?%s" % (urllib.parse.quote(slug), urllib.parse.urlencode(params))) or []
    if pin:
        for v in vs:
            if v["version_number"] == pin:
                return v
        raise RuntimeError("Pinned version %s not found for %s (mc %s)" % (pin, slug, mc))
    if not vs:
        return None
    return vs[0]


def pick_jar_file(v):
    jars = [f for f in v["files"] if f["filename"].endswith(".jar") and not any(x in f["filename"] for x in ["sources", "javadoc", "-dev"])]
    if not jars:
        raise RuntimeError("No jar in version " + v["version_number"])
    prim = [f for f in jars if f.get("primary")]
    return prim[0] if prim else jars[0]


def read_fabric_meta(jar_path):
    try:
        with zipfile.ZipFile(jar_path) as z:
            if "fabric.mod.json" not in z.namelist():
                return None, []
            m = json.loads(z.read("fabric.mod.json").decode("utf-8-sig"), strict=False)
            nested = []
            for n in z.namelist():
                if n.startswith("META-INF/jars/") and n.endswith(".jar"):
                    try:
                        with z.open(n) as nf:
                            data = nf.read()
                        with zipfile.ZipFile(io.BytesIO(data)) as nz:
                            if "fabric.mod.json" in nz.namelist():
                                nm = json.loads(nz.read("fabric.mod.json").decode("utf-8-sig"), strict=False)
                                nested.append({"file": n, "id": nm.get("id"), "version": nm.get("version"), "environment": nm.get("environment")})
                    except Exception as e:
                        nested.append({"file": n, "error": str(e)})
            return m, nested
    except Exception as e:
        return {"_read_error": str(e)}, []


def norm_ver(v):
    # Strip sakura trailing '-' and common suffixes for numeric tuple comparison
    v = str(v).strip().lstrip("vV").rstrip("-")
    parts = []
    for tok in v.replace("-", ".").replace("+", ".").split("."):
        num = ""
        for ch in tok:
            if ch.isdigit():
                num += ch
            else:
                break
        parts.append(int(num) if num else 0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def cmp_ver(a, b):
    ta, tb = norm_ver(a), norm_ver(b)
    n = max(len(ta), len(tb))
    ta = ta + (0,) * (n - len(ta))
    tb = tb + (0,) * (n - len(tb))
    return (ta > tb) - (ta < tb)


def sat_single(v, expr):
    expr = expr.strip()
    if expr in ("*", ""):
        return True
    if expr.startswith("="):
        return cmp_ver(v, expr[1:]) == 0
    if expr.startswith("~"):
        base = expr[1:]
        n = len(base.split("."))
        if cmp_ver(v, base) < 0:
            return False
        # ~1.21.11 -> <1.22.0 ; ~1.21 -> <2? keep simple: increment penultimate component
        parts = [int(x) for x in base.split(".")[:3] if x.isdigit()]
        while len(parts) < 3:
            parts.append(0)
        if len(base.split(".")) >= 2:
            parts[1] += 1
            parts[2] = 0
        return cmp_ver(v, ".".join(map(str, parts))) < 0
    if expr.startswith(">="):
        return cmp_ver(v, expr[2:]) >= 0
    if expr.startswith("<="):
        return cmp_ver(v, expr[2:]) <= 0
    if expr.startswith(">"):
        return cmp_ver(v, expr[1:]) > 0
    if expr.startswith("<"):
        return cmp_ver(v, expr[1:]) < 0
    if expr.endswith(".x") or expr.endswith(".*"):
        prefix = expr[:-2]
        return str(v).startswith(prefix + ".") or str(v) == prefix
    return cmp_ver(v, expr) == 0


def sat_range(v, expr):
    if not isinstance(expr, str):
        return True
    if not expr.strip():
        return True
    for or_part in expr.split("||"):
        and_parts = [p for p in or_part.replace(",", " ").split() if p]
        if and_parts and all(sat_single(v, p) for p in and_parts):
            return True
    return False


def main():
    selected = {}  # slug -> {version, project_id, mod_file_info, fm, path, kind}
    for slug in CURATED:
        v = resolve_version_for_project(slug, pin=PINS.get(slug))
        if not v:
            print("WARN no version on 1.21.11 for", slug, flush=True)
            continue
        selected[slug] = {"version": v, "slug": slug, "source": "modrinth"}

    # Resolve conditional candidates separately so we can audit them
    conditionals = {}
    for slug in ["sodium-extra", "servux", "modern-ui"]:
        try:
            v = resolve_version_for_project(slug)
            if v:
                conditionals[slug] = {"version": v, "slug": slug, "source": "conditional"}
            else:
                print("COND none for", slug, flush=True)
        except Exception as e:
            print("COND err", slug, e, flush=True)

    # Download selected + conditionals + transitive required Modrinth deps
    queue = list(selected.values()) + list(conditionals.values())
    known_proj_ids = set()
    all_items = {}
    idx = 0
    while idx < len(queue):
        batch = queue[idx:idx + 4]
        idx += len(batch)

        def dl_one(item):
            v = item["version"]
            f = pick_jar_file(v)
            out = os.path.join(MOD_OUT, f["filename"])
            dl.download_file(f["url"], out, f["hashes"], f.get("size"), workers=14)
            m, nested = read_fabric_meta(out)
            item["file"] = f
            item["path"] = out
            item["fm"] = m
            item["nested"] = nested
            return item

        with ThreadPoolExecutor(max_workers=4) as ex:
            done = list(ex.map(dl_one, batch))
        for it in done:
            key = it["slug"]
            all_items[key] = it
            v = it["version"]
            pid = v["project_id"]
            if pid not in known_proj_ids:
                known_proj_ids.add(pid)
            mid = (it["fm"] or {}).get("id") if isinstance(it["fm"], dict) else None
            print("DL %-28s %-28s file=%s env=%s mid=%s" % (key, v["version_number"], it["file"]["filename"], (it["fm"] or {}).get("environment") if isinstance(it["fm"], dict) else "?", mid), flush=True)
            # Required Modrinth project deps
            for dep in v.get("dependencies", []):
                if dep.get("dependency_type") != "required":
                    continue
                dpid = dep.get("project_id")
                if not dpid or dpid in known_proj_ids:
                    continue
                dproj = project_info(dpid)
                if not dproj or not isinstance(dproj, dict):
                    continue
                dsl = dproj.get("slug")
                if dsl in BLOCKLIST_SLUGS or dsl in selected:
                    if dsl in selected:
                        known_proj_ids.add(selected[dsl]["version"]["project_id"])
                    continue
                dv = resolve_version_for_project(dpid, pin=None, exact_vid=dep.get("version_id")) if dep.get("version_id") else resolve_version_for_project(dpid)
                if not dv:
                    print("  UNRESOLVED required dep %s for %s" % (dsl, key), flush=True)
                    continue
                queue.append({"version": dv, "slug": dsl, "source": "transitive_dep"})
                selected[dsl] = {"version": dv, "slug": dsl, "source": "transitive_dep"}

    # Build mod id map across all downloaded items (top-level + nested)
    id_to_items = {}
    for it in all_items.values():
        m = it.get("fm") or {}
        if isinstance(m, dict) and m.get("id"):
            id_to_items.setdefault(m["id"], []).append((it, m.get("version")))
        for nm in it.get("nested", []):
            if nm.get("id"):
                id_to_items.setdefault(nm["id"], []).append((it, nm.get("version"), "nested"))

    # Audit minecraft & loader & inter-mod depends/breaks/conflicts on client environment
    issues = []
    for it in all_items.values():
        m = it.get("fm") or {}
        if not isinstance(m, dict) or "_read_error" in m or "id" not in m:
            issues.append("Bad fabric.mod.json in " + it["path"])
            continue
        deps = m.get("depends", {}) or {}
        brks = m.get("breaks", {}) or {}
        cnfl = m.get("conflicts", {}) or {}
        env = m.get("environment", "*")
        for pkg, rng in list(deps.items()):
            if pkg == "minecraft" and not sat_range(MC_VERSION, rng):
                issues.append("MC VERSION MISMATCH: %s %s requires minecraft %s" % (m["id"], m.get("version"), rng))
            if pkg == "fabricloader" and not sat_range(LOADER_VERSION, rng):
                issues.append("LOADER MISMATCH: %s requires fabricloader %s" % (m["id"], rng))
            if pkg in ("java", "fabric") or pkg.startswith("fabric-"):
                continue
            # check mod dep against any loaded mod id
            if pkg in id_to_items and pkg != m["id"]:
                vs = [str(x[1]) for x in id_to_items[pkg] if str(x[1])]
                if vs and not any(sat_range(ver, rng) for ver in vs):
                    # ignore if self nested jar satisfies? id_to_items included nested so fine
                    issues.append("DEP RANGE UNMET: %s wants %s %s, found %s" % (m["id"], pkg, rng, sorted(set(vs))))
        for target, rng in brks.items():
            if target in id_to_items and not (target == "minecraft"):
                vs = [str(x[1]) for x in id_to_items[target] if str(x[1])]
                if any(sat_range(ver, rng) for ver in vs):
                    issues.append("BREAKS triggered: %s (%s) breaks %s %s (found %s)" % (m["id"], m.get("version"), target, rng, sorted(set(vs))))

    out_json = {
        "selected": {k: {"slug": v["slug"], "source": v["source"], "version": v["version"], "file": v["file"], "path": v["path"], "fm_id": (v["fm"] or {}).get("id"), "fm_version": (v["fm"] or {}).get("version"), "fm_env": (v["fm"] or {}).get("environment"), "depends": (v["fm"] or {}).get("depends"), "nested": v["nested"]} for k, v in all_items.items()},
        "issues": issues,
    }
    with open(os.path.join(ROOT, "staging", "resolved_modrinth.json"), "w", encoding="utf-8") as f:
        json.dump(out_json, f, ensure_ascii=False, indent=2)
    print("\n=== AUDIT ISSUES (%d) ===" % len(issues), flush=True)
    for s in sorted(set(issues)):
        print(" ", s, flush=True)
    # Also print conditionals info
    for ck in ["sodium-extra", "servux", "modern-ui"]:
        if ck in all_items:
            it = all_items[ck]
            print("COND DETAIL", ck, it["version"]["version_number"], "fm:", it["fm"]["id"], it["fm"].get("version"), "env:", it["fm"].get("environment"), "deps:", it["fm"].get("depends"), flush=True)


if __name__ == "__main__":
    main()
