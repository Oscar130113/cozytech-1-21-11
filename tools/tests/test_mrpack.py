import copy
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

REAL_MRPACK = os.path.join(bp.DIST, bp.MRPACK_NAME)
REAL_SERVER_ZIP = os.path.join(bp.DIST, bp.SERVER_ZIP_NAME)


def write(path, content):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    mode = "wb" if isinstance(content, bytes) else "w"
    with open(path, mode) as f:
        f.write(content)


def sha1_bytes(b):
    return hashlib.sha1(b).hexdigest()


def sha512_bytes(b):
    return hashlib.sha512(b).hexdigest()


def rewrite_zip(src, dst, mutate):
    """读出 zip 所有条目交给 mutate(dict[name]=bytes) 修改后写出（保持 overrides/ 前缀）。"""
    with zipfile.ZipFile(src) as z:
        entries = {n: z.read(n) for n in z.namelist()}
    mutate(entries)
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as z:
        for n in sorted(entries):
            bp._zip_write(z, n, data=entries[n])


def make_overrides(root):
    write(os.path.join(root, "config", "iris.properties"), bp.DEFAULT_IRIS_PROPS)
    write(os.path.join(root, "config", "carpet", "default_carpet.conf"),
          "language zh_cn\nfakePlayerResident true\nopenFakePlayerInventory true\n")
    write(os.path.join(root, "config", "replaymod.json"), json.dumps({
        "recording": {"recordSingleplayer": True, "recordServer": False, "autoStartRecording": True}}))
    write(os.path.join(root, "config", "ftbultimine-server.json5"), "{}\n")
    write(os.path.join(root, "options.txt"),
          "lang:zh_cn\nresourcePacks:[" + ",".join('"%s"' % p for p in bp.EXPECTED_RESOURCE_PACKS) + "]\n")
    write(os.path.join(root, "mods", "ftb-library-fabric-2111.1.1.jar"), b"ftb-library")
    write(os.path.join(root, "mods", "ftb-ultimine-fabric-2111.1.1.jar"), b"ftb-ultimine")
    for fn in ("notenoughanimations-fabric-1.12.8-mc1.21.11.jar",
               "waveycapes-fabric-1.11.4-mc1.21.11.jar",
               "skinlayers3d-fabric-1.12.0-mc1.21.11.jar",
               "fwa+1.21.11-1.3.15.jar",
               "XaeroPlus-2.37.4+fabric-1.21.11-WM1.47.2-MM26.6.2.jar",
               "xaeros-playerposition-fabric-1.3.0-1.21.11.jar",
               "SmoothPlayerAnimations_Fabric_1.21.11_2.1.0.jar"):
        write(os.path.join(root, "mods", fn), b"anim-map-mod")
    for rel in bp.XAERO_CONFIG_INCLUDE:
        write(os.path.join(root, rel),
              "display_minimap = true\ndisplay_radar = true\n" if rel.endswith("minimap/profiles/default.cfg") else "# default\n")
    write(os.path.join(root, "optional-mods", "ViaFabricPlus-4.4.15.jar"), b"via")
    write(os.path.join(root, "optional-mods", "README.txt"), "optional\n")
    write(os.path.join(root, "backup.py"), "# backup\n")
    write(os.path.join(root, "README-CozyTech.txt"), "readme\n")
    # 无缝玻璃覆盖包：原版 cube_all 玻璃模型 + 玻璃板模板
    sg = os.path.join(root, "resourcepacks", "Seamless Glass.zip")
    os.makedirs(os.path.dirname(sg), exist_ok=True)
    with zipfile.ZipFile(sg, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("pack.mcmeta", '{"pack":{"pack_format":75,"min_format":[69,0],"max_format":[104,114514]}}')
        zf.writestr("assets/minecraft/models/block/glass.json",
                    '{"parent":"minecraft:block/cube_all","textures":{"all":"minecraft:block/glass"}}')
        zf.writestr("assets/minecraft/models/block/template_glass_pane_side.json", "{}")


def make_index():
    return {
        "formatVersion": 1,
        "game": "minecraft",
        "versionId": bp.PACK_VERSION,
        "name": bp.PACK_NAME,
        "summary": "demo",
        "files": [{
            "path": "mods/demo-mod-1.0.jar",
            "hashes": {"sha1": "a" * 40, "sha512": "b" * 128},
            "env": {"client": "required", "server": "unsupported"},
            "downloads": ["https://cdn.modrinth.com/data/xxxx/versions/yyyy/demo-mod-1.0.jar"],
            "fileSize": 1234,
        }],
        "dependencies": {"minecraft": bp.MC_VERSION, "fabric-loader": bp.LOADER_VERSION},
    }


class MrpackFixture(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = self._td.name
        self.ov = os.path.join(self.tmp, "ov")
        make_overrides(self.ov)
        self.pack = os.path.join(self.tmp, "valid.mrpack")
        bp.write_mrpack(self.pack, make_index(), self.ov)

    def tearDown(self):
        self._td.cleanup()

    def tampered(self, mutate_entries=None, mutate_index=None):
        dst = os.path.join(self.tmp, "tampered_%d.mrpack" % (len(os.listdir(self.tmp))))
        index = make_index()
        if mutate_index:
            mutate_index(index)
        bp.write_mrpack(dst, index, self.ov)
        if mutate_entries:
            rewrite_zip(dst, dst + ".x", mutate_entries)
            os.replace(dst + ".x", dst)
        return bp.validate_mrpack(dst, expect_mods=None)

    def assertError(self, report, needle):
        self.assertTrue(report["errors"], "预期校验失败但通过了")
        self.assertTrue(any(needle in e for e in report["errors"]),
                        "未找到错误 %r，实际: %s" % (needle, report["errors"]))


class TestSyntheticPack(MrpackFixture):
    def test_valid_synthetic_pack_passes(self):
        rep = bp.validate_mrpack(self.pack, expect_mods=None)
        self.assertEqual(rep["errors"], [])
        self.assertEqual(rep["file_count"], 1)
        self.assertEqual(rep["mod_count"], 10)  # 1 CDN + 2 FTB overrides + 7 动作/地图模组

    def test_expected_mod_count_mismatch(self):
        rep = bp.validate_mrpack(self.pack, expect_mods=63)
        self.assertError(rep, "模组数量应为 63")

    def test_format_version_must_be_1(self):
        rep = self.tampered(mutate_index=lambda i: i.update(formatVersion=2))
        self.assertError(rep, "formatVersion")

    def test_game_and_dependencies(self):
        rep = self.tampered(mutate_index=lambda i: i["dependencies"].update(minecraft="1.21.1"))
        self.assertError(rep, "dependencies.minecraft")
        rep = self.tampered(mutate_index=lambda i: i["dependencies"].pop("fabric-loader"))
        self.assertError(rep, "dependencies.fabric-loader")
        rep = self.tampered(mutate_index=lambda i: i.update(game="minecraft-java"))
        self.assertError(rep, "game 必须为 minecraft")

    def test_duplicate_file_path(self):
        def dup(i):
            i["files"].append(copy.deepcopy(i["files"][0]))
        self.assertError(self.tampered(mutate_index=dup), "重复")

    def test_bad_hashes(self):
        self.assertError(self.tampered(mutate_index=lambda i: i["files"][0]["hashes"].update(sha1="xyz")), "sha1")
        self.assertError(self.tampered(mutate_index=lambda i: i["files"][0]["hashes"].update(sha512="a" * 40)), "sha512")
        self.assertError(self.tampered(mutate_index=lambda i: i["files"][0].pop("hashes")), "sha1")

    def test_downloads_must_be_https(self):
        self.assertError(self.tampered(mutate_index=lambda i: i["files"][0].update(downloads=["http://cdn.example/x.jar"])), "https")
        self.assertError(self.tampered(mutate_index=lambda i: i["files"][0].update(downloads=[])), "downloads")

    def test_filesize_must_be_positive(self):
        self.assertError(self.tampered(mutate_index=lambda i: i["files"][0].update(fileSize=0)), "fileSize")

    def test_env_validation(self):
        self.assertError(self.tampered(mutate_index=lambda i: i["files"][0]["env"].update(client="optional")), "env.client")
        self.assertError(self.tampered(mutate_index=lambda i: i["files"][0]["env"].update(server="maybe")), "env 非法")
        self.assertError(self.tampered(mutate_index=lambda i: i["files"][0].pop("env")), "env 非法")

    def test_path_outside_allowed_dirs_rejected(self):
        def bad(i):
            i["files"][0]["path"] = "saves/World/level.dat"
        self.assertError(self.tampered(mutate_index=bad), "不在允许的目录")

    def test_traversal_path_rejected(self):
        def bad(i):
            i["files"][0]["path"] = "mods/../../evil.jar"
        self.assertError(self.tampered(mutate_index=bad), "path 非法")

    def test_overrides_collision_with_files(self):
        def collide(i):
            i["files"][0]["path"] = "config/iris.properties"
        self.assertError(self.tampered(mutate_index=collide), "冲突")

    def test_forbidden_override_files(self):
        for rel in ("servers.dat", "_IAS_ACCOUNTS_DO_NOT_SEND_TO_ANYONE/accounts.json",
                    "schematics/x/session.lock", "logs/latest.log", "saves/w/level.dat",
                    "usercache.json", "hmclversion.cfg", "CustomSkinLoader/cache.json",
                    "schematics/a.tmp", ".DS_Store"):
            rep = self.tampered(mutate_entries=lambda e, rel=rel: e.update({"overrides/" + rel: b"x"}))
            self.assertError(rep, "禁止")

    def test_private_marker_in_text_override_detected(self):
        rep = self.tampered(mutate_entries=lambda e: e.update({
            "overrides/config/litematica.json": b'{"customSchematicBaseDirectory": "C:\\\\Users\\\\WinAdmin\\\\Desktop"}'}))
        self.assertError(rep, "标记")
        rep = self.tampered(mutate_entries=lambda e: e.update({"overrides/README-CozyTech.txt": b"by localuser"}))
        self.assertError(rep, "标记")
        rep = self.tampered(mutate_entries=lambda e: e.update({"overrides/config/x.json": b'{"p":"/home/someone/x"}'}))
        self.assertError(rep, "标记")

    def test_private_marker_ignored_for_binary_files(self):
        # 二进制 jar 里即便恰好出现标记字节也不应误报（只扫文本扩展名）
        rep = self.tampered(mutate_entries=lambda e: e.update({"overrides/mods/extra.jar": b"localuser /home/x"}))
        self.assertEqual(rep["errors"], [])

    def test_missing_required_override(self):
        rep = self.tampered(mutate_entries=lambda e: e.pop("overrides/README-CozyTech.txt"))
        self.assertError(rep, "README-CozyTech.txt")
        rep = self.tampered(mutate_entries=lambda e: e.pop("overrides/optional-mods/README.txt"))
        self.assertError(rep, "optional-mods/README.txt")

    def test_default_shader_required(self):
        def bad(e):
            e["overrides/config/iris.properties"] = b"enableShaders=true\nshaderPack=MakeUp-UltraFast-9.6b.zip\n"
        self.assertError(self.tampered(mutate_entries=bad), "默认光影")
        def off(e):
            e["overrides/config/iris.properties"] = bp.DEFAULT_IRIS_PROPS.replace("enableShaders=true", "enableShaders=false").encode()
        self.assertError(self.tampered(mutate_entries=off), "未开启光影")

    def test_replaymod_defaults_required(self):
        def bad(e):
            e["overrides/config/replaymod.json"] = json.dumps({
                "recording": {"recordSingleplayer": True, "recordServer": True, "autoStartRecording": True}}).encode()
        self.assertError(self.tampered(mutate_entries=bad), "recordServer")
        def bad2(e):
            e["overrides/config/replaymod.json"] = json.dumps({
                "recording": {"recordSingleplayer": False, "recordServer": False, "autoStartRecording": True}}).encode()
        self.assertError(self.tampered(mutate_entries=bad2), "recordSingleplayer")

    def test_carpet_defaults_required(self):
        def bad(e):
            e["overrides/config/carpet/default_carpet.conf"] = b"language zh_cn\n"
        self.assertError(self.tampered(mutate_entries=bad), "fakePlayerResident")

    def test_resource_pack_order_in_options_required(self):
        def bad(e):
            e["overrides/options.txt"] = b"lang:zh_cn\nresourcePacks:[\"vanilla\"]\n"
        self.assertError(self.tampered(mutate_entries=bad), "未启用材质")

    def test_corrupted_zip_detected(self):
        bad = os.path.join(self.tmp, "bad.mrpack")
        with open(self.pack, "rb") as f:
            data = bytearray(f.read())
        # 精确定位第一个条目（modrinth.index.json）的压缩数据并翻转一个字节，保证确定性损坏
        import struct
        assert data[:4] == b"PK\x03\x04"
        name_len, extra_len = struct.unpack("<HH", data[26:30])
        data_off = 30 + name_len + extra_len + 8
        data[data_off] ^= 0xFF
        with open(bad, "wb") as f:
            f.write(data)
        rep = bp.validate_mrpack(bad, expect_mods=None)
        self.assertTrue(rep["errors"])
        self.assertTrue(any(("zip" in e or "CRC" in e or "解析失败" in e or "损坏" in e) for e in rep["errors"]), rep["errors"])

    def test_not_a_zip(self):
        p = os.path.join(self.tmp, "x.mrpack")
        write(p, "not a zip")
        self.assertTrue(bp.validate_mrpack(p)["errors"])

    def test_write_mrpack_is_deterministic(self):
        p2 = os.path.join(self.tmp, "again.mrpack")
        bp.write_mrpack(p2, make_index(), self.ov)
        with open(self.pack, "rb") as a, open(p2, "rb") as b:
            self.assertEqual(a.read(), b.read())


class TestRuleHelpers(unittest.TestCase):
    def test_is_forbidden_path(self):
        for bad in ("saves/w/level.dat", "logs/latest.log", "replay_recordings/a.mcpr",
                    "_IAS_ACCOUNTS_DO_NOT_SEND_TO_ANYONE/acc.json", "_IAS_ACCOUNTS/x",
                    "servers.dat", "usercache.json", "hmclversion.cfg", "natives/lwjgl.dylib",
                    ".fabric/remapped.jar", ".replay_cache/x", "CustomSkinLoader/c.json",
                    "XaeroWaypoints_BACKUP240807/a", "syncmatics/a", "quickPlay/a",
                    "schematics/sub/session.lock", "config/a.tmp", "downloads/log.json",
                    "backups/CozyTech-backup.zip", "eula.txt", "saves\\w\\session.lock"):
            self.assertTrue(bp.is_forbidden_path(bad), bad)
        for ok in ("config/iris.properties", "mods/sodium.jar", "shaderpacks/x.zip",
                   "resourcepacks/CozyUI+.zip", "options.txt", "optional-mods/README.txt",
                   "schematics/farm.litematic", "README-CozyTech.txt", "backup.py",
                   "config/ftbultimine-server.json5"):
            self.assertFalse(bp.is_forbidden_path(ok), ok)

    def test_is_forbidden_server_path(self):
        for bad in ("world/level.dat", "world/session.lock", "logs/latest.log", "backups/a.zip",
                    "usercache.json", "crash-reports/a.txt", "_IAS_ACCOUNTS/x", ".DS_Store"):
            self.assertTrue(bp.is_forbidden_server_path(bad), bad)
        for ok in ("libraries/a/b.jar", "eula.txt", "server.properties", "mods/x.jar",
                   "config/ftbultimine-server.json5", "MineConf/NoExpensive.json", "start-server.sh"):
            self.assertFalse(bp.is_forbidden_server_path(ok), ok)

    def test_config_include_rules(self):
        for keep in ("config/iris.properties", "config/carpet/default_carpet.conf", "config/replaymod.json",
                     "config/litematica.json", "config/minihud.json", "config/tweakeroo.json",
                     "config/ftbultimine-server.json5", "config/jei/blacklist.json", "config/ias.json",
                     "config/grindenchantments/server.json", "config/inventoryprofilesnext/inventoryprofiles.json",
                     "config/inventoryprofilesnext/integrationHints/exampleIntegrationHints.json",
                     "config/xaero/minimap/common.cfg", "config/xaero/minimap/profiles/default.cfg",
                     "config/xaero/world-map/profiles/default.cfg", "config/xaerohud.txt"):
            self.assertTrue(bp.config_include(keep), keep)
        for skip in ("config/spark/tmp/a.json", "config/spark/tmp-client/b.json", "config/litematica/litematica_CozyTestWorld.json",
                     "config/minihud/CozyTestWorld.json", "config/syncmatica/config.json",
                     "config/jei/server/world/default/jei-server.ini", "config/fabric/indigo-renderer.properties",
                     "config/xaero/waypoints/新的世界/preferences.cfg",
                     "config/xaero/minimap/profiles/新的世界.cfg", "config/viafabricplus/x.json",
                     "config/euphoria_patcher/settings.toml", "config/euphoria_patcher/.data.json",
                     "config/sodium-fingerprint.json", "config/iris-excluded.json",
                     "config/xaeropatreon.txt",
                     "config/inventoryprofilesnext/CozyTestWorld/villager-trading-config-v2.json",
                     "config/inventoryprofilesnext/新的世界/villager-trading-config-v2.json",
                     "config/threadtweak.json"):
            self.assertFalse(bp.config_include(skip), skip)

    def test_scan_private_markers(self):
        self.assertEqual(bp.scan_private_markers("config/a.json", b'{"x":"C:\\\\Users\\\\WinAdmin\\\\x"}'), ["WinAdmin"])
        self.assertEqual(bp.scan_private_markers("config/a.json", b'{"x":"/home/bob/x"}'), ["/home/"])
        self.assertEqual(bp.scan_private_markers("README.txt", "by localuser".encode()), ["localuser"])
        self.assertEqual(bp.scan_private_markers("config/a.json", b'{"x": 1}'), [])
        # 非文本扩展名跳过
        self.assertEqual(bp.scan_private_markers("mods/a.jar", b"localuser /home/ C:\\home\\WinAdmin"), [])
        self.assertEqual(bp.scan_private_markers("resourcepacks/a.zip", b"localuser"), [])


class TestFileEntryRules(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.inst = os.path.join(self._td.name, "inst")
        for folder in ("mods", "shaderpacks", "resourcepacks"):
            os.makedirs(os.path.join(self.inst, folder))

    def tearDown(self):
        self._td.cleanup()

    def _put(self, folder, fn, content=b"data"):
        p = os.path.join(self.inst, folder, fn)
        with open(p, "wb") as f:
            f.write(content)
        return p

    def _mod(self, slug, fn, content=b"mod", from_modrinth=True):
        self._put("mods", fn, content)
        if not from_modrinth:
            return {"slug": slug, "filename": fn, "from_modrinth": False}
        return {"slug": slug, "filename": fn, "from_modrinth": True, "file_meta": {
            "filename": fn, "size": len(content), "url": "https://cdn.modrinth.com/data/x/versions/y/" + fn,
            "hashes": {"sha1": sha1_bytes(content), "sha512": sha512_bytes(content)}}}

    def _res(self, folder, fn, content=b"res", with_meta=True, key=None):
        self._put(folder, fn, content)
        info = {"folder": folder, "path": os.path.join(self.inst, folder, fn)}
        if with_meta:
            info["file"] = {"filename": fn, "size": len(content), "url": "https://cdn.modrinth.com/data/x/versions/y/" + fn,
                            "hashes": {"sha1": sha1_bytes(content), "sha512": sha512_bytes(content)}}
        return (key or fn), info

    def test_cdn_vs_override_and_env_mapping(self):
        mods = [
            self._mod("carpet", "carpet.jar", b"carpet"),
            self._mod("sodium", "sodium.jar", b"sodium"),
            self._mod("viafabricplus", "via.jar", b"via"),
            self._mod("quickbackupmulti", "qbm.jar", b"qbm"),
            self._mod("ftb-library", "ftb-library.jar", b"ftb", from_modrinth=False),
        ]
        r1, i1 = self._res("shaderpacks", "comp.zip", b"comp", key="complementary-reimagined")
        r2, i2 = self._res("shaderpacks", "rethink.zip", b"rethink", key="rethinking-voxels")
        r3, i3 = self._res("resourcepacks", "zh.zip", b"zh", key="sodium-zh")
        r4, i4 = self._res("resourcepacks", "noMeta.zip", b"nometa", with_meta=False, key="cozyui")
        resources = {r1: i1, r2: i2, r3: i3, r4: i4}
        server_mods = {"carpet.jar"}

        files, overrides, stats = bp.build_file_entries(mods, resources, self.inst, server_mods)
        by_path = {f["path"]: f for f in files}
        self.assertEqual(sorted(by_path), ["mods/carpet.jar", "mods/sodium.jar", "resourcepacks/zh.zip", "shaderpacks/comp.zip"])
        # 服务端需要的模组 server=required，纯客户端模组 unsupported
        self.assertEqual(by_path["mods/carpet.jar"]["env"], {"client": "required", "server": "required"})
        self.assertEqual(by_path["mods/sodium.jar"]["env"], {"client": "required", "server": "unsupported"})
        # 非模组资源仅客户端
        self.assertEqual(by_path["shaderpacks/comp.zip"]["env"], {"client": "required", "server": "unsupported"})
        self.assertEqual(by_path["mods/carpet.jar"]["hashes"]["sha1"], sha1_bytes(b"carpet"))
        self.assertEqual(by_path["mods/carpet.jar"]["fileSize"], 6)
        self.assertEqual(by_path["mods/carpet.jar"]["downloads"], ["https://cdn.modrinth.com/data/x/versions/y/carpet.jar"])
        # 被排除/需进 overrides 的条目
        self.assertEqual(stats, {"mods_cdn": 2, "mods_override": 1, "mods_skipped": 2,
                                 "res_cdn": 2, "res_override": 1, "res_skipped": 1})
        ov = {(f[0], f[1]): f[3] for f in overrides}
        self.assertEqual(ov, {("mods", "ftb-library.jar"): "non-modrinth",
                              ("resourcepacks", "noMeta.zip"): "non-modrinth"})
        self.assertEqual([f["path"] for f in files], sorted(f["path"] for f in files))

    def test_local_hash_mismatch_goes_to_overrides(self):
        content_local = b"patched-local-content"
        _, info = self._res("resourcepacks", "zh.zip", content_local, key="sodium-zh")
        # 清单里是 CDN 原版的哈希，与本地修过的文件不同
        info["file"]["hashes"] = {"sha1": sha1_bytes(b"original-cdn"), "sha512": sha512_bytes(b"original-cdn")}
        files, overrides, stats = bp.build_file_entries([], {"sodium-zh": info}, self.inst, set())
        self.assertEqual(files, [])
        self.assertEqual(stats["res_override"], 1)
        self.assertEqual(overrides[0][0], "resourcepacks")
        self.assertEqual(overrides[0][3], "local-hash-mismatch")

    def test_missing_local_mod_raises(self):
        mod = {"slug": "carpet", "filename": "carpet.jar", "from_modrinth": True, "file_meta": {
            "filename": "carpet.jar", "size": 1, "url": "https://x/y.jar",
            "hashes": {"sha1": "a" * 40, "sha512": "b" * 128}}}
        with self.assertRaises(bp.PackValidationError):
            bp.build_file_entries([mod], {}, self.inst, set())

    def test_missing_local_non_modrinth_raises(self):
        mod = {"slug": "ftb", "filename": "missing.jar", "from_modrinth": False}
        with self.assertRaises(bp.PackValidationError):
            bp.build_file_entries([mod], {}, self.inst, set())

    def test_build_index_metadata(self):
        idx = bp.build_index([])
        self.assertEqual(idx["formatVersion"], 1)
        self.assertEqual(idx["game"], "minecraft")
        self.assertEqual(idx["dependencies"], {"minecraft": "1.21.11", "fabric-loader": "0.20.1"})
        self.assertEqual(idx["versionId"], bp.PACK_VERSION)
        self.assertEqual(idx["name"], bp.PACK_NAME)


@unittest.skipUnless(os.path.isfile(REAL_MRPACK), "dist 产物尚未构建")
class TestRealDistArtifacts(unittest.TestCase):
    def test_real_mrpack_valid(self):
        rep = bp.validate_mrpack(REAL_MRPACK)
        self.assertEqual(rep["errors"], [])
        self.assertEqual(rep["mod_count"], 80)
        self.assertEqual(rep["file_count"], 84)
        idx = rep["index"]
        self.assertEqual(idx["dependencies"], {"minecraft": "1.21.11", "fabric-loader": "0.20.1"})
        mods = [f for f in idx["files"] if f["path"].startswith("mods/")]
        res = [f for f in idx["files"] if not f["path"].startswith("mods/")]
        self.assertEqual(len(mods), 78)
        self.assertEqual(len(res), 6)  # 2 光影 + 4 材质（3D Default / Dimensionalized / FA+Player / Emissive Glowing Ores；Better Beds 与 2 个汉化因本地修正走 overrides）
        self.assertTrue(all(f["env"] == {"client": "required", "server": "unsupported"} for f in res))
        self.assertTrue(any(f["env"]["server"] == "required" for f in mods))
        self.assertTrue(any(f["env"]["server"] == "unsupported" for f in mods))
        with zipfile.ZipFile(REAL_MRPACK) as z:
            names = z.namelist()
            self.assertIn("overrides/config/iris.properties", names)
            self.assertIn("overrides/mods/ftb-library-fabric-2111.1.1.jar", names)
            self.assertIn("overrides/mods/ftb-ultimine-fabric-2111.1.1.jar", names)
            self.assertIn("overrides/resourcepacks/Sodium(钠)模组汉化包8.zip", names)
            self.assertIn("overrides/resourcepacks/Xaero-Maps-zh_CN-26.6.3+1.47.4.zip", names)
            self.assertIn("overrides/resourcepacks/Seamless Glass.zip", names)
            self.assertIn("overrides/resourcepacks/§lBetter Beds.zip", names)
            import io
            with zipfile.ZipFile(REAL_MRPACK) as z2:
                _zh_zip = zipfile.ZipFile(io.BytesIO(z2.read("overrides/resourcepacks/Xaero-Maps-zh_CN-26.6.3+1.47.4.zip")))
                _zh = json.loads(_zh_zip.read("assets/xaerominimap/lang/zh_cn.json"))
            self.assertIn("/", _zh["gui.xaero_disable_enable"],
                          "Xaero 汉化按钮键必须保留 / 分隔符，否则 GuiWaypoints.updateButtons 崩溃")
            self.assertIn("overrides/optional-mods/ViaFabricPlus-4.4.15.jar", names)
            _opts = z.read("overrides/options.txt").decode("utf-8", "replace")
            _rp = json.loads(next(l for l in _opts.splitlines() if l.startswith("resourcePacks:")).split(":", 1)[1])
            self.assertIn("file/Seamless Glass.zip", _rp)
            self.assertGreater(_rp.index("file/Seamless Glass.zip"), _rp.index("file/3D Default 1.21.2+ v1.16.1.zip"),
                               "Seamless Glass 必须在 3D Default 之上才能覆盖其 3D 玻璃模型")
            self.assertIn("overrides/config/xaero/minimap/profiles/default.cfg", names)
            self.assertFalse(any("waypoints" in n.lower() for n in names))
            self.assertFalse(any("rethinking" in n for n in names))
            self.assertFalse(any("Nostalgia" in n for n in names))
            self.assertFalse(any("Nostalgia" in n for n in names))
            self.assertFalse(any("quickbackup" in n.lower() for n in names))
            self.assertFalse(any("viafabricplus" in n.lower() and n.startswith("overrides/mods/") for n in names))
            for bad in ("overrides/saves/", "overrides/logs/", "overrides/_IAS_ACCOUNTS", "overrides/servers.dat",
                        "overrides/replay_recordings/", "overrides/usercache.json", "overrides/CustomSkinLoader/",
                        "overrides/config/sodium-fingerprint.json", "overrides/config/litematica/"):
                self.assertFalse(any(n.startswith(bad) for n in names), bad)

    def test_real_mrpack_has_all_mods(self):
        with zipfile.ZipFile(REAL_MRPACK) as z:
            idx = json.loads(z.read("modrinth.index.json"))
            cdn_mods = {f["path"].split("/", 1)[1] for f in idx["files"] if f["path"].startswith("mods/")}
            ov_mods = {n.split("/", 2)[2] for n in z.namelist() if n.startswith("overrides/mods/") and n.endswith(".jar")}
        self.assertEqual(len(cdn_mods), 78)
        self.assertEqual(ov_mods, {"ftb-library-fabric-2111.1.1.jar", "ftb-ultimine-fabric-2111.1.1.jar"})
        self.assertEqual(len(cdn_mods | ov_mods), 80)

    def test_real_mrpack_expect_mods_mismatch_caught(self):
        rep = bp.validate_mrpack(REAL_MRPACK, expect_mods=62)
        self.assertTrue(any("模组数量应为 62" in e for e in rep["errors"]))

    def test_real_server_zip_valid(self):
        rep = bp.validate_server_zip(REAL_SERVER_ZIP)
        self.assertEqual(rep["errors"], [])
        self.assertEqual(rep["mod_count"], 28)

    def test_server_zip_tamper_detection(self):
        def run(mutate):
            dst = os.path.join(tempfile.mkdtemp(), "s.zip")
            rewrite_zip(REAL_SERVER_ZIP, dst, mutate)
            return bp.validate_server_zip(dst)
        self.assertTrue(any("禁止" in e for e in run(lambda e: e.update({"world/level.dat": b"x"}))["errors"]))
        self.assertTrue(any("禁止" in e for e in run(lambda e: e.update({"logs/latest.log": b"x"}))["errors"]))
        self.assertTrue(any("eula=false" in e for e in run(lambda e: e.update({"eula.txt": b"eula=true\n"}))["errors"]))
        self.assertTrue(any("online-mode=true" in e for e in run(lambda e: e.update({"server.properties": b"online-mode=false\n"}))["errors"]))
        self.assertTrue(any("README-SERVER.txt" in e for e in run(lambda e: e.pop("README-SERVER.txt"))["errors"]))
        self.assertTrue(any("隐私" in e for e in run(lambda e: e.update({"README-SERVER.txt": b"/home/someone/game"}))["errors"]))


if __name__ == "__main__":
    unittest.main()
