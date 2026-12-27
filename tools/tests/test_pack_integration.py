"""集成测试：用 dist 里的真实产物验证 mrpack 能还原出“已通过实测的实例”，并确认原 1.21.1 目录零改动。"""
import hashlib
import json
import os
import sys
import tempfile
import unittest
import zipfile

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

import build_pack as bp  # noqa: E402

MC_DIR = os.environ.get("MC_DIR", os.path.join(os.path.expanduser("~"), ".minecraft"))
IDIR = os.path.join(MC_DIR, "versions", "1.21.11-Fabric-CozyTech")
ORIG_DIR = os.path.join(MC_DIR, "versions", "1.21.1-Fabric 0.16.14")
SNAPSHOT = os.path.join(bp.ST, "orig_1211_snapshot.json")
REAL_MRPACK = os.path.join(bp.DIST, bp.MRPACK_NAME)
REAL_SERVER_ZIP = os.path.join(bp.DIST, bp.SERVER_ZIP_NAME)
SERVER_CLEAN = os.path.join(bp.ST, "server_pkg_clean")


def read_text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def read_bytes(path):
    with open(path, "rb") as f:
        return f.read()


def read_text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def read_bytes(path):
    with open(path, "rb") as f:
        return f.read()


def file_hash(path, alg):
    h = hashlib.new(alg)
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


@unittest.skipUnless(os.path.isdir(IDIR) and os.path.isdir(ORIG_DIR), "本机实例目录不存在")
class TestPackIntegration(unittest.TestCase):
    def test_original_1211_dir_untouched(self):
        with open(SNAPSHOT, encoding="utf-8") as f:
            snap = json.load(f)
        cur = {}
        for dp, dn, fns in os.walk(ORIG_DIR):
            for fn in fns:
                if fn == ".DS_Store":
                    continue
                fp = os.path.join(dp, fn)
                try:
                    st = os.stat(fp)
                except OSError:
                    continue
                cur[os.path.relpath(fp, ORIG_DIR)] = [st.st_size, st.st_mtime_ns]
        added = sorted(set(cur) - set(snap))
        removed = sorted(set(snap) - set(cur))
        changed = sorted(k for k in set(snap) & set(cur) if snap[k] != cur[k])
        self.assertEqual(added, [])
        self.assertEqual(removed, [])
        self.assertEqual(changed, [])
        self.assertEqual(len(cur), len(snap))

    def test_instance_mods_match_manifest(self):
        with open(os.path.join(bp.ST, "client_mods_installed.json"), encoding="utf-8") as f:
            mods = json.load(f)
        expected = sorted(m["filename"] for m in mods if m["slug"] not in bp.EXCLUDED_MOD_SLUGS)
        actual = sorted(n for n in os.listdir(os.path.join(IDIR, "mods")) if n.endswith(".jar"))
        self.assertEqual(len(actual), 79)
        self.assertEqual(actual, expected)
        self.assertEqual(os.listdir(os.path.join(IDIR, "optional-mods")), ["ViaFabricPlus-4.4.15.jar"])
        self.assertFalse(os.path.exists(os.path.join(IDIR, "mods", "QuickBakcupMulti-Reforged-mc1.21.11-fabric-3.3.3.jar")))
        shaders = sorted(n for n in os.listdir(os.path.join(IDIR, "shaderpacks")) if not n.endswith(".txt"))  # 忽略光影运行时选项文件
        self.assertEqual(shaders, sorted(["ComplementaryReimagined_r5.10.1.zip", "MakeUp-UltraFast-9.6b.zip",
                                          bp.DEFAULT_SHADER]))
        rps = sorted(n for n in os.listdir(os.path.join(IDIR, "resourcepacks")) if n.endswith(".zip"))
        self.assertEqual(len(rps), 19)  # 8 启用（含本地生成的 Seamless Glass 覆盖包）+ 11 个 Z 前缀取消启用的本地包

    def test_mrpack_reconstructs_tested_instance(self):
        """模拟启动器安装：overrides 解压 + files 从本地已校验缓存复制，再与实测实例逐项比对。"""
        self.assertTrue(os.path.isfile(REAL_MRPACK))
        with tempfile.TemporaryDirectory() as td:
            inst = os.path.join(td, "installed")
            os.makedirs(inst)
            with zipfile.ZipFile(REAL_MRPACK) as z:
                index = json.loads(z.read("modrinth.index.json"))
                for n in z.namelist():
                    if n.startswith("overrides/") and not n.endswith("/"):
                        rel = n[len("overrides/"):]
                        self.assertFalse(bp.is_forbidden_path(rel), rel)
                        dst = os.path.join(inst, rel)
                        os.makedirs(os.path.dirname(dst), exist_ok=True)
                        with open(dst, "wb") as f:
                            f.write(z.read(n))
            # 用本地实例中已校验过的 CDN 文件“下载” files 条目
            for entry in index["files"]:
                rel = entry["path"]
                src = os.path.join(IDIR, rel)
                self.assertTrue(os.path.isfile(src), "实例缺少 CDN 文件: " + rel)
                self.assertEqual(os.path.getsize(src), entry["fileSize"], rel)
                self.assertEqual(file_hash(src, "sha1"), entry["hashes"]["sha1"], rel)
                self.assertEqual(file_hash(src, "sha512"), entry["hashes"]["sha512"], rel)
                dst = os.path.join(inst, rel)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                with open(src, "rb") as fi, open(dst, "wb") as fo:
                    while True:
                        b = fi.read(1 << 20)
                        if not b:
                            break
                        fo.write(b)

            # 1) 模组集合与实测实例完全一致
            inst_mods = sorted(n for n in os.listdir(os.path.join(inst, "mods")) if n.endswith(".jar"))
            idir_mods = sorted(n for n in os.listdir(os.path.join(IDIR, "mods")) if n.endswith(".jar"))
            self.assertEqual(len(inst_mods), 79)
            self.assertEqual(inst_mods, idir_mods)
            # 2) config：除 iris.properties 外与打包时的 overrides 快照逐字节一致（实例是活动目录，玩家游玩会改动其中配置）
            inst_cfg = os.path.join(inst, "config")
            snap_root = os.path.join(bp.ST, "pack_overrides")
            n_cfg = 0
            for dp, dn, fns in os.walk(inst_cfg):
                for fn in fns:
                    rel = os.path.relpath(os.path.join(dp, fn), inst)
                    if rel == os.path.join("config", "iris.properties"):
                        continue
                    with open(os.path.join(inst, rel), "rb") as a, open(os.path.join(snap_root, rel), "rb") as b:
                        self.assertEqual(a.read(), b.read(), rel)
                    self.assertTrue(os.path.isfile(os.path.join(IDIR, rel)), "实例缺少配置: " + rel)
                    n_cfg += 1
            self.assertGreater(n_cfg, 50)
            # 快照里的每个配置文件都必须进了 mrpack
            snap_files = [os.path.relpath(os.path.join(dp, fn), snap_root).replace(os.sep, "/")
                          for dp, dn, fns in os.walk(os.path.join(snap_root, "config")) for fn in fns]
            self.assertEqual(len(snap_files), n_cfg + 1)  # + iris.properties
            iris = read_text(os.path.join(inst_cfg, "iris.properties"))
            self.assertIn("shaderPack=" + bp.DEFAULT_SHADER, iris)
            self.assertIn("enableShaders=true", iris)
            # 3) options.txt / 投影 / 非 CDN 资源
            self.assertEqual(read_bytes(os.path.join(inst, "options.txt")), read_bytes(os.path.join(snap_root, "options.txt")))
            inst_sch = [os.path.relpath(os.path.join(dp, fn), inst) for dp, dn, fns in os.walk(os.path.join(inst, "schematics")) for fn in fns]
            idir_sch = [os.path.relpath(os.path.join(dp, fn), IDIR) for dp, dn, fns in os.walk(os.path.join(IDIR, "schematics")) for fn in fns]
            self.assertEqual(len(inst_sch), 340)
            self.assertEqual(len(idir_sch) - 1, len(inst_sch))  # 实例里多一个被过滤的 session.lock
            self.assertFalse(any("session.lock" in p or ".DS_Store" in p for p in inst_sch))
            zh = os.path.join("resourcepacks", "Sodium(钠)模组汉化包8.zip")
            self.assertEqual(file_hash(os.path.join(inst, zh), "sha256"), file_hash(os.path.join(IDIR, zh), "sha256"))
            # 4) 不应出现任何隐私/运行时文件
            all_rel = [os.path.relpath(os.path.join(dp, fn), inst) for dp, dn, fns in os.walk(inst) for fn in fns]
            for rel in all_rel:
                self.assertFalse(bp.is_forbidden_path(rel), rel)
            for bad in ("saves", "logs", "replay_recordings", "_IAS_ACCOUNTS_DO_NOT_SEND_TO_ANYONE",
                        "servers.dat", "usercache.json", "config/sodium-fingerprint.json",
                        "config/xaero/waypoints", "config/xaeropatreon.txt"):
                self.assertFalse(os.path.exists(os.path.join(inst, bad)), bad)
            for rel in bp.XAERO_CONFIG_INCLUDE:
                self.assertTrue(os.path.isfile(os.path.join(inst, rel)), rel)
            self.assertTrue(os.path.isfile(os.path.join(inst, "config/xaerohud.txt")))

    def test_build_report_matches_dist(self):
        rep = json.loads(read_text(os.path.join(bp.DIST, "build_report.json")))
        for key, fn in (("mrpack", REAL_MRPACK), ("server_zip", REAL_SERVER_ZIP)):
            self.assertEqual(rep[key]["bytes"], os.path.getsize(fn))
            self.assertEqual(rep[key]["sha256"], file_hash(fn, "sha256"))
        self.assertEqual(rep["mrpack"]["mods_total"], 79)
        self.assertEqual(rep["server_zip"]["mods"], 28)

    def test_rebuild_is_deterministic(self):
        """用当前 staging 重新生成到临时目录，应与 dist 产物逐字节一致（构建可复现）。"""
        with open(os.path.join(bp.DIST, "build_report.json"), encoding="utf-8") as f:
            rep = json.load(f)
        mods, resources = bp.load_manifests()
        files, overrides, _ = bp.build_file_entries(mods, resources, IDIR, bp.server_mod_filenames())
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "rebuilt.mrpack")
            bp.write_mrpack(p, bp.build_index(files), os.path.join(bp.ST, "pack_overrides"))
            self.assertEqual(file_hash(p, "sha256"), rep["mrpack"]["sha256"])
            s = os.path.join(td, "rebuilt-server.zip")
            bp.write_server_zip(SERVER_CLEAN, s)
            self.assertEqual(file_hash(s, "sha256"), rep["server_zip"]["sha256"])

    def test_server_and_client_shared_configs_consistent(self):
        pairs = ["config/ftbultimine-server.json5", "config/taxfreelevels.json", "config/grindenchantments/server.json"]
        for rel in pairs:
            with open(os.path.join(IDIR, rel), "rb") as a, open(os.path.join(SERVER_CLEAN, rel), "rb") as b:
                self.assertEqual(a.read(), b.read(), rel)
        # MineConf：字段集合不同（客户端会补全 keyOptions），但关键值必须一致
        c = json.loads(read_text(os.path.join(IDIR, "MineConf", "NoExpensive.json")))
        s = json.loads(read_text(os.path.join(SERVER_CLEAN, "MineConf", "NoExpensive.json")))
        self.assertEqual(c["max_leve"]["value"], 39)
        self.assertEqual(s["max_leve"]["value"], 39)
        self.assertEqual(c["compatibility"]["value"], s["compatibility"]["value"])
        self.assertGreaterEqual(len(c["compatibility"]["value"]), 11)
        # Carpet 默认规则
        sc = read_text(os.path.join(SERVER_CLEAN, "config", "carpet", "default_carpet.conf"))
        cc = read_text(os.path.join(IDIR, "config", "carpet", "default_carpet.conf"))
        for conf in (sc, cc):
            self.assertIn("fakePlayerResident true", conf)
            self.assertIn("language zh_cn", conf)
        self.assertIn("openFakePlayerInventory true", cc)
        # 服务端属性与启动脚本
        props = read_text(os.path.join(SERVER_CLEAN, "server.properties"))
        for line in ("online-mode=true", "enforce-secure-profile=false", "server-port=25599"):
            self.assertIn(line, props)
        sh = read_text(os.path.join(SERVER_CLEAN, "start-server.sh"))
        self.assertIn("authlib-injector.jar=https://littleskin.cn/api/yggdrasil/", sh)
        self.assertIn("KnotServer", sh)
        # 服务端 25 个模组与客户端同名模组版本一致（同名文件哈希一致）
        smods = [n for n in os.listdir(os.path.join(SERVER_CLEAN, "mods")) if n.endswith(".jar")]
        self.assertEqual(len(smods), 28)
        for n in smods:
            cpath = os.path.join(IDIR, "mods", n)
            if os.path.isfile(cpath):
                self.assertEqual(file_hash(os.path.join(SERVER_CLEAN, "mods", n), "sha256"), file_hash(cpath, "sha256"), n)

    def test_server_zip_matches_clean_template_plus_extras(self):
        with zipfile.ZipFile(REAL_SERVER_ZIP) as z:
            names = set(z.namelist())
            for extra in ("backup.py", "backup.sh", "README-SERVER.txt"):
                self.assertIn(extra, names)
            # 模板里的所有文件都在 zip 中且内容一致
            for dp, dn, fns in os.walk(SERVER_CLEAN):
                dn[:] = [d for d in dn if d not in ("logs", "world", "backups", "crash-reports")]
                for fn in fns:
                    if fn in (".DS_Store", "session.lock", "usercache.json"):
                        continue
                    rel = os.path.relpath(os.path.join(dp, fn), SERVER_CLEAN).replace(os.sep, "/")
                    self.assertIn(rel, names, rel)
                    with open(os.path.join(dp, fn), "rb") as f:
                        self.assertEqual(f.read(), z.read(rel), rel)
            # 可执行位保留
            for script in ("start-server.sh", "start-server.command", "backup.sh", "backup.py"):
                info = z.getinfo(script)
                self.assertTrue((info.external_attr >> 16) & 0o111, script)


if __name__ == "__main__":
    unittest.main()
