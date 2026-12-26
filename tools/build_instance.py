import copy
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dl

ROOT = dl.ROOT
ST = os.path.join(ROOT, "staging")
MC_DIR = os.environ.get("MC_DIR", os.path.join(os.path.expanduser("~"), ".minecraft"))
NAME = "1.21.11-Fabric-CozyTech"
IDIR = os.path.join(MC_DIR, "versions", NAME)
LIB_DIR = os.path.join(MC_DIR, "libraries")
ASSETS_DIR = os.path.join(MC_DIR, "assets")
ORIG_DIR = os.path.join(MC_DIR, "versions", "1.21.1-Fabric 0.16.14")


def rule_allows(rules, os_name="osx", arch="arm64"):
    if not rules:
        return True
    allowed = False
    for r in rules:
        match = True
        osr = r.get("os")
        if osr:
            if osr.get("name") and osr["name"] != os_name:
                match = False
            if osr.get("arch") and osr["arch"] != arch:
                match = False
        if "features" in r:
            # Feature-gated libraries are not core runtime libraries
            match = False
        if match:
            allowed = (r.get("action") == "allow")
    return allowed


def maven_path_from_name(name):
    # group:artifact:version[:classifier]
    parts = name.split(":")
    group, artifact, version = parts[0], parts[1], parts[2]
    gpath = group.replace(".", "/")
    if len(parts) == 4:
        return "%s/%s/%s/%s-%s-%s.jar" % (gpath, artifact, version, artifact, version, parts[3])
    return "%s/%s/%s/%s-%s.jar" % (gpath, artifact, version, artifact, version)


def merge_version_json(vanilla, fabric, name):
    out = copy.deepcopy(vanilla)
    out["id"] = name
    out["jar"] = name
    out["mainClass"] = fabric.get("mainClass", out.get("mainClass"))
    out.pop("inheritsFrom", None)
    out["type"] = "release"

    # Merge libraries: native classifier entries keyed by full name; normal jars by group:artifact so Fabric's ASM overrides vanilla's
    def lib_key(lib):
        parts = lib["name"].split(":")
        if len(parts) >= 4 or "natives" in lib:
            return lib["name"]
        return parts[0] + ":" + parts[1]

    lib_map = {}
    order = []
    for lib in vanilla.get("libraries", []) + fabric.get("libraries", []):
        k = lib_key(lib)
        if k not in lib_map:
            order.append(k)
        lib_map[k] = copy.deepcopy(lib)
    out["libraries"] = [lib_map[k] for k in order]

    # Merge arguments.jvm and arguments.game
    vargs = vanilla.get("arguments", {})
    fargs = fabric.get("arguments", {})
    jvm_args = list(vargs.get("jvm", []))
    for a in fargs.get("jvm", []):
        if a not in jvm_args:
            jvm_args.append(a)
    game_args = list(vargs.get("game", []))
    for a in fargs.get("game", []):
        if a not in game_args:
            game_args.append(a)
    out["arguments"] = {"jvm": jvm_args, "game": game_args}
    return out


def artifact_info(lib):
    """Return (classpath_jar_info, native_jar_info) for macOS arm64."""
    cp_info = None
    nat_info = None
    dl_info = lib.get("downloads", {}) or {}
    parts = lib["name"].split(":")

    # Style A (modern vanilla): separate library entries whose 4th part is natives-macos-arm64
    if len(parts) >= 4 and parts[3].startswith("natives"):
        if rule_allows(lib.get("rules")) and "arm64" in parts[3] and "artifact" in dl_info:
            a = dl_info["artifact"]
            nat_info = {"path": a["path"], "url": a["url"], "sha1": a.get("sha1"), "size": a.get("size")}
        return None, nat_info

    # Style B (older format): "natives" dict + downloads.classifiers
    if lib.get("natives"):
        nat_key = "natives-macos-arm64"
        if nat_key not in lib["natives"]:
            for k in lib["natives"]:
                if k.startswith("natives-macos"):
                    nat_key = k
                    break
        nat_key = lib["natives"][nat_key] if lib["natives"].get(nat_key) else nat_key
        nat_key = nat_key.replace("${arch}", "arm64")
        if rule_allows(lib.get("rules")) and "arm64" in nat_key and nat_key in (dl_info.get("classifiers") or {}):
            c = dl_info["classifiers"][nat_key]
            nat_info = {"path": c["path"], "url": c["url"], "sha1": c.get("sha1"), "size": c.get("size")}

    if "artifact" in dl_info:
        a = dl_info["artifact"]
        cp_info = {"path": a["path"], "url": a["url"], "sha1": a.get("sha1"), "size": a.get("size")}
    else:
        mp = maven_path_from_name(lib["name"])
        base = lib.get("url") or "https://maven.fabricmc.net/"
        if not base.endswith("/"):
            base += "/"
        cp_info = {"path": mp, "url": base + mp, "sha1": None, "size": None, "fallback_base": "https://maven.fabricmc.net/" + mp}

    return cp_info, nat_info


def download_library_job(item):
    dest, info = item
    if os.path.isfile(dest) and info.get("sha1"):
        if dl.hash_file(dest, "sha1") == info["sha1"]:
            return dest, True
    try:
        hashes = {"sha1": info["sha1"]} if info.get("sha1") else None
        dl.download_file(info["url"], dest, hashes, info.get("size"), workers=4)
        return dest, True
    except Exception as e1:
        fb = info.get("fallback_base")
        if fb and fb != info["url"]:
            try:
                hashes = {"sha1": info["sha1"]} if info.get("sha1") else None
                dl.download_file(fb, dest, hashes, None, workers=4)
                return dest, True
            except Exception as e2:
                return dest, "ERR: " + str(e1) + " / " + str(e2)
        return dest, "ERR: " + str(e1)


def extract_natives(nat_files, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    for nf in nat_files:
        with zipfile.ZipFile(nf) as z:
            for zi in z.infolist():
                if zi.is_dir() or zi.filename.startswith("META-INF/") or zi.filename.startswith("/"):
                    continue
                base = os.path.basename(zi.filename)
                if not base:
                    continue
                # Keep native filename flat like official launcher
                target = os.path.join(out_dir, base)
                with z.open(zi) as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst)


def download_assets(asset_index_id):
    idx_path = os.path.join(ASSETS_DIR, "indexes", asset_index_id + ".json")
    idx = json.load(open(idx_path, encoding="utf-8"))
    objs = idx["objects"]
    todo = []
    for name, o in objs.items():
        h = o["hash"]
        sub = os.path.join(ASSETS_DIR, "objects", h[:2])
        fp = os.path.join(sub, h)
        if os.path.isfile(fp) and os.path.getsize(fp) == o["size"]:
            continue
        todo.append((h, o["size"], fp))

    def fetch_one(t):
        h, sz, fp = t
        os.makedirs(os.path.dirname(fp), exist_ok=True)
        if os.path.isfile(fp) and os.path.getsize(fp) == sz:
            return True
        url = "https://resources.download.minecraft.net/%s/%s" % (h[:2], h)
        tmp = fp + ".dl"
        for _ in range(3):
            r = subprocess.run(["curl", "-4", "-fSL", "--connect-timeout", "10", "--max-time", "60", "-o", tmp, url], capture_output=True, timeout=70)
            if r.returncode == 0 and os.path.isfile(tmp) and os.path.getsize(tmp) == sz:
                if dl.hash_file(tmp, "sha1") == h:
                    os.replace(tmp, fp)
                    return True
        return False

    print("Assets to download: %d / %d" % (len(todo), len(objs)), flush=True)
    failed = 0
    with ThreadPoolExecutor(max_workers=32) as ex:
        for i, ok in enumerate(ex.map(fetch_one, todo)):
            if not ok:
                failed += 1
            if (i + 1) % 300 == 0:
                print("  assets progress %d/%d (failed %d)" % (i + 1, len(todo), failed), flush=True)
    if failed:
        raise RuntimeError("Failed to download %d asset objects" % failed)
    print("Assets ready.", flush=True)


def select_client_mods():
    data = json.load(open(os.path.join(ST, "resolved_modrinth.json"), encoding="utf-8"))
    sel = data["selected"]
    os.makedirs(os.path.join(IDIR, "mods"), exist_ok=True)
    # Clean our new mods dir (fresh instance) - only remove files inside new IDIR/mods
    for f in os.listdir(os.path.join(IDIR, "mods")):
        os.remove(os.path.join(IDIR, "mods", f))

    chosen = []
    exclude = {"servux"}  # server-only env=server mod -> belongs on server
    for slug, info in sel.items():
        if slug in exclude:
            continue
        # Guard against wrong slug if any
        fm_id = info.get("fm_id")
        if not fm_id:
            raise RuntimeError("Missing fabric.mod.json for " + slug)
        src = info["path"]
        dst = os.path.join(IDIR, "mods", info["file"]["filename"])
        shutil.copy2(src, dst)
        chosen.append({"slug": slug, "filename": info["file"]["filename"], "path": dst, "fm_id": fm_id, "fm_version": info["fm_version"], "env": info.get("fm_env"), "from_modrinth": True, "file_meta": info["file"], "version_id": info["version"]["id"], "project_id": info["version"]["project_id"], "version_number": info["version"]["version_number"]})

    # FTB official Maven jars
    for fn in ["ftb-library-fabric-2111.1.1.jar", "ftb-ultimine-fabric-2111.1.1.jar"]:
        src = os.path.join(ST, "ftb_maven", fn)
        dst = os.path.join(IDIR, "mods", fn)
        shutil.copy2(src, dst)
        chosen.append({"slug": fn, "filename": fn, "path": dst, "fm_id": "ftblibrary" if "library" in fn else "ftbultimine", "from_modrinth": False})

    # Save client manifest for pack assembly
    with open(os.path.join(ST, "client_mods_installed.json"), "w", encoding="utf-8") as f:
        json.dump(chosen, f, ensure_ascii=False, indent=2)
    print("Client mods installed:", len(chosen), flush=True)


def prepare_packs():
    rman = json.load(open(os.path.join(ST, "resources_manifest.json"), encoding="utf-8"))
    sp_dir = os.path.join(IDIR, "shaderpacks")
    rp_dir = os.path.join(IDIR, "resourcepacks")
    os.makedirs(sp_dir, exist_ok=True)
    os.makedirs(rp_dir, exist_ok=True)

    # Shaders: put all 4 candidates for verification; after shader tests keep only verified ones
    shader_files = [
        ("complementary-reimagined", None),
        ("makeup-ultra-fast-shaders", None),
        ("rethinking-voxels", None),
        ("nostalgia-ultra", None),
    ]
    active_shader_files = []
    for key, _ in shader_files:
        src = rman[key]["path"]
        dst = os.path.join(sp_dir, os.path.basename(src))
        shutil.copy2(src, dst)
        active_shader_files.append(dst)

    # Resource packs: 6 packs
    rp_order_keys = [
        "xearo-zh-cn",
        "sodium-chinese-localization-pack",
        "cozyui-plus",
        "better-leaves",
        "fresh-animations",
        "xk-redstone-display",
    ]
    rp_files_ordered = []
    for k in rp_order_keys:
        info = rman[k]
        src = info["path"]
        dst = os.path.join(rp_dir, os.path.basename(src))
        if k == "sodium-chinese-localization-pack":
            # Clean trailing // comment in pack.mcmeta and widen format range; preserve author credit
            with zipfile.ZipFile(src, "r") as zin, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zout:
                for zi in zin.infolist():
                    data = zin.read(zi.filename)
                    if zi.filename == "pack.mcmeta":
                        raw = data.decode("utf-8-sig")
                        # Strip trailing // comments after closing brace
                        clean = raw[:raw.rfind("}") + 1]
                        obj = json.loads(clean, strict=False)
                        obj["pack"]["min_format"] = [13]
                        obj["pack"]["max_format"] = 999
                        obj["pack"]["supported_formats"] = {"min_inclusive": 13, "max_inclusive": 999}
                        data = (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
                    zout.writestr(zi, data)
        else:
            shutil.copy2(src, dst)
        rp_files_ordered.append(dst)

    with open(os.path.join(ST, "active_packs_staging.json"), "w", encoding="utf-8") as f:
        json.dump({"shaders": [os.path.basename(p) for p in active_shader_files], "resourcepacks": [os.path.basename(p) for p in rp_files_ordered]}, f, ensure_ascii=False, indent=2)
    return [os.path.basename(p) for p in rp_files_ordered]


def write_initial_options(rp_filenames):
    orig_opt = {}
    op = os.path.join(ORIG_DIR, "options.txt")
    if os.path.exists(op):
        for line in open(op, encoding="utf-8"):
            if ":" in line:
                k, v = line.rstrip("\n").split(":", 1)
                orig_opt[k] = v
    defaults = {
        "version": "4887",  # MC will normalize on first launch
        "ao": "true",
        "biomeBlendRadius": "2",
        "enableVsync": "false",
        "entityDistanceScaling": "1.0",
        "entityShadows": "false",
        "fovEffectScale": "0.0",
        "graphicsMode": "1",
        "guiScale": "3",
        "maxFps": "120",
        "mipmapLevels": "4",
        "renderClouds": "true",
        "renderDistance": "16",
        "simulationDistance": "12",
        "particles": "0",
        "gamma": "0.5",
        "autoJump": "false",
        "bobView": "false",
        "fullscreen": "false",
        "pauseOnLostFocus": "false",
        "reducedDebugInfo": "false",
        "onlyShowSecureChat": "false",
        "skipMultiplayerWarning": "true",
        "syncChunkWrites": "true",
        "lang": "zh_cn",
        "advancedItemTooltips": "true",
        "allowServerListing": "true",
        "glintSpeed": "0.5",
        "prioritizeChunkUpdates": "1",
        "incompatibleResourcePacks": "[]",
    }
    # Preserve user keybinds, sound volumes, and helpful settings (excluding removed mod keybinds)
    for k, v in orig_opt.items():
        if k.startswith(("key_", "key_", "soundCategory_", "modelPart_")) and "shooting_star" not in k:
            defaults[k] = v
    # Keep hotbar etc clean; bridging toggle stays on key 1 matching user's mouse hotbar layout
    packs = ["vanilla", "fabric"] + ["file/" + fn for fn in rp_filenames]
    defaults["resourcePacks"] = json.dumps(packs, ensure_ascii=False)

    with open(os.path.join(IDIR, "options.txt"), "w", encoding="utf-8") as f:
        for k, v in defaults.items():
            f.write("%s:%s\n" % (k, v))
    # Backup to reference after MC normalizes
    shutil.copy2(os.path.join(IDIR, "options.txt"), os.path.join(ST, "options.initial.txt"))


def write_hmcl_cfg():
    cfg = {
        "usesGlobal": False,
        "javaArgs": "",
        "minecraftArgs": "",
        "environmentVariables": "",
        "maxMemory": 8192,
        "autoMemory": False,
        "permSize": "",
        "width": 1280,
        "height": 800,
        "javaDir": "",
        "precalledCommand": "",
        "postExitCommand": "",
        "serverIp": "",
        "wrapper": "",
        "fullscreen": False,
        "noJVMArgs": False,
        "noOptimizingJVMArgs": False,
        "notCheckGame": False,
        "notCheckJVM": False,
        "notPatchNatives": False,
        "showLogs": False,
        "enableDebugLogOutput": False,
        "gameDir": "",
        "launcherVisibility": 2,
        "processPriority": 3,
        "useNativeGLFW": False,
        "useNativeOpenAL": False,
        "gameDirType": 1,
        "defaultJavaPath": "",
        "nativesDir": "",
        "nativesDirType": 0,
        "versionIcon": 3,
        "javaVersionType": "AUTO",
        "java": "Auto",
        "graphicsBackend": "DEFAULT",
        "renderer": "DEFAULT",
    }
    with open(os.path.join(IDIR, "hmclversion.cfg"), "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def main():
    print("Building local instance at:", IDIR, flush=True)
    os.makedirs(IDIR, exist_ok=True)
    vanilla = json.load(open(os.path.join(MC_DIR, "versions", "1.21.11", "1.21.11.json")))
    fabric = json.load(open(os.path.join(ST, "fabric-profile.json")))
    merged = merge_version_json(vanilla, fabric, NAME)

    with open(os.path.join(IDIR, NAME + ".json"), "w", encoding="utf-8") as f:
        json.dump(merged, f, ensure_ascii=False, indent=2)
    shutil.copy2(os.path.join(MC_DIR, "versions", "1.21.11", "1.21.11.jar"), os.path.join(IDIR, NAME + ".jar"))

    cp_jobs, nat_jobs = {}, {}
    for lib in merged["libraries"]:
        if not rule_allows(lib.get("rules")):
            continue
        cp_i, nat_i = artifact_info(lib)
        if cp_i:
            cp_jobs[os.path.join(LIB_DIR, cp_i["path"])] = cp_i
        if nat_i:
            nat_jobs[os.path.join(LIB_DIR, nat_i["path"])] = nat_i

    print("Library jars to check/download: cp=%d natives=%d" % (len(cp_jobs), len(nat_jobs)), flush=True)
    all_jobs = [(d, i) for d, i in list(cp_jobs.items()) + list(nat_jobs.items())]
    errors = []
    done_n = 0
    with ThreadPoolExecutor(max_workers=12) as ex:
        for dest, st in ex.map(download_library_job, all_jobs):
            done_n += 1
            if st is not True:
                errors.append((dest, st))
            if done_n % 30 == 0:
                print("  libs progress %d/%d" % (done_n, len(all_jobs)), flush=True)
    if errors:
        for e in errors[:10]:
            print("LIB ERROR:", e, flush=True)
        raise RuntimeError("Library download errors: %d" % len(errors))

    nat_dir = os.path.join(IDIR, "natives")
    if os.path.exists(nat_dir):
        shutil.rmtree(nat_dir)
    extract_natives(list(nat_jobs.keys()), nat_dir)
    print("Natives extracted:", len(os.listdir(nat_dir)), flush=True)

    # Asset index id from vanilla json
    ai_id = merged.get("assetIndex", {}).get("id", "29")
    download_assets(ai_id)

    select_client_mods()
    rp_names = prepare_packs()
    write_initial_options(rp_names)
    write_hmcl_cfg()

    # Copy user's schematics (preserved blueprints) - read from original, write to new
    sc_src = os.path.join(ORIG_DIR, "schematics")
    sc_dst = os.path.join(IDIR, "schematics")
    if os.path.isdir(sc_src) and not os.path.exists(sc_dst):
        shutil.copytree(sc_src, sc_dst)
    print("Schematics copied:", len(os.listdir(sc_dst)) if os.path.exists(sc_dst) else 0, flush=True)
    print("BUILD INSTANCE FILES COMPLETE", flush=True)


if __name__ == "__main__":
    main()
