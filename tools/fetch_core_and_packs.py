import json
import os
import sys
import urllib.parse
import zipfile
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dl

ROOT = dl.ROOT
ST = os.path.join(ROOT, "staging")
MC_DIR = os.environ.get("MC_DIR", os.path.join(os.path.expanduser("~"), ".minecraft"))
os.makedirs(ST, exist_ok=True)


def fetch_vanilla_and_fabric():
    mcj = json.load(open(os.path.join(ROOT, "research", "mc-1.21.11.json")))
    vdir = os.path.join(MC_DIR, "versions", "1.21.11")
    os.makedirs(vdir, exist_ok=True)
    cinfo = mcj["downloads"]["client"]
    dl.download_file(cinfo["url"], os.path.join(vdir, "1.21.11.jar"), {"sha1": cinfo["sha1"]}, cinfo["size"], workers=1)
    with open(os.path.join(vdir, "1.21.11.json"), "w", encoding="utf-8") as f:
        json.dump(mcj, f, ensure_ascii=False, indent=2)
    print("Installed vanilla 1.21.11 jar & json (sha1 verified)", flush=True)

    with zipfile.ZipFile(os.path.join(vdir, "1.21.11.jar")) as z:
        names = z.namelist()
        mcmetas = [n for n in names if "pack.mcmeta" in n or n.endswith("version.json")]
        print("Client jar meta files:", mcmetas[:10], flush=True)
        for n in mcmetas[:3]:
            print(" ", n, "->", z.read(n).decode("utf-8", "replace")[:300], flush=True)

    fl_prof = dl.api_get("https://meta.fabricmc.net/v2/versions/loader/1.21.11/0.20.1/profile/json", cache=False)
    with open(os.path.join(ST, "fabric-profile.json"), "w", encoding="utf-8") as f:
        json.dump(fl_prof, f, ensure_ascii=False, indent=2)
    print("Fabric profile libraries:", len(fl_prof.get("libraries", [])), [l["name"] for l in fl_prof.get("libraries", [])], flush=True)

    ai = mcj["assetIndex"]
    aidir = os.path.join(MC_DIR, "assets", "indexes")
    os.makedirs(aidir, exist_ok=True)
    dl.download_file(ai["url"], os.path.join(aidir, ai["id"] + ".json"), {"sha1": ai["sha1"]}, ai.get("size"), workers=1)
    print("Asset index downloaded:", ai["id"], flush=True)

    ftb_specs = [("ftb-library-fabric", "2111.1.1"), ("ftb-ultimine-fabric", "2111.1.1")]
    ftb_out = os.path.join(ST, "ftb_maven")
    os.makedirs(ftb_out, exist_ok=True)
    for art, ver in ftb_specs:
        u = "https://maven.ftb.dev/releases/dev/ftb/mods/%s/%s/%s-%s.jar" % (art, ver, art, ver)
        p = os.path.join(ftb_out, "%s-%s.jar" % (art, ver))
        dl.download_file(u, p, None, None, workers=6)
        print("FTB jar downloaded:", os.path.basename(p), os.path.getsize(p), flush=True)


PACK_SPECS = [
    ("complementary-reimagined", "r5.10.1", "shaderpacks"),
    ("makeup-ultra-fast-shaders", None, "shaderpacks"),
    ("rethinking-voxels", "r0.1-beta9", "shaderpacks"),
    ("nostalgia-ultra", None, "shaderpacks"),
    ("xk-redstone-display", "v26.4", "resourcepacks"),
    ("fresh-animations", None, "resourcepacks"),
    ("better-leaves", None, "resourcepacks"),
    ("xearo-zh-cn", None, "resourcepacks"),
    ("sodium-chinese-localization-pack", None, "resourcepacks"),
    ("cozyui-plus", None, "resourcepacks"),
]


def dl_pack(spec):
    slug, pin, folder = spec
    params = {"game_versions": json.dumps(["1.21.11"])}
    vs = dl.api_get("project/%s/version?%s" % (slug, urllib.parse.urlencode(params))) or []
    v = None
    if pin:
        v = next((x for x in vs if x["version_number"] == pin), None)
    elif vs:
        rel = [x for x in vs if x.get("version_type") == "release"]
        v = rel[0] if rel else vs[0]
    if not v:
        vs2 = dl.api_get("project/%s/version?per_page=10" % slug) or []
        if pin:
            v = next((x for x in vs2 if x["version_number"] == pin), None)
        elif vs2:
            v = vs2[0]
    if not v:
        return slug, {"slug": slug, "error": "no version found"}
    f = next((x for x in v["files"] if x.get("primary")), v["files"][0])
    out = os.path.join(ST, folder, f["filename"])
    dl.download_file(f["url"], out, f["hashes"], f.get("size"), workers=12)
    pmc, touches_rs = None, []
    try:
        with zipfile.ZipFile(out) as z:
            if "pack.mcmeta" in z.namelist():
                pmc = json.loads(z.read("pack.mcmeta").decode("utf-8-sig"), strict=False)
            touches_rs = [n for n in z.namelist() if any(k in n.lower() for k in ["redstone_wire", "redstone_dust", "blockstates/scaffolding"])][:8]
    except Exception as e:
        pmc = {"_err": str(e)}
    return slug, {
        "slug": slug, "folder": folder, "version_id": v["id"], "version_number": v["version_number"],
        "project_id": v["project_id"], "file": f, "path": out, "pack_mcmeta": pmc,
        "touches_rs": touches_rs, "game_versions": v["game_versions"], "loaders": v.get("loaders"),
    }


def fetch_packs():
    results = {}
    existing_p = os.path.join(ST, "resources_manifest.json")
    if os.path.exists(existing_p):
        results = json.load(open(existing_p, encoding="utf-8"))
    todo = [s for s in PACK_SPECS if s[0] not in results or "file" not in results[s[0]]]
    with ThreadPoolExecutor(max_workers=4) as ex:
        for slug, info in ex.map(dl_pack, todo):
            results[slug] = info
            pmc = info.get("pack_mcmeta") or {}
            pack_fmt = pmc.get("pack", {}) if isinstance(pmc, dict) else {}
            print("PACK %-28s %-12s %s pmc_fmt=%s rs_touch=%d" % (
                slug, info.get("version_number"), os.path.basename(info.get("path", "")),
                pack_fmt.get("pack_format") or pack_fmt, len(info.get("touches_rs", []))), flush=True)
    with open(existing_p, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    return results


if __name__ == "__main__":
    fetch_vanilla_and_fabric()
    fetch_packs()
