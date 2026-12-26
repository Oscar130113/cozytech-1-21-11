import gzip
import io
import json
import os
import struct
import sys
import tempfile
import unittest
import zipfile

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

import build_instance as bi  # noqa: E402
import launch_helper as lh  # noqa: E402
import resolve  # noqa: E402


class TestVersionParsing(unittest.TestCase):
    def test_norm_ver_basic(self):
        self.assertEqual(resolve.norm_ver("1.21.11"), (1, 21, 11))
        self.assertEqual(resolve.norm_ver("v1.21.11-"), (1, 21, 11))
        self.assertEqual(resolve.norm_ver("0.9"), (0, 9, 0))
        self.assertEqual(resolve.norm_ver(""), (0, 0, 0))

    def test_cmp_ver(self):
        self.assertEqual(resolve.cmp_ver("1.21.11", "1.21.11"), 0)
        self.assertEqual(resolve.cmp_ver("1.21.11", "1.21.9"), 1)  # 数字比较而非字典序
        self.assertEqual(resolve.cmp_ver("1.21.9", "1.21.11"), -1)
        self.assertEqual(resolve.cmp_ver("0.20.1", "0.20.1"), 0)
        # 已知语义：无数字前缀的后缀（如 -rc1）记为 0 段，与正式版视为相同
        self.assertEqual(resolve.cmp_ver("1.21.11-rc1", "1.21.11"), 0)
        self.assertEqual(resolve.cmp_ver("4.1.0+1.21.11-pre2", "4.1.0"), 1)

    def test_exact_pin(self):
        # "=x.y.z" 精确匹配，不能把 1.21.110 或 1.21.11-rc1 当成 1.21.11
        self.assertTrue(resolve.sat_range("1.21.11", "=1.21.11"))
        self.assertFalse(resolve.sat_range("1.21.110", "=1.21.11"))
        self.assertFalse(resolve.sat_range("1.21.12", "=1.21.11"))
        self.assertFalse(resolve.sat_range("1.21.9", "=1.21.11"))
        self.assertTrue(resolve.sat_range("0.20.1", "=0.20.1"))

    def test_comparison_operators(self):
        self.assertTrue(resolve.sat_range("1.21.11", ">=1.21.11"))
        self.assertTrue(resolve.sat_range("1.21.11", ">=1.21.9"))
        self.assertFalse(resolve.sat_range("1.21.11", ">=1.21.12"))
        self.assertFalse(resolve.sat_range("1.21.11", ">1.21.11"))
        self.assertTrue(resolve.sat_range("1.21.11", "<=1.21.11"))
        self.assertTrue(resolve.sat_range("1.21.11", "<1.21.12"))
        self.assertFalse(resolve.sat_range("1.21.11", "<1.21.11"))
        self.assertTrue(resolve.sat_range("0.20.1", ">=0.20.1"))
        self.assertFalse(resolve.sat_range("0.19.0", ">=0.20.1"))

    def test_tilde_range(self):
        self.assertTrue(resolve.sat_range("1.21.11", "~1.21.11"))
        self.assertTrue(resolve.sat_range("1.21.12", "~1.21.11"))
        self.assertFalse(resolve.sat_range("1.22.0", "~1.21.11"))
        self.assertFalse(resolve.sat_range("1.21.10", "~1.21.11"))

    def test_wildcards_and_any(self):
        self.assertTrue(resolve.sat_range("1.21.11", "*"))
        self.assertTrue(resolve.sat_range("1.21.11", ""))
        self.assertTrue(resolve.sat_range("1.21.11", "1.21.x"))
        self.assertTrue(resolve.sat_range("1.21", "1.21.x"))
        self.assertFalse(resolve.sat_range("1.210.0", "1.21.x"))
        self.assertTrue(resolve.sat_range("1.21.11", "1.21.*"))

    def test_and_or_ranges(self):
        self.assertTrue(resolve.sat_range("1.21.11", ">=1.21.9 <1.22"))
        self.assertFalse(resolve.sat_range("1.22.0", ">=1.21.9 <1.22"))
        self.assertTrue(resolve.sat_range("1.21.11", ">=1.21.9, <1.22"))
        self.assertTrue(resolve.sat_range("1.21.1", ">=1.21 <1.21.2 || >=1.21.9"))
        self.assertTrue(resolve.sat_range("1.21.11", ">=1.21 <1.21.2 || >=1.21.9"))
        self.assertFalse(resolve.sat_range("1.21.5", ">=1.21 <1.21.2 || >=1.21.9"))
        # 非字符串/空表达式视为无约束
        self.assertTrue(resolve.sat_range("1.21.11", None))
        self.assertTrue(resolve.sat_range("1.21.11", "   "))

    def test_multi_version_requirement_like_gca(self):
        # GCA 等多版本模组把多个 MC 版本写在一个范围里
        rng = "1.21 || 1.21.1 || 1.21.11"
        self.assertTrue(resolve.sat_range("1.21.11", rng))
        self.assertFalse(resolve.sat_range("1.21.2", rng))
        self.assertTrue(resolve.sat_range("0.20.1", ">=0.18.0"))


class TestResolveHelpers(unittest.TestCase):
    def test_pick_jar_file_prefers_primary(self):
        v = {"version_number": "1.0", "files": [
            {"filename": "mod-1.0-sources.jar", "primary": False},
            {"filename": "mod-1.0-dev.jar", "primary": False},
            {"filename": "mod-1.0.jar", "primary": True},
            {"filename": "mod-1.0-extra.jar", "primary": False},
        ]}
        self.assertEqual(resolve.pick_jar_file(v)["filename"], "mod-1.0.jar")

    def test_pick_jar_file_fallback_first_non_source(self):
        v = {"version_number": "1.0", "files": [
            {"filename": "mod-1.0-javadoc.jar"},
            {"filename": "mod-1.0.jar"},
        ]}
        self.assertEqual(resolve.pick_jar_file(v)["filename"], "mod-1.0.jar")

    def test_pick_jar_file_none_raises(self):
        with self.assertRaises(RuntimeError):
            resolve.pick_jar_file({"version_number": "1.0", "files": [{"filename": "a-sources.jar"}]})

    def _make_jar(self, path, meta, nested=None):
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("fabric.mod.json", json.dumps(meta))
            for name, nmeta in (nested or {}).items():
                buf = io.BytesIO()
                with zipfile.ZipFile(buf, "w") as nz:
                    nz.writestr("fabric.mod.json", json.dumps(nmeta))
                z.writestr("META-INF/jars/" + name, buf.getvalue())

    def test_read_fabric_meta_with_nested_jars(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "mod.jar")
            self._make_jar(p, {"id": "gca_wrapper", "version": "1.0.6", "environment": "*"},
                           {"gca.jar": {"id": "gca", "version": "2.12.11-mc1.21.11+build.107", "environment": "*"}})
            m, nested = resolve.read_fabric_meta(p)
            self.assertEqual(m["id"], "gca_wrapper")
            self.assertEqual(nested[0]["id"], "gca")
            self.assertEqual(nested[0]["version"], "2.12.11-mc1.21.11+build.107")

    def test_read_fabric_meta_non_mod_jar(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "plain.jar")
            with zipfile.ZipFile(p, "w") as z:
                z.writestr("a.txt", "x")
            m, nested = resolve.read_fabric_meta(p)
            self.assertIsNone(m)
            self.assertEqual(nested, [])


class TestBuildInstanceHelpers(unittest.TestCase):
    def test_rule_allows_os_and_arch(self):
        self.assertTrue(bi.rule_allows(None))
        self.assertTrue(bi.rule_allows([{"action": "allow", "os": {"name": "osx"}}]))
        self.assertFalse(bi.rule_allows([{"action": "allow", "os": {"name": "windows"}}]))
        self.assertFalse(bi.rule_allows([{"action": "allow", "os": {"name": "osx", "arch": "x86"}}]))
        # 仅允许 windows 的规则，在 macOS 上默认拒绝
        self.assertFalse(bi.rule_allows([{"action": "allow", "os": {"name": "windows"}}]))
        # features 门控的库不作为核心运行库
        self.assertFalse(bi.rule_allows([{"action": "allow", "features": {"is_demo_user": True}}]))
        # allow 后 deny
        self.assertFalse(bi.rule_allows([
            {"action": "allow", "os": {"name": "osx"}},
            {"action": "disallow", "os": {"name": "osx"}},
        ]))

    def test_artifact_info_separates_natives_classifier(self):
        lib = {
            "name": "org.lwjgl:lwjgl:3.3.3:natives-macos-arm64",
            "downloads": {"artifact": {"path": "org/lwjgl/lwjgl/3.3.3/lwjgl-3.3.3-natives-macos-arm64.jar",
                                       "url": "https://example.invalid/a.jar", "sha1": "aa", "size": 10}},
        }
        cp, nat = bi.artifact_info(lib)
        self.assertIsNone(cp)
        self.assertEqual(nat["path"], "org/lwjgl/lwjgl/3.3.3/lwjgl-3.3.3-natives-macos-arm64.jar")

    def test_artifact_info_style_b_natives(self):
        lib = {
            "name": "ca.weblite:java-objc-bridge:1.1",
            "natives": {"osx": "natives-macos-${arch}"},
            "downloads": {
                "artifact": {"path": "ca/weblite/java-objc-bridge/1.1/java-objc-bridge-1.1.jar", "url": "u", "sha1": "b", "size": 2},
                "classifiers": {
                    "natives-macos-arm64": {"path": "ca/weblite/java-objc-bridge/1.1/java-objc-bridge-1.1-natives-macos-arm64.jar", "url": "u2", "sha1": "c", "size": 3},
                },
            },
        }
        cp, nat = bi.artifact_info(lib)
        self.assertEqual(cp["path"], "ca/weblite/java-objc-bridge/1.1/java-objc-bridge-1.1.jar")
        self.assertIn("natives-macos-arm64", nat["path"])

    def test_artifact_info_maven_fallback(self):
        lib = {"name": "net.fabricmc:sponge-mixin:0.15.4+mixin.0.8.7", "url": "https://maven.fabricmc.net/"}
        cp, nat = bi.artifact_info(lib)
        self.assertIsNone(nat)
        self.assertEqual(cp["path"], "net/fabricmc/sponge-mixin/0.15.4+mixin.0.8.7/sponge-mixin-0.15.4+mixin.0.8.7.jar")
        self.assertTrue(cp["url"].startswith("https://maven.fabricmc.net/"))

    def test_merge_version_json_keeps_natives_separate_and_fabric_wins(self):
        vanilla = {
            "id": "1.21.11", "mainClass": "net.minecraft.client.main.Main", "libraries": [
                {"name": "org.ow2.asm:asm:9.6", "downloads": {"artifact": {"path": "vanilla-asm.jar"}}},
                {"name": "org.lwjgl:lwjgl:3.3.3:natives-macos-arm64", "downloads": {"artifact": {"path": "nat.jar"}}},
            ], "arguments": {"jvm": ["-Xmx2G"], "game": ["--demo"]},
        }
        fabric = {
            "mainClass": "net.fabricmc.loader.impl.launch.knot.KnotClient", "libraries": [
                {"name": "org.ow2.asm:asm:9.10.1", "url": "https://maven.fabricmc.net/"},
            ], "arguments": {"jvm": ["-DFabricMcEmu= net.minecraft.client.main.Main "], "game": []},
        }
        out = bi.merge_version_json(vanilla, fabric, "test-inst")
        self.assertEqual(out["id"], "test-inst")
        self.assertEqual(out["mainClass"], "net.fabricmc.loader.impl.launch.knot.KnotClient")
        names = [l["name"] for l in out["libraries"]]
        # Fabric 的 asm 覆盖原版同 group:artifact，但 natives 分类器条目保留
        self.assertIn("org.ow2.asm:asm:9.10.1", names)
        self.assertNotIn("org.ow2.asm:asm:9.6", names)
        self.assertIn("org.lwjgl:lwjgl:3.3.3:natives-macos-arm64", names)
        self.assertEqual(len(out["libraries"]), 2)
        self.assertIn("-DFabricMcEmu= net.minecraft.client.main.Main ", out["arguments"]["jvm"])
        self.assertIn("--demo", out["arguments"]["game"])


class TestCheatsNbt(unittest.TestCase):
    @staticmethod
    def _tag(name, tag_type, payload):
        nb = name.encode("utf-8")
        return bytes([tag_type]) + struct.pack(">H", len(nb)) + nb + payload

    def test_enable_cheats_and_creative_patches_values(self):
        # 名字长度不是 12（旧 bug 硬编码 0x0c 会错位）：allowCommands 13 字节、Difficulty 10 字节
        raw = (b"\x0a\x00\x00" + self._tag("allowCommands", 1, b"\x00")
               + self._tag("GameType", 3, struct.pack(">i", 0))
               + self._tag("Difficulty", 1, b"\x01")
               + self._tag("openFakePlayerInventory", 1, b"\x00")
               + b"\x00")
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "level.dat")
            with gzip.open(p, "wb") as f:
                f.write(raw)
            lh.enable_cheats_and_creative(p, difficulty=2)
            out = gzip.open(p, "rb").read()
        self.assertEqual(out[raw.find(b"allowCommands") + len("allowCommands")], 1)
        gt = out.find(b"GameType") + len("GameType")
        self.assertEqual(struct.unpack(">i", out[gt:gt + 4])[0], 1)
        self.assertEqual(out[out.find(b"Difficulty") + len("Difficulty")], 2)
        # 其它布尔值不受影响
        self.assertEqual(out[out.find(b"openFakePlayerInventory") + len("openFakePlayerInventory")], 0)

    def test_missing_tag_raises(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "level.dat")
            with gzip.open(p, "wb") as f:
                f.write(b"\x0a\x00\x00\x00")
            with self.assertRaises(RuntimeError):
                lh.enable_cheats_and_creative(p)


if __name__ == "__main__":
    unittest.main()
