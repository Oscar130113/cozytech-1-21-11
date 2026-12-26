import json
import os
import shutil
import stat
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dl
import launch_helper as lh

ROOT = dl.ROOT
ST = os.path.join(ROOT, "staging")
IDIR = lh.IDIR
ORIG_DIR = lh.ORIG_DIR
MC_DIR = lh.MC_DIR


def deep_merge_existing(default, override):
    """Merge override values only into keys already present in default (recursive)."""
    if isinstance(default, dict) and isinstance(override, dict):
        out = dict(default)
        for k, v in override.items():
            if k in out:
                out[k] = deep_merge_existing(out[k], v)
        return out
    # Scalar or list replacement only if types match (avoid corrupting maLiLib typed structs)
    if type(default) is type(override) or (isinstance(default, (int, float)) and isinstance(override, (int, float)) and not isinstance(default, bool) and not isinstance(override, bool)):
        return override
    return default


def apply_client_configs():
    cfg_dir = os.path.join(IDIR, "config")

    # 1. MASA configs: apply onto generated defaults if present, otherwise from original with safe pruning
    for fn in ["tweakeroo.json", "litematica.json", "minihud.json"]:
        orig_p = os.path.join(ORIG_DIR, "config", fn)
        new_p = os.path.join(cfg_dir, fn)
        orig = json.load(open(orig_p, encoding="utf-8"), strict=False)
        if os.path.exists(new_p):
            dflt = json.load(open(new_p, encoding="utf-8"), strict=False)
            merged = deep_merge_existing(dflt, orig)
        else:
            merged = orig
            # Sanitize Windows-only custom schematic dir leftover (keep disabled)
            if fn == "litematica.json" and isinstance(merged.get("Generic"), dict):
                merged["Generic"]["customSchematicBaseDirectoryEnabled"] = False
                merged["Generic"]["customSchematicBaseDirectory"] = ""
        with open(new_p, "w", encoding="utf-8") as f:
            json.dump(merged, f, ensure_ascii=False, indent=2)

    # Item Scroller minimal valid JSON so first-load error disappears
    isc = os.path.join(cfg_dir, "itemscroller.json")
    if not os.path.exists(isc):
        with open(isc, "w", encoding="utf-8") as f:
            json.dump({}, f)

    # 2. ReplayMod: preserve singleplayer auto-record, disable server recording (as in user's old pack)
    rp_p = os.path.join(cfg_dir, "replaymod.json")
    rp = json.load(open(rp_p, encoding="utf-8"), strict=False)
    rp["recording"]["recordSingleplayer"] = True
    rp["recording"]["recordServer"] = False
    rp["recording"]["autoStartRecording"] = True
    rp["recording"]["autoPostProcess"] = True
    with open(rp_p, "w", encoding="utf-8") as f:
        json.dump(rp, f, ensure_ascii=False, indent=2)

    # 3. QuickBackupMulti: restored manually, scheduled auto backups disabled
    qb_p = os.path.join(cfg_dir, "QuickBackupMulti.json")
    if os.path.exists(qb_p):
        qb = json.load(open(qb_p, encoding="utf-8"), strict=False)
        if isinstance(qb.get("scheduleBackup"), dict):
            qb["scheduleBackup"]["enabled"] = False
        if isinstance(qb.get("prune"), dict):
            qb["prune"]["enabled"] = False
        with open(qb_p, "w", encoding="utf-8") as f:
            json.dump(qb, f, ensure_ascii=False, indent=2)

    # 4. Carpet default config (applies to new worlds without carpet.conf)
    cc_dir = os.path.join(cfg_dir, "carpet")
    os.makedirs(cc_dir, exist_ok=True)
    with open(os.path.join(cc_dir, "default_carpet.conf"), "w", encoding="utf-8") as f:
        f.write("language zh_cn\n")

    # 5. Verify NoExpensive defaults equal user's original desired config
    orig_ne = json.load(open(os.path.join(ORIG_DIR, "NoExpensive.json"), encoding="utf-8"), strict=False)
    new_ne_p = os.path.join(IDIR, "MineConf", "NoExpensive.json")
    new_ne = json.load(open(new_ne_p, encoding="utf-8"), strict=False)
    # Keep user's max_leve/combine_higher explicitly and assert compatibility parity
    new_ne["max_leve"]["value"] = orig_ne.get("maxLevel", 39)
    new_ne["combine_higher"]["value"] = orig_ne.get("combineHigher", False)
    with open(new_ne_p, "w", encoding="utf-8") as f:
        json.dump(new_ne, f, ensure_ascii=False, indent=2)
    assert new_ne["compatibility"]["value"] == orig_ne["compatibility"], "NoExpensive compatibility mismatch!"
    print("Client configs applied; NoExpensive compatibility verified equal.", flush=True)


SERVER_INCLUDE_FM_IDS = {
    "fabric-api", "fabric-language-kotlin", "cloth-config", "architectury",
    "carpet", "gca_wrapper", "syncmatica", "lithium", "ferritecore", "krypton",
    "spark", "quickbackupmulti_reforged", "carryon", "ftblibrary", "ftbultimine",
    "trade_cycling", "grindenchantments", "noexpensive", "mineconf", "taxfreelevels",
    "placeholder-api", "appleskin", "jade",
    "c2me", "clumps", "threadtweak",
}


def build_server_clean():
    clean = os.path.join(ST, "server_pkg_clean")
    if os.path.exists(clean):
        shutil.rmtree(clean)
    os.makedirs(clean, exist_ok=True)

    # 1. mods
    smods = os.path.join(clean, "mods")
    os.makedirs(smods)
    # Select from installed client mods by fabric.mod.json id
    for fn in os.listdir(os.path.join(IDIR, "mods")):
        if not fn.endswith(".jar"):
            continue
        p = os.path.join(IDIR, "mods", fn)
        with zipfile.ZipFile(p) as z:
            m = json.loads(z.read("fabric.mod.json").decode("utf-8-sig"), strict=False)
            mid = m.get("id")
        if mid in SERVER_INCLUDE_FM_IDS:
            shutil.copy2(p, os.path.join(smods, fn))

    # Add servux, better-fabric-console, adventure-platform-fabric from staging
    for extra_dir in [os.path.join(ST, "mods_downloaded"), os.path.join(ST, "server_extra_mods")]:
        for fn in os.listdir(extra_dir):
            if not fn.endswith(".jar"):
                continue
            p = os.path.join(extra_dir, fn)
            try:
                with zipfile.ZipFile(p) as z:
                    m = json.loads(z.read("fabric.mod.json").decode("utf-8-sig"), strict=False)
                    mid = m.get("id")
            except Exception:
                continue
            if mid in ("servux", "better-fabric-console", "adventure-platform-fabric"):
                dst = os.path.join(smods, fn)
                if not os.path.exists(dst):
                    shutil.copy2(p, dst)

    # Audit server mods dependencies locally before ever running Java
    m_ids = {}
    for fn in os.listdir(smods):
        with zipfile.ZipFile(os.path.join(smods, fn)) as z:
            m = json.loads(z.read("fabric.mod.json").decode("utf-8-sig"), strict=False)
            m_ids[m["id"]] = (m.get("version"), m.get("depends", {}), fn)
            # provides
            for pr in m.get("provides", []) if isinstance(m.get("provides"), list) else []:
                m_ids[pr] = (m.get("version"), m.get("depends", {}), fn)
            # nested provides / modules
            for n in z.namelist():
                if n.startswith("META-INF/jars/") and n.endswith(".jar"):
                    import io
                    import resolve as rmod
                    with zipfile.ZipFile(io.BytesIO(z.read(n))) as nz:
                        if "fabric.mod.json" in nz.namelist():
                            nm = json.loads(nz.read("fabric.mod.json").decode("utf-8-sig"), strict=False)
                            ndeps = nm.get("depends", {}) or {}
                            mcrng = ndeps.get("minecraft")
                            if isinstance(mcrng, str) and mcrng != "*" and not rmod.sat_range("1.21.11", mcrng):
                                continue  # nested build for a different MC version
                            m_ids[nm["id"]] = (nm.get("version"), ndeps, "nested:" + n)
    m_ids["minecraft"] = ("1.21.11", {}, "vanilla")
    m_ids["fabricloader"] = ("0.20.1", {}, "loader")
    m_ids["java"] = ("21.0.7", {}, "java")

    import resolve
    missing = []
    for mid, (ver, deps, fn) in m_ids.items():
        for dk, dr in (deps or {}).items():
            if dk in ("fabric",) and dk in m_ids:
                pass
            if dk not in m_ids:
                if dk.startswith("fabric-") and "fabric-api" in m_ids:
                    # Check nested fabric modules - we included nested above
                    missing.append((mid, dk, dr, "not found"))
                else:
                    missing.append((mid, dk, dr, "not found"))
            else:
                dv = str(m_ids[dk][0])
                if not resolve.sat_range(dv, dr if isinstance(dr, str) else dr[0]):
                    missing.append((mid, dk, dr, dv))
    if missing:
        print("SERVER DEP WARNINGS:", missing, flush=True)
        # Filter benign warnings later if runtime passes
    print("Server mods count:", len(os.listdir(smods)), flush=True)

    # 2. libraries (copy from shared minecraft libraries cache for offline-ready server zip)
    mclib = os.path.join(MC_DIR, "libraries")
    slib = os.path.join(clean, "libraries")
    # Use same library set from merged instance JSON
    merged = json.load(open(os.path.join(IDIR, lh.NAME + ".json"), encoding="utf-8"))
    import build_instance as bi
    lib_count = 0
    for lib in merged["libraries"]:
        if not bi.rule_allows(lib.get("rules")):
            continue
        cp_i, _ = bi.artifact_info(lib)
        if cp_i:
            src = os.path.join(mclib, cp_i["path"])
            if os.path.isfile(src):
                dst = os.path.join(slib, cp_i["path"])
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(src, dst)
                lib_count += 1
    # Also include vanilla server-only libraries from vanilla 1.21.11.json if not already present
    van = json.load(open(os.path.join(MC_DIR, "versions", "1.21.11", "1.21.11.json"), encoding="utf-8"))
    for lib in van["libraries"]:
        if not bi.rule_allows(lib.get("rules")):
            continue
        cp_i, _ = bi.artifact_info(lib)
        if cp_i:
            src = os.path.join(mclib, cp_i["path"])
            dst = os.path.join(slib, cp_i["path"])
            if os.path.isfile(src) and not os.path.exists(dst):
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(src, dst)
                lib_count += 1
    print("Server libraries copied:", lib_count, flush=True)

    # 3. authlib-injector from HMCL verified local cache (prefer 1.2.8)
    for cand in [
        os.path.expanduser("~/.hmcl/dependencies/universal/authlib-injector-1.2.8.jar"),
        os.path.expanduser("~/.hmcl/dependencies/universal/authlib-injector-1.2.7.jar"),
        os.path.expanduser("~/.hmcl/dependencies/universal/authlib-injector-1.2.7.jar"),
    ]:
        if os.path.isfile(cand):
            shutil.copy2(cand, os.path.join(clean, "authlib-injector.jar"))
            break
    else:
        raise RuntimeError("authlib-injector jar not found in local HMCL cache")

    # 4. Configs: copy known server-side configs
    os.makedirs(os.path.join(clean, "config"), exist_ok=True)
    for rel in ["config/taxfreelevels.json", "config/grindenchantments/server.json", "config/QuickBackupMulti.json"]:
        src = os.path.join(IDIR, rel)
        if os.path.exists(src):
            dst = os.path.join(clean, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
    os.makedirs(os.path.join(clean, "MineConf"), exist_ok=True)
    shutil.copy2(os.path.join(IDIR, "MineConf", "NoExpensive.json"), os.path.join(clean, "MineConf", "NoExpensive.json"))
    os.makedirs(os.path.join(clean, "config", "carpet"), exist_ok=True)
    with open(os.path.join(clean, "config", "carpet", "default_carpet.conf"), "w") as f:
        f.write("language zh_cn\nopenFakePlayerInventory true\n")

    # 5. server.properties, eula.txt (false for distribution)
    mcj = json.load(open(os.path.join(ROOT, "research", "mc-1.21.11.json")))
    surl = mcj["downloads"]["server"]["url"]
    ssha = mcj["downloads"]["server"]["sha1"]
    props = {
        "server-port": "25599",
        "online-mode": "true",
        "white-list": "false",
        "motd": "CozyTech 1.21.11 Server",
        "gamemode": "survival",
        "difficulty": "normal",
        "hardcore": "false",
        "allow-nether": "true",
        "enable-command-block": "false",
        "view-distance": "12",
        "simulation-distance": "10",
        "max-tick-time": "-1",
        "spawn-protection": "0",
        "sync-chunk-writes": "false",
        "enable-status": "true",
        "pvp": "true",
    }
    with open(os.path.join(clean, "server.properties"), "w") as f:
        for k, v in props.items():
            f.write("%s=%s\n" % (k, v))
    with open(os.path.join(clean, "eula.txt"), "w") as f:
        f.write("# By changing to eula=true you agree to the Minecraft EULA (https://aka.ms/MinecraftEULA)\neula=false\n")

    script = """#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"

# Edit eula.txt to eula=true after reading https://aka.ms/MinecraftEULA
if [ -f eula.txt ] && ! grep -q '^eula=true' eula.txt; then
  echo "[CozyTech Server] Please read https://aka.ms/MinecraftEULA and set eula=true in eula.txt first."
  exit 1
fi

# Auto-download official Minecraft 1.21.11 server.jar if missing
if [ ! -f server.jar ]; then
  echo "[CozyTech Server] Downloading official server.jar..."
  curl -fSL --retry 3 -o server.jar "__SERVER_URL__"
fi
if command -v shasum >/dev/null 2>&1; then
  ACTUAL=$(shasum -a 1 server.jar | awk '{print $1}')
  if [ "$ACTUAL" != "__SERVER_SHA1__" ]; then
    echo "[CozyTech Server] server.jar sha1 mismatch: $ACTUAL"
    exit 1
  fi
fi

CP="server.jar:."
while IFS= read -r jar; do
  CP="$CP:$jar"
done < <(find libraries -name "*.jar" | sort)

JAVA_BIN="${JAVA_BIN:-java}"
echo "[CozyTech Server] Starting 1.21.11 Fabric (Loader 0.20.1) with LittleSkin Yggdrasil auth..."
exec "$JAVA_BIN" -Xms4G -Xmx8G -Dfile.encoding=UTF-8 \\
  -javaagent:authlib-injector.jar=https://littleskin.cn/api/yggdrasil/ \\
  -XX:+UseG1GC -XX:MaxGCPauseMillis=50 \\
  -cp "$CP" net.fabricmc.loader.impl.launch.knot.KnotServer nogui "$@"
""".replace("__SERVER_URL__", surl).replace("__SERVER_SHA1__", ssha)
    sp = os.path.join(clean, "start-server.sh")
    with open(sp, "w") as f:
        f.write(script)
    os.chmod(sp, 0o755)
    cmdp = os.path.join(clean, "start-server.command")
    with open(cmdp, "w") as f:
        f.write('#!/usr/bin/env bash\ncd "$(dirname "$0")"\nbash ./start-server.sh\n')
    os.chmod(cmdp, 0o755)
    print("Server clean package built at:", clean, flush=True)
    return clean


if __name__ == "__main__":
    apply_client_configs()
    build_server_clean()
