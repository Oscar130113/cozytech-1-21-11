#!/usr/bin/env python3
"""生成 CozyTech 1.21.11 的 Modrinth 整合包 (.mrpack) 与服务端 zip，并做规范/隐私/默认配置校验。

用法:
  python3 tools/build_pack.py            # 构建并校验
  python3 tools/build_pack.py --check    # 仅校验 dist/ 里已有产物
"""
import argparse
import hashlib
import io
import json
import os
import shutil
import sys
import zipfile
import zlib

TOOLS = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.dirname(TOOLS)
ST = os.path.join(WORK, "staging")
DIST = os.path.join(WORK, "dist")
TEMPLATES = os.path.join(TOOLS, "pack_templates")
DEFAULT_INSTANCE = os.environ.get("COZYTECH_INSTANCE", os.path.join(os.environ.get("MC_DIR", os.path.expanduser("~/.minecraft")), "versions", "1.21.11-Fabric-CozyTech"))

PACK_NAME = "CozyTech 温馨生电 1.21.11"
PACK_VERSION = "1.0.4"
MC_VERSION = "1.21.11"
LOADER_VERSION = "0.20.1"
PACK_SUMMARY = ("基于原 1.21.1 生电整合包升级到 1.21.11：Carpet / GCA / Litematica 生电套件、"
                "魔改铁砧、温馨光影与材质、优化模组；默认 Complementary Reimagined + Euphoria Patches")
MRPACK_NAME = "CozyTech-%s-%s.mrpack" % (MC_VERSION, PACK_VERSION)
SERVER_ZIP_NAME = "CozyTech-%s-%s-server.zip" % (MC_VERSION, PACK_VERSION)
FIXED_DT = (2026, 12, 26, 0, 0, 0)

DEFAULT_SHADER = "ComplementaryReimagined_r5.10.1 + EuphoriaPatches_1.11.8"
DEFAULT_IRIS_PROPS = (
    "#This file stores configuration options for Iris, such as the currently active shaderpack\n"
    "allowUnknownShaders=false\n"
    "colorSpace=SRGB\n"
    "disableUpdateMessage=false\n"
    "enableDebugOptions=false\n"
    "enableShaders=true\n"
    "maxShadowRenderDistance=32\n"
    "shaderPack=%s\n" % DEFAULT_SHADER
)
EXPECTED_RESOURCE_PACKS = [
    "file/3D Default 1.21.2+ v1.16.1.zip",
    "file/Seamless Glass.zip",  # 覆盖 3D Default 的 3D 玻璃模型，恢复原版模型以启用 Continuity 无缝玻璃
    "file/§6Dimensionalized 3D Essentials.zip",
    "file/Xaero-Maps-zh_CN-26.6.3+1.47.4.zip",
    "file/Sodium(钠)模组汉化包8.zip",
    "file/FA+Player-v1.1.zip",
    "file/§lBetter Beds.zip",
    "file/Emissive Glowing Ores (26.4).zip",
]
# 已取消启用、改名为 Z 前缀并仅留在实例本地的材质包，不再随整合包分发
OPTIONAL_RESOURCE_PACKS = []

# 不进入客户端的模组：ViaFabricPlus 移至 optional-mods，QuickBackupMulti 已移除
EXCLUDED_MOD_SLUGS = {"viafabricplus", "quickbackupmulti"}
# 已从包中剔除的光影：rethinking-voxels 加载失败；nostalgia-ultra 实机切换时长时间卡在加载界面
EXCLUDED_RESOURCE_KEYS = {"rethinking-voxels", "nostalgia-ultra"}

# config/ 下不打包的运行时/世界相关目录与文件（首次启动会自动生成）
CONFIG_EXCLUDE_PREFIXES = (
    "config/spark/tmp",
    "config/litematica/",
    "config/minihud/",
    "config/syncmatica/",
    "config/jei/server/world/",
    "config/fabric/",
    "config/xaero/",
    "config/viafabricplus/",
    "config/euphoria_patcher/",
)
CONFIG_EXCLUDE_FILES = {
    "config/sodium-fingerprint.json",
    "config/iris-excluded.json",
    "config/xaeropatreon.txt",
    "config/threadtweak.json",  # 含按本机 CPU 核心数生成的线程数，交给各机器首次启动自动生成
}
# Xaero 小地图/世界地图：只随包分发通用默认配置与 HUD 位置，路径点/按世界生成的配置全部排除
XAERO_CONFIG_INCLUDE = {
    "config/xaero/lib/client.cfg",
    "config/xaero/lib/common.cfg",
    "config/xaero/lib/profiles/default.cfg",
    "config/xaero/lib/server_profiles/default.cfg",
    "config/xaero/minimap/client.cfg",
    "config/xaero/minimap/common.cfg",
    "config/xaero/minimap/default_radar_categories_client.json",
    "config/xaero/minimap/default_radar_categories_server.json",
    "config/xaero/minimap/profiles/default.cfg",
    "config/xaero/minimap/profiles/info_display_config/default.cfg.txt",
    "config/xaero/minimap/server_profiles/default.cfg",
    "config/xaero/world-map/client.cfg",
    "config/xaero/world-map/common.cfg",
    "config/xaero/world-map/profiles/default.cfg",
    "config/xaero/world-map/server_profiles/default.cfg",
}
EXTRA_CONFIG_INCLUDE = {"config/xaerohud.txt"}

# 隐私 / 运行时文件：绝不允许出现在任何交付物里
FORBIDDEN_PREFIXES = (
    "saves/", "logs/", "replay_recordings/", "replay_videos/", "crash-reports/", "natives/",
    ".fabric/", ".cache/", ".replay_cache/", "_IAS_ACCOUNTS", "CustomSkinLoader/",
    "XaeroWaypoints_BACKUP", "syncmatics/", "quickPlay/", "downloads/", "itemscroller/",
    "QuickBackupMulti/", "backups/", "world/", "libraries/",
)
FORBIDDEN_EXACT = {
    "servers.dat", "servers.dat_old", "usercache.json", "hmclversion.cfg", "debug-profile.json",
    "options.initial.txt", "session.lock", "eula.txt",
}
FORBIDDEN_SUBSTRINGS = ("session.lock", "_IAS_ACCOUNTS", "DO_NOT_SEND_TO_ANYONE", ".DS_Store", ".tmp", ".parts")
PRIVATE_MARKERS = ("localuser", "WinAdmin", "C:\\home\\", "/home/")
TEXT_SCAN_EXTS = {
    ".json", ".json5", ".toml", ".cfg", ".txt", ".properties", ".conf", ".ini", ".md",
    ".yml", ".yaml", ".xml", ".command", ".sh", ".py", ".mcmeta", ".bat",
}
ALLOWED_TOP_DIRS = ("mods/", "shaderpacks/", "resourcepacks/")
ENV_VALUES = {"required", "optional", "unsupported"}


class PackValidationError(Exception):
    pass


def sha_hash(path, alg):
    h = hashlib.new(alg)
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_file(path):
    return sha_hash(path, "sha256")


def is_hex(s, n):
    if not isinstance(s, str) or len(s) != n:
        return False
    try:
        int(s, 16)
        return True
    except ValueError:
        return False


def is_forbidden_path(rel):
    rel = rel.replace("\\", "/").lstrip("/")
    if rel in FORBIDDEN_EXACT:
        return True
    for p in FORBIDDEN_PREFIXES:
        if rel.startswith(p):
            return True
    return any(s in rel for s in FORBIDDEN_SUBSTRINGS)


SERVER_FORBIDDEN_PREFIXES = ("world/", "logs/", "backups/", "crash-reports/", "_IAS_ACCOUNTS", ".cache/")
SERVER_FORBIDDEN_EXACT = {"usercache.json", "session.lock", ".DS_Store", "servers.dat", "servers.dat_old"}


def is_forbidden_server_path(rel):
    rel = rel.replace("\\", "/").lstrip("/")
    if rel in SERVER_FORBIDDEN_EXACT:
        return True
    if any(rel.startswith(p) for p in SERVER_FORBIDDEN_PREFIXES):
        return True
    return any(s in rel for s in ("session.lock", "_IAS_ACCOUNTS", "DO_NOT_SEND_TO_ANYONE", ".DS_Store", ".tmp", ".parts"))


def scan_private_markers(rel, data):
    """在文本类文件内容里查找个人路径/用户名标记，返回命中的标记列表。"""
    ext = os.path.splitext(rel)[1].lower()
    if ext not in TEXT_SCAN_EXTS:
        return []
    text = data.decode("utf-8", errors="ignore")
    return [m for m in PRIVATE_MARKERS if m in text]


def config_include(rel):
    rel = rel.replace(os.sep, "/")
    if rel in CONFIG_EXCLUDE_FILES:
        return False
    if rel in EXTRA_CONFIG_INCLUDE:
        return True
    if rel.startswith("config/xaero/"):
        return rel in XAERO_CONFIG_INCLUDE
    # IPN 会按存档名生成子目录（如 inventoryprofilesnext/<世界名>/...），只保留通用配置
    ipn = "config/inventoryprofilesnext/"
    if rel.startswith(ipn):
        rest = rel[len(ipn):]
        return rest == "inventoryprofiles.json" or rest.startswith("integrationHints/")
    for p in CONFIG_EXCLUDE_PREFIXES:
        if rel == p.rstrip("/") or rel.startswith(p):
            return False
    return True


# --------------------------------------------------------------------------- #
# 清单与文件条目
# --------------------------------------------------------------------------- #
def load_manifests(work=WORK):
    with open(os.path.join(work, "staging", "client_mods_installed.json"), encoding="utf-8") as f:
        mods = json.load(f)
    with open(os.path.join(work, "staging", "resources_manifest.json"), encoding="utf-8") as f:
        resources = json.load(f)
    return mods, resources



def server_mod_filenames(work=WORK):
    d = os.path.join(work, "staging", "server_pkg_clean", "mods")
    return set(n for n in os.listdir(d) if n.endswith(".jar"))


def check_resource_pack_mcmeta(instance_dir, resources):
    """1.21.11 对 pack.mcmeta 的新规则：pack_format > 64 时禁用 supported_formats（已废弃），
    且必须提供 min_format/max_format，否则原版会拒绝加载整个材质包。"""
    problems = []
    for key, info in resources.items():
        if key in EXCLUDED_RESOURCE_KEYS:
            continue
        if info.get("folder") != "resourcepacks":
            continue
        fm = info.get("file")
        fn = fm["filename"] if fm else os.path.basename(info.get("path", ""))
        src = os.path.join(instance_dir, "resourcepacks", fn)
        if not os.path.isfile(src):
            continue  # 缺文件由 build_file_entries 统一报错
        try:
            with zipfile.ZipFile(src) as z:
                meta = json.loads(z.read("pack.mcmeta").decode("utf-8-sig"))
            pk = meta.get("pack", {})
            pf = pk.get("pack_format")
            if isinstance(pf, int) and pf > 64:
                if "supported_formats" in pk:
                    problems.append("%s: pack_format=%d 仍使用已废弃的 supported_formats（1.21.11 拒绝加载）" % (fn, pf))
                if "min_format" not in pk or "max_format" not in pk:
                    problems.append("%s: pack_format=%d 缺少 min_format/max_format（1.21.11 拒绝加载）" % (fn, pf))
        except (zipfile.BadZipFile, KeyError, ValueError) as e:
            problems.append("%s: pack.mcmeta 解析失败: %s" % (fn, e))
    if problems:
        raise PackValidationError("材质包 pack.mcmeta 校验失败:\n  " + "\n  ".join(problems))


def build_file_entries(mods, resources, instance_dir, server_mods):
    """返回 (files, override_resources, stats)。

    Modrinth 上有原始文件且本地哈希一致的条目写入 mrpack 的 files（由启动器从 CDN 下载并校验）；
    哈希不一致（例如本地修过 pack.mcmeta 的汉化包）或无 Modrinth 来源的条目进 overrides。
    """
    files = []
    override_resources = []  # 需要进 overrides 的资源 [(folder, filename, src_path, reason)]
    stats = {"mods_cdn": 0, "mods_override": 0, "mods_skipped": 0, "res_cdn": 0, "res_override": 0, "res_skipped": 0}

    for m in mods:
        slug = m.get("slug")
        fn = m["filename"]
        if slug in EXCLUDED_MOD_SLUGS:
            stats["mods_skipped"] += 1
            continue
        fm = m.get("file_meta")
        src = os.path.join(instance_dir, "mods", fn)
        if not fm or not m.get("from_modrinth"):
            if not os.path.isfile(src):
                raise PackValidationError("缺少非 Modrinth 模组文件: %s" % src)
            stats["mods_override"] += 1
            override_resources.append(("mods", fn, src, "non-modrinth"))
            continue
        if not os.path.isfile(src):
            raise PackValidationError("实例 mods/ 中缺少模组: %s" % fn)
        if sha_hash(src, "sha1") != fm["hashes"]["sha1"]:
            stats["mods_override"] += 1
            override_resources.append(("mods", fn, src, "local-hash-mismatch"))
            continue
        env_server = "required" if fn in server_mods else "unsupported"
        files.append({
            "path": "mods/" + fn,
            "hashes": {"sha1": fm["hashes"]["sha1"], "sha512": fm["hashes"]["sha512"]},
            "env": {"client": "required", "server": env_server},
            "downloads": [fm["url"]],
            "fileSize": fm["size"],
        })
        stats["mods_cdn"] += 1

    for key, info in resources.items():
        if key in EXCLUDED_RESOURCE_KEYS:
            stats["res_skipped"] += 1
            continue
        folder = info["folder"]
        fm = info.get("file")
        fn = fm["filename"] if fm else os.path.basename(info["path"])
        src = os.path.join(instance_dir, folder, fn)
        if not fm or not fm.get("url"):
            if not os.path.isfile(src):
                raise PackValidationError("缺少资源文件: %s" % src)
            stats["res_override"] += 1
            override_resources.append((folder, fn, src, "non-modrinth"))
            continue
        if not os.path.isfile(src):
            raise PackValidationError("实例 %s/ 中缺少资源: %s" % (folder, fn))
        if sha_hash(src, "sha1") != fm["hashes"]["sha1"]:
            stats["res_override"] += 1
            override_resources.append((folder, fn, src, "local-hash-mismatch"))
            continue
        files.append({
            "path": folder + "/" + fn,
            "hashes": {"sha1": fm["hashes"]["sha1"], "sha512": fm["hashes"]["sha512"]},
            "env": {"client": "required", "server": "unsupported"},
            "downloads": [fm["url"]],
            "fileSize": fm["size"],
        })
        stats["res_cdn"] += 1

    files.sort(key=lambda x: x["path"])
    return files, override_resources, stats


def build_index(files):
    return {
        "formatVersion": 1,
        "game": "minecraft",
        "versionId": PACK_VERSION,
        "name": PACK_NAME,
        "summary": PACK_SUMMARY,
        "files": files,
        "dependencies": {"minecraft": MC_VERSION, "fabric-loader": LOADER_VERSION},
    }


# --------------------------------------------------------------------------- #
# overrides 目录
# --------------------------------------------------------------------------- #
def _copy_file(src, dst, mode=None):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copyfile(src, dst)
    if mode is not None:
        os.chmod(dst, mode)


def stage_overrides(work, instance_dir, out_dir, override_resources, log=None):
    """把 overrides/ 内容装配到 out_dir，返回统计信息。"""
    if os.path.isdir(out_dir):
        shutil.rmtree(out_dir)
    os.makedirs(out_dir)
    copied = {"config": 0, "schematics": 0, "overrides_res": 0}

    # 1) config/（过滤运行时/世界相关项）
    cfg_src = os.path.join(instance_dir, "config")
    for dp, dn, fns in os.walk(cfg_src):
        dn[:] = sorted(dn)
        for fn in sorted(fns):
            sp = os.path.join(dp, fn)
            rel = os.path.relpath(sp, instance_dir).replace(os.sep, "/")
            if not config_include(rel):
                continue
            _copy_file(sp, os.path.join(out_dir, rel))
            copied["config"] += 1

    # 2) 默认光影配置（固定为 Complementary + Euphoria 补丁目录）
    iris_dst = os.path.join(out_dir, "config", "iris.properties")
    os.makedirs(os.path.dirname(iris_dst), exist_ok=True)
    with open(iris_dst, "w", encoding="utf-8", newline="\n") as f:
        f.write(DEFAULT_IRIS_PROPS)

    # 3) options.txt / schematics / 非 CDN 资源（FTB 模组、改过的汉化包等）
    _copy_file(os.path.join(instance_dir, "options.txt"), os.path.join(out_dir, "options.txt"))
    sch_src = os.path.join(instance_dir, "schematics")
    if os.path.isdir(sch_src):
        for dp, dn, fns in os.walk(sch_src):
            for fn in sorted(fns):
                if fn in (".DS_Store", "session.lock", "Thumbs.db") or fn.endswith((".tmp", ".part")):
                    continue
                sp = os.path.join(dp, fn)
                rel = os.path.relpath(sp, instance_dir).replace(os.sep, "/")
                _copy_file(sp, os.path.join(out_dir, rel))
                copied["schematics"] += 1
    for folder, fn, src, _reason in override_resources:
        _copy_file(src, os.path.join(out_dir, folder, fn))
        copied["overrides_res"] += 1

    # 4) optional-mods（ViaFabricPlus 及说明）
    opt_src = os.path.join(instance_dir, "optional-mods")
    if os.path.isdir(opt_src):
        for fn in sorted(os.listdir(opt_src)):
            sp = os.path.join(opt_src, fn)
            if os.path.isfile(sp) and fn.endswith(".jar"):
                _copy_file(sp, os.path.join(out_dir, "optional-mods", fn))
    _copy_file(os.path.join(TEMPLATES, "optional-mods-README.txt"), os.path.join(out_dir, "optional-mods", "README.txt"))

    # 5) 备份脚本与说明
    _copy_file(os.path.join(TOOLS, "backup.py"), os.path.join(out_dir, "backup.py"), 0o755)
    _copy_file(os.path.join(TEMPLATES, "backup.command"), os.path.join(out_dir, "backup.command"), 0o755)
    _copy_file(os.path.join(TEMPLATES, "README-CozyTech.txt"), os.path.join(out_dir, "README-CozyTech.txt"))

    if log is not None:
        log.update(copied)
    return copied


# --------------------------------------------------------------------------- #
# 确定性 zip 写入
# --------------------------------------------------------------------------- #
def _zip_write(zf, arcname, src_path=None, data=None, mode=0o644):
    zi = zipfile.ZipInfo(arcname, date_time=FIXED_DT)
    zi.compress_type = zipfile.ZIP_DEFLATED
    zi.external_attr = ((0o100000 | mode) & 0xFFFF) << 16
    zi.flag_bits |= 0x800  # UTF-8 文件名
    if data is None:
        with open(src_path, "rb") as f:
            data = f.read()
    zf.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)


def write_mrpack(out_path, index, overrides_dir):
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    tmp = out_path + ".tmp"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
        _zip_write(zf, "modrinth.index.json",
                   data=(json.dumps(index, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
        entries = []
        for dp, dn, fns in os.walk(overrides_dir):
            dn[:] = sorted(dn)
            for fn in fns:
                sp = os.path.join(dp, fn)
                rel = os.path.relpath(sp, overrides_dir).replace(os.sep, "/")
                entries.append((rel, sp))
        for rel, sp in sorted(entries):
            mode = os.stat(sp).st_mode & 0o777
            _zip_write(zf, "overrides/" + rel, src_path=sp, mode=mode)
    os.replace(tmp, out_path)


def write_server_zip(server_dir, out_path):
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    tmp = out_path + ".tmp"
    entries = []  # (arcname, src_path, mode)
    for dp, dn, fns in os.walk(server_dir):
        dn[:] = sorted(n for n in dn if n not in ("logs", "world", "backups", "crash-reports"))
        for fn in sorted(fns):
            if fn in (".DS_Store", "session.lock", "usercache.json"):
                continue
            sp = os.path.join(dp, fn)
            rel = os.path.relpath(sp, server_dir).replace(os.sep, "/")
            mode = os.stat(sp).st_mode & 0o777
            if rel in ("start-server.sh", "start-server.command", "backup.sh"):
                mode |= 0o111
            entries.append((rel, sp, mode))
    # 附加：备份脚本与服务器说明
    entries.append(("backup.py", os.path.join(TOOLS, "backup.py"), 0o755))
    entries.append(("backup.sh", os.path.join(TEMPLATES, "backup.sh"), 0o755))
    entries.append(("README-SERVER.txt", os.path.join(TEMPLATES, "README-SERVER.txt"), 0o644))
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
        for rel, sp, mode in sorted(entries):
            _zip_write(zf, rel, src_path=sp, mode=mode)
    os.replace(tmp, out_path)


# --------------------------------------------------------------------------- #
# 校验
# --------------------------------------------------------------------------- #
def _zip_rel_names(zf):
    names = zf.namelist()
    rels = []
    for n in names:
        rels.append(n[len("overrides/"):] if n.startswith("overrides/") else n)
    return names, rels


def validate_mrpack(path, expect_mods=80, expect_files=None):
    """按 Modrinth .mrpack 规范 + 本包约束校验，返回报告 dict（errors 为空即通过）。"""
    errors = []
    report = {"path": path, "errors": errors}

    def err(msg):
        errors.append(msg)

    if not os.path.isfile(path):
        err("文件不存在: %s" % path)
        return report
    if not zipfile.is_zipfile(path):
        err("不是合法 zip")
        return report
    with zipfile.ZipFile(path) as zf:
        try:
            bad = zf.testzip()
        except (zipfile.BadZipFile, zlib.error, OSError) as e:
            err("zip 损坏: %s" % e)
            return report
        if bad is not None:
            err("zip CRC 损坏: %s" % bad)
        names = zf.namelist()
        if len(names) != len(set(names)):
            err("zip 内存在重复条目")
        for n in names:
            if n.startswith("/") or ".." in n.split("/") or "\\" in n:
                err("非法条目路径: %s" % n)
        if "modrinth.index.json" not in names:
            err("缺少 modrinth.index.json")
            return report
        try:
            index = json.loads(zf.read("modrinth.index.json").decode("utf-8"))
        except Exception as e:  # noqa: BLE001
            err("modrinth.index.json 解析失败: %s" % e)
            return report
        report["index"] = index

        # ---- index 结构 ----
        if index.get("formatVersion") != 1:
            err("formatVersion 必须为 1")
        if index.get("game") != "minecraft":
            err("game 必须为 minecraft")
        for k in ("versionId", "name"):
            if not isinstance(index.get(k), str) or not index.get(k):
                err("缺少字段 %s" % k)
        deps = index.get("dependencies") or {}
        if deps.get("minecraft") != MC_VERSION:
            err("dependencies.minecraft 应为 %s，实际 %r" % (MC_VERSION, deps.get("minecraft")))
        if deps.get("fabric-loader") != LOADER_VERSION:
            err("dependencies.fabric-loader 应为 %s，实际 %r" % (LOADER_VERSION, deps.get("fabric-loader")))

        files = index.get("files")
        if not isinstance(files, list) or not files:
            err("files 必须为非空数组")
            files = []
        seen_paths = set()
        mod_names = []
        for i, f in enumerate(files):
            tag = "files[%d]" % i
            if not isinstance(f, dict):
                err(tag + " 不是对象")
                continue
            p = f.get("path", "")
            tag = "files[%d](%s)" % (i, p)
            if not isinstance(p, str) or not p or p.startswith("/") or ".." in p.split("/") or "\\" in p:
                err(tag + " path 非法")
                continue
            if p in seen_paths:
                err(tag + " path 重复")
            seen_paths.add(p)
            if not p.startswith(ALLOWED_TOP_DIRS):
                err(tag + " 不在允许的目录: %s" % (ALLOWED_TOP_DIRS,))
            hashes = f.get("hashes") or {}
            if not is_hex(hashes.get("sha1"), 40):
                err(tag + " sha1 非法")
            if not is_hex(hashes.get("sha512"), 128):
                err(tag + " sha512 非法")
            dl = f.get("downloads")
            if not isinstance(dl, list) or not dl or not all(isinstance(u, str) and u.startswith("https://") for u in dl):
                err(tag + " downloads 必须为非空 https 列表")
            if not isinstance(f.get("fileSize"), int) or f.get("fileSize", 0) <= 0:
                err(tag + " fileSize 非法")
            env = f.get("env")
            if not isinstance(env, dict) or env.get("client") not in ENV_VALUES or env.get("server") not in ENV_VALUES:
                err(tag + " env 非法: %r" % (env,))
            else:
                if env["client"] != "required":
                    err(tag + " env.client 应为 required")
                if p.startswith("mods/") and env["server"] not in ("required", "unsupported"):
                    err(tag + " env.server 非法")
                if not p.startswith("mods/") and env["server"] != "unsupported":
                    err(tag + " 非模组资源 env.server 应为 unsupported")
            if p.startswith("mods/"):
                if not p.endswith(".jar"):
                    err(tag + " 模组文件应以 .jar 结尾")
                mod_names.append(p.split("/", 1)[1])

        # ---- overrides ----
        ov_names = [n for n in names if n.startswith("overrides/") and not n.endswith("/")]
        if not ov_names:
            err("缺少 overrides/ 内容")
        ov_rels = {n[len("overrides/"):]: n for n in ov_names}
        for rel, n in ov_rels.items():
            if rel in seen_paths:
                err("overrides 与 files 路径冲突: %s" % rel)
            if is_forbidden_path(rel):
                err("overrides 包含禁止的文件: %s" % rel)
            if rel.startswith("mods/") and rel.endswith(".jar"):
                mod_names.append(rel.split("/", 1)[1])
            try:
                data = zf.read(n)
            except (zipfile.BadZipFile, zlib.error, OSError) as e:
                err("读取条目失败 %s: %s" % (rel, e))
                continue
            for marker in scan_private_markers(rel, data):
                err("overrides 文件包含隐私/机器标记 %r: %s" % (marker, rel))

        # ---- 隐私：files 路径同样检查 ----
        for p in seen_paths:
            if is_forbidden_path(p):
                err("files 包含禁止的路径: %s" % p)

        # ---- 数量与重复 ----
        report["mod_count"] = len(mod_names)
        report["file_count"] = len(files)
        report["override_count"] = len(ov_names)
        if len(mod_names) != len(set(mod_names)):
            err("模组文件重名: %s" % sorted({m for m in mod_names if mod_names.count(m) > 1}))
        if expect_mods is not None and len(mod_names) != expect_mods:
            err("模组数量应为 %d，实际 %d" % (expect_mods, len(mod_names)))
        if expect_files is not None and len(files) != expect_files:
            err("files 数量应为 %d，实际 %d" % (expect_files, len(files)))

        # ---- 关键默认配置 ----
        def ov_text(rel):
            n = ov_rels.get(rel)
            if n is None:
                err("缺少 overrides/%s" % rel)
                return ""
            return zf.read(n).decode("utf-8", errors="replace")

        iris = ov_text("config/iris.properties")
        if ("shaderPack=%s" % DEFAULT_SHADER) not in iris:
            err("iris.properties 默认光影不正确")
        if "enableShaders=true" not in iris:
            err("iris.properties 未开启光影")
        carpet = ov_text("config/carpet/default_carpet.conf")
        for line in ("language zh_cn", "fakePlayerResident true", "openFakePlayerInventory true"):
            if line not in carpet:
                err("default_carpet.conf 缺少: " + line)
        replay = ov_text("config/replaymod.json")
        try:
            rj = json.loads(replay)
            if rj["recording"]["recordSingleplayer"] is not True:
                err("replaymod.json recordSingleplayer 应为 true")
            if rj["recording"]["recordServer"] is not False:
                err("replaymod.json recordServer 应为 false")
            if rj["recording"]["autoStartRecording"] is not True:
                err("replaymod.json autoStartRecording 应为 true")
        except Exception as e:  # noqa: BLE001
            err("replaymod.json 解析失败: %s" % e)
        opts = ov_text("options.txt")
        for rp in EXPECTED_RESOURCE_PACKS:
            if rp not in opts:
                err("options.txt 未启用材质: " + rp)
        # overrides 内材质包的 pack.mcmeta 必须满足 1.21.11 规则（pack_format>64 禁用 supported_formats 且需 min/max_format）
        for n in names:
            if n.startswith("overrides/resourcepacks/") and n.endswith(".zip"):
                try:
                    with zipfile.ZipFile(io.BytesIO(zf.read(n))) as rz:
                        meta = json.loads(rz.read("pack.mcmeta").decode("utf-8-sig"))
                    pk = meta.get("pack", {})
                    pf = pk.get("pack_format")
                    if isinstance(pf, int) and pf > 64:
                        if "supported_formats" in pk:
                            err("%s: pack_format>64 使用已废弃的 supported_formats" % n)
                        if "min_format" not in pk or "max_format" not in pk:
                            err("%s: pack_format>64 缺少 min_format/max_format" % n)
                except (zipfile.BadZipFile, KeyError, ValueError) as e:
                    err("%s: pack.mcmeta 解析失败: %s" % (n, e))
        # 无缝玻璃覆盖包：必须在 3D Default 之上，且还原的是原版 cube_all 玻璃模型
        sg_rel = "resourcepacks/Seamless Glass.zip"
        if sg_rel not in ov_rels:
            err("缺少 overrides/" + sg_rel)
        else:
            try:
                with zipfile.ZipFile(io.BytesIO(zf.read(ov_rels[sg_rel]))) as sgz:
                    gj = json.loads(sgz.read("assets/minecraft/models/block/glass.json"))
                    if gj.get("parent") != "minecraft:block/cube_all":
                        err("Seamless Glass 的 glass.json 应为原版 cube_all（否则无法配合 Continuity 连通纹理）")
                    if "assets/minecraft/models/block/template_glass_pane_side.json" not in sgz.namelist():
                        err("Seamless Glass 缺少原版玻璃板模板")
            except (zipfile.BadZipFile, KeyError, ValueError) as e:
                err("Seamless Glass 覆盖包解析失败: %s" % e)
        rp_line = next((l for l in opts.splitlines() if l.startswith("resourcePacks:")), "")
        try:
            rp_arr = json.loads(rp_line.split(":", 1)[1])
            if "file/Seamless Glass.zip" in rp_arr and "file/3D Default 1.21.2+ v1.16.1.zip" in rp_arr:
                if rp_arr.index("file/Seamless Glass.zip") < rp_arr.index("file/3D Default 1.21.2+ v1.16.1.zip"):
                    err("Seamless Glass 必须排在 3D Default 之上")
        except (ValueError, IndexError):
            err("options.txt resourcePacks 解析失败")
        if "lang:zh_cn" not in opts:
            err("options.txt 语言应为 zh_cn")
        if "config/ftbultimine-server.json5" not in ov_rels:
            err("缺少 overrides/config/ftbultimine-server.json5")
        if "mods/ftb-library-fabric-2111.1.1.jar" not in ov_rels:
            err("缺少 overrides/mods/ftb-library-fabric-2111.1.1.jar")
        if "mods/ftb-ultimine-fabric-2111.1.1.jar" not in ov_rels:
            err("缺少 overrides/mods/ftb-ultimine-fabric-2111.1.1.jar")
        for req in ("backup.py", "README-CozyTech.txt", "optional-mods/ViaFabricPlus-4.4.15.jar",
                    "optional-mods/README.txt"):
            if req not in ov_rels:
                err("缺少 overrides/" + req)
        # 小地图默认配置：确保进游戏即可显示，且不携带任何路径点/世界信息
        mm = ov_text("config/xaero/minimap/profiles/default.cfg")
        if "display_minimap = true" not in mm or "display_radar = true" not in mm:
            err("xaero 小地图默认未开启")
        for rel in XAERO_CONFIG_INCLUDE:
            if rel not in ov_rels:
                err("缺少 overrides/" + rel)
        if any("xaero" in n.lower() and "waypoints" in n.lower() for n in ov_names):
            err("overrides 不应包含 Xaero 路径点")
        # 动作优化与小地图增强模组
        for expected in ("notenoughanimations-fabric-1.12.8-mc1.21.11.jar",
                         "waveycapes-fabric-1.11.4-mc1.21.11.jar",
                         "skinlayers3d-fabric-1.12.0-mc1.21.11.jar",
                         "fwa+1.21.11-1.3.15.jar",
                         "XaeroPlus-2.37.4+fabric-1.21.11-WM1.47.2-MM26.6.2.jar",
                         "xaeros-playerposition-fabric-1.3.0-1.21.11.jar",
                         "SmoothPlayerAnimations_Fabric_1.21.11_2.1.0.jar"):
            if expected not in mod_names and expected not in ov_rels:
                err("缺少动作优化/小地图模组: " + expected)
        # 被排除的光影不应出现
        if any("rethinking-voxels" in n for n in names):
            err("rethinking-voxels 应已剔除")
        if any("quickbackupmulti" in n.lower() or "QuickBakcupMulti" in n for n in names):
            err("QuickBackupMulti 应已移除")
        report["zip_bytes"] = os.path.getsize(path)
    return report


def validate_server_zip(path, expect_mods=None):
    errors = []
    report = {"path": path, "errors": errors}

    def err(msg):
        errors.append(msg)

    if not os.path.isfile(path) or not zipfile.is_zipfile(path):
        err("服务端包不存在或不是 zip: %s" % path)
        return report
    with zipfile.ZipFile(path) as zf:
        try:
            bad = zf.testzip()
        except (zipfile.BadZipFile, zlib.error, OSError) as e:
            err("zip 损坏: %s" % e)
            return report
        if bad is not None:
            err("zip CRC 损坏: %s" % bad)
        names = zf.namelist()
        if len(names) != len(set(names)):
            err("zip 内存在重复条目")
        for n in names:
            if n.startswith("/") or ".." in n.split("/") or "\\" in n:
                err("非法条目路径: %s" % n)
            if is_forbidden_server_path(n):
                err("服务端包包含禁止的文件: %s" % n)
            for marker in scan_private_markers(n, zf.read(n)):
                err("服务端包文件包含隐私/机器标记 %r: %s" % (marker, n))
        for req in ("start-server.sh", "start-server.command", "authlib-injector.jar", "eula.txt",
                    "server.properties", "README-SERVER.txt", "backup.py", "backup.sh",
                    "config/ftbultimine-server.json5", "config/carpet/default_carpet.conf",
                    "config/grindenchantments/server.json", "config/taxfreelevels.json",
                    "MineConf/NoExpensive.json", "mods/fabric-carpet-1.21.11-1.4.194+v251223.jar",
                    "mods/servux-fabric-1.21.11-0.9.10.jar", "mods/spark-1.10.170-fabric.jar"):
            if req not in names:
                err("缺少 " + req)
        mods = [n for n in names if n.startswith("mods/") and n.endswith(".jar")]
        report["mod_count"] = len(mods)
        if expect_mods is not None and len(mods) != expect_mods:
            err("服务端模组数量应为 %d，实际 %d" % (expect_mods, len(mods)))
        props = zf.read("server.properties").decode("utf-8", errors="replace") if "server.properties" in names else ""
        for line in ("online-mode=true", "enforce-secure-profile=false", "server-port=25599"):
            if line not in props:
                err("server.properties 缺少: " + line)
        eula = zf.read("eula.txt").decode("utf-8", errors="replace") if "eula.txt" in names else ""
        if "eula=false" not in eula:
            err("eula.txt 应保持 eula=false 由服主自行确认")
        sh = zf.read("start-server.sh").decode("utf-8", errors="replace") if "start-server.sh" in names else ""
        for s in ("authlib-injector.jar=https://littleskin.cn/api/yggdrasil/", "KnotServer", "nogui"):
            if s not in sh:
                err("start-server.sh 缺少: " + s)
        carpet = zf.read("config/carpet/default_carpet.conf").decode("utf-8", errors="replace") if "config/carpet/default_carpet.conf" in names else ""
        for line in ("language zh_cn", "fakePlayerResident true"):
            if line not in carpet:
                err("服务端 default_carpet.conf 缺少: " + line)
        report["zip_bytes"] = os.path.getsize(path)
    return report


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #
def build(instance_dir=DEFAULT_INSTANCE, work=WORK, log=print):
    dist = os.path.join(work, "dist")
    os.makedirs(dist, exist_ok=True)
    mods, resources = load_manifests(work)
    server_mods = server_mod_filenames(work)
    check_resource_pack_mcmeta(instance_dir, resources)
    files, override_resources, fstats = build_file_entries(mods, resources, instance_dir, server_mods)
    log("files(CDN): %d 条; 需进 overrides 的资源: %s" % (len(files), [(f[0], f[1], f[3]) for f in override_resources]))

    overrides_dir = os.path.join(work, "staging", "pack_overrides")
    ostats = stage_overrides(work, instance_dir, overrides_dir, override_resources)
    log("overrides: %s" % ostats)

    index = build_index(files)
    mrpack_path = os.path.join(dist, MRPACK_NAME)
    write_mrpack(mrpack_path, index, overrides_dir)
    expected_mods = sum(1 for m in mods if m["slug"] not in EXCLUDED_MOD_SLUGS)
    report = validate_mrpack(mrpack_path, expect_mods=expected_mods)
    if report["errors"]:
        raise PackValidationError("mrpack 校验失败:\n  - " + "\n  - ".join(report["errors"]))

    server_src = os.path.join(work, "staging", "server_pkg_clean")
    server_zip = os.path.join(dist, SERVER_ZIP_NAME)
    write_server_zip(server_src, server_zip)
    srep = validate_server_zip(server_zip, expect_mods=len(server_mods))
    if srep["errors"]:
        raise PackValidationError("服务端包校验失败:\n  - " + "\n  - ".join(srep["errors"]))

    build_report = {
        "builtAt": "deterministic",
        "pack": {"name": PACK_NAME, "version": PACK_VERSION, "minecraft": MC_VERSION, "fabricLoader": LOADER_VERSION},
        "mrpack": {"file": MRPACK_NAME, "bytes": os.path.getsize(mrpack_path), "sha256": sha256_file(mrpack_path),
                   "files_cdn": len(files), "mods_total": report["mod_count"], "overrides_entries": report["override_count"],
                   "stats": fstats, "overrides": ostats},
        "server_zip": {"file": SERVER_ZIP_NAME, "bytes": os.path.getsize(server_zip), "sha256": sha256_file(server_zip),
                       "mods": srep["mod_count"]},
        "override_resources": [{"folder": f[0], "filename": f[1], "reason": f[3]} for f in override_resources],
    }
    with open(os.path.join(dist, "build_report.json"), "w", encoding="utf-8") as f:
        json.dump(build_report, f, ensure_ascii=False, indent=2)
    log("mrpack : %s (%.1f MB, sha256=%s)" % (mrpack_path, build_report["mrpack"]["bytes"] / 1048576.0, build_report["mrpack"]["sha256"][:16]))
    log("server : %s (%.1f MB, sha256=%s)" % (server_zip, build_report["server_zip"]["bytes"] / 1048576.0, build_report["server_zip"]["sha256"][:16]))
    return build_report


def main(argv=None):
    ap = argparse.ArgumentParser(description="构建 CozyTech 1.21.11 整合包与服务端包")
    ap.add_argument("--check", action="store_true", help="只校验 dist/ 已有产物")
    ap.add_argument("--instance", default=DEFAULT_INSTANCE)
    args = ap.parse_args(argv)
    if args.check:
        ok = True
        for path, fn in ((os.path.join(DIST, MRPACK_NAME), validate_mrpack), (os.path.join(DIST, SERVER_ZIP_NAME), validate_server_zip)):
            rep = fn(path)
            print("%s: %s" % (os.path.basename(path), "OK" if not rep["errors"] else "FAIL"))
            for e in rep["errors"]:
                ok = False
                print("  - " + e)
        return 0 if ok else 1
    try:
        build(instance_dir=args.instance)
    except PackValidationError as e:
        print("ERROR:", e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
