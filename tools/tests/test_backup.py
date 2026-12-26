import fcntl
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

import backup  # noqa: E402

BACKUP_PY = os.path.join(TOOLS, "backup.py")


def write(path, content):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)


def make_client_game(root):
    write(os.path.join(root, "saves", "WorldA", "level.dat"), "level-a")
    write(os.path.join(root, "saves", "WorldA", "session.lock"), "lock-a")
    write(os.path.join(root, "saves", "WorldA", "region", "r.0.0.mca"), "region-data")
    write(os.path.join(root, "saves", "WorldA", "data", "raids.dat"), "raids")
    write(os.path.join(root, "config", "iris.properties"), "shaderPack=x\n")
    write(os.path.join(root, "config", "carpet", "default_carpet.conf"), "language zh_cn\n")
    write(os.path.join(root, "MineConf", "NoExpensive.json"), "{}")
    write(os.path.join(root, "MineConf", "NoExpensive.json"), "{}")
    write(os.path.join(root, "schematics", "farm.litematic"), "schem")
    write(os.path.join(root, "xaero", "waypoints.json"), "{}")
    write(os.path.join(root, "options.txt"), "lang:zh_cn\n")
    write(os.path.join(root, "servers.dat"), "servers")
    # 应被排除的内容
    write(os.path.join(root, "logs", "latest.log"), "log")
    write(os.path.join(root, "saves", "WorldA", "session.lock.tmp"), "tmp")
    write(os.path.join(root, "config", ".DS_Store"), "ds")
    write(os.path.join(root, "config", "crash.tmp"), "tmp")
    write(os.path.join(root, "resourcepacks", "big.zip"), "should-not-backup")
    write(os.path.join(root, "_IAS_ACCOUNTS_DO_NOT_SEND_TO_ANYONE", "accounts.json"), "secret")
    write(os.path.join(root, "saves", "WorldA", "logs", "x.log"), "nested log")


def make_server_game(root):
    write(os.path.join(root, "world", "level.dat"), "level-s")
    write(os.path.join(root, "world", "session.lock"), "lock-s")
    write(os.path.join(root, "world", "region", "r.0.0.mca"), "region")
    write(os.path.join(root, "config", "ftbultimine-server.json5"), "{}")
    write(os.path.join(root, "MineConf", "NoExpensive.json"), "{}")
    write(os.path.join(root, "MineConf", "NoExpensive.json"), "{}")
    write(os.path.join(root, "server.properties"), "online-mode=true\n")
    write(os.path.join(root, "ops.json"), "[]")
    write(os.path.join(root, "logs", "latest.log"), "log")
    write(os.path.join(root, "backups", "old.zip"), "old")


class TestBackup(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.root = os.path.join(self._td.name, "game")
        self.dest = os.path.join(self._td.name, "backups")
        os.makedirs(self.root)
        make_client_game(self.root)

    def tearDown(self):
        self._td.cleanup()

    def test_client_backup_contents_and_exclusions(self):
        res = backup.run_backup(self.root, self.dest, profile="client", keep=5, quiet=True)
        self.assertTrue(os.path.isfile(res["archive"]))
        self.assertTrue(res["archive"].endswith(".zip"))
        with zipfile.ZipFile(res["archive"]) as z:
            self.assertIsNone(z.testzip())
            names = set(z.namelist())
            meta = json.loads(z.read("backup-meta.json").decode("utf-8"))
            self.assertEqual(meta["profile"], "client")
            self.assertEqual(meta["fileCount"], len(names) - 1)
            self.assertEqual(z.read("saves/WorldA/level.dat"), b"level-a")
            self.assertEqual(z.read("config/iris.properties"), b"shaderPack=x\n")
            self.assertEqual(z.read("options.txt"), b"lang:zh_cn\n")
            self.assertIn("saves/WorldA/region/r.0.0.mca", names)
            self.assertIn("schematics/farm.litematic", names)
            self.assertIn("xaero/waypoints.json", names)
            self.assertIn("MineConf/NoExpensive.json", names)
            self.assertIn("MineConf/NoExpensive.json", names)
            self.assertIn("servers.dat", names)
        # 排除项：锁文件、日志、临时文件、资源包、账户文件
        for bad in ("saves/WorldA/session.lock", "logs/latest.log", "saves/WorldA/session.lock.tmp",
                    "config/.DS_Store", "config/crash.tmp", "resourcepacks/big.zip",
                    "_IAS_ACCOUNTS_DO_NOT_SEND_TO_ANYONE/accounts.json", "saves/WorldA/logs/x.log"):
            self.assertNotIn(bad, names)
        # 不应残留 .tmp 半成品
        self.assertEqual([n for n in os.listdir(self.dest) if n.endswith(".tmp")], [])
        self.assertEqual(res["files"], 10)

    def test_server_profile_backup(self):
        sroot = os.path.join(self._td.name, "server")
        os.makedirs(sroot)
        make_server_game(sroot)
        dest = os.path.join(self._td.name, "sbackups")
        res = backup.run_backup(sroot, dest, profile="server", quiet=True)
        with zipfile.ZipFile(res["archive"]) as z:
            names = set(z.namelist())
            self.assertIn("world/level.dat", names)
            self.assertIn("world/region/r.0.0.mca", names)
            self.assertIn("server.properties", names)
            self.assertIn("config/ftbultimine-server.json5", names)
            self.assertIn("ops.json", names)
            self.assertIn("MineConf/NoExpensive.json", names)
            self.assertIn("MineConf/NoExpensive.json", names)
            self.assertNotIn("world/session.lock", names)
            self.assertNotIn("logs/latest.log", names)
            self.assertNotIn("backups/old.zip", names)
            self.assertEqual(json.loads(z.read("backup-meta.json"))["profile"], "server")
        self.assertTrue(os.path.basename(res["archive"]).startswith("CozyTechServer-backup-"))

    def test_rotation_keeps_newest(self):
        os.makedirs(self.dest, exist_ok=True)
        for i in range(1, 5):
            write(os.path.join(self.dest, "CozyTech-backup-2026010%d-000000.zip" % i), "old%d" % i)
        # 无关文件不应被清理
        write(os.path.join(self.dest, "notes.txt"), "keep me")
        res = backup.run_backup(self.root, self.dest, profile="client", keep=3, quiet=True)
        left = sorted(os.listdir(self.dest))
        zips = [n for n in left if n.startswith("CozyTech-backup-") and n.endswith(".zip")]
        self.assertEqual(len(zips), 3)
        self.assertIn(os.path.basename(res["archive"]), zips)
        # 最旧的两份被删，较新的两份保留
        self.assertNotIn("CozyTech-backup-20260101-000000.zip", left)
        self.assertNotIn("CozyTech-backup-20260102-000000.zip", left)
        self.assertIn("CozyTech-backup-20260103-000000.zip", left)
        self.assertIn("CozyTech-backup-20260104-000000.zip", left)
        self.assertIn("notes.txt", left)
        self.assertEqual(len(res["removedOld"]), 2)

    def test_keep_zero_disables_rotation(self):
        os.makedirs(self.dest, exist_ok=True)
        for i in range(1, 4):
            write(os.path.join(self.dest, "CozyTech-backup-2026010%d-000000.zip" % i), "old")
        backup.run_backup(self.root, self.dest, profile="client", keep=0, quiet=True)
        zips = [n for n in os.listdir(self.dest) if n.endswith(".zip")]
        self.assertEqual(len(zips), 4)

    def test_two_backups_in_same_second_get_distinct_names(self):
        r1 = backup.run_backup(self.root, self.dest, profile="client", quiet=True)
        r2 = backup.run_backup(self.root, self.dest, profile="client", quiet=True)
        self.assertNotEqual(r1["archive"], r2["archive"])
        self.assertTrue(os.path.isfile(r1["archive"]))
        self.assertTrue(os.path.isfile(r2["archive"]))
        # 带 _1 后缀的较新备份在字典序上排在原文件之后，轮换顺序正确
        self.assertGreater(os.path.basename(r2["archive"]), os.path.basename(r1["archive"]))

    def test_locked_world_is_refused_unless_forced(self):
        lock_path = os.path.join(self.root, "saves", "WorldA", "session.lock")
        with open(lock_path, "r+b") as fh:
            fcntl.lockf(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            try:
                # 子进程尝试备份：检测到锁被占用 → 退出码 2
                p = subprocess.run([sys.executable, BACKUP_PY, "--game-dir", self.root, "--dest", self.dest, "--profile", "client"],
                                   capture_output=True, text=True)
                self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
                self.assertIn("占用", p.stderr)
                self.assertFalse(os.path.isdir(self.dest) and any(n.endswith(".zip") for n in os.listdir(self.dest)))
                # --force 可强制备份
                p2 = subprocess.run([sys.executable, BACKUP_PY, "--game-dir", self.root, "--dest", self.dest, "--profile", "client", "--force"],
                                    capture_output=True, text=True)
                self.assertEqual(p2.returncode, 0, p2.stdout + p2.stderr)
                self.assertTrue(any(n.endswith(".zip") for n in os.listdir(self.dest)))
            finally:
                fcntl.lockf(fh.fileno(), fcntl.LOCK_UN)
        # 解锁后可正常备份
        res = backup.run_backup(self.root, self.dest, profile="client", quiet=True)
        self.assertTrue(os.path.isfile(res["archive"]))

    def test_missing_game_dir_and_empty_dir_fail(self):
        p = subprocess.run([sys.executable, BACKUP_PY, "--game-dir", os.path.join(self._td.name, "nope"), "--dest", self.dest],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 2)
        self.assertIn("不存在", p.stderr)
        empty = os.path.join(self._td.name, "empty")
        os.makedirs(empty)
        with self.assertRaises(RuntimeError):
            backup.run_backup(empty, self.dest, profile="client", quiet=True)
        # 只有日志/锁文件的目录也应视为没有可备份内容
        only_junk = os.path.join(self._td.name, "junk")
        write(os.path.join(only_junk, "saves", "w", "session.lock"), "x")
        write(os.path.join(only_junk, "logs", "latest.log"), "x")
        with self.assertRaises(RuntimeError):
            backup.run_backup(only_junk, self.dest, profile="client", quiet=True)

    def test_restore_roundtrip(self):
        res = backup.run_backup(self.root, self.dest, profile="client", quiet=True)
        restored = os.path.join(self._td.name, "restored")
        os.makedirs(restored)
        with zipfile.ZipFile(res["archive"]) as z:
            for n in z.namelist():
                if n == "backup-meta.json":
                    continue
                z.extract(n, restored)
        for rel in ("saves/WorldA/level.dat", "saves/WorldA/region/r.0.0.mca", "config/iris.properties",
                    "options.txt", "schematics/farm.litematic"):
            with open(os.path.join(self.root, rel), "rb") as a, open(os.path.join(restored, rel), "rb") as b:
                self.assertEqual(a.read(), b.read(), rel)

    def test_help_and_cli_success(self):
        p = subprocess.run([sys.executable, BACKUP_PY, "--help"], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0)
        self.assertIn("--keep", p.stdout)
        p2 = subprocess.run([sys.executable, BACKUP_PY, "--game-dir", self.root, "--dest", self.dest, "--quiet"],
                            capture_output=True, text=True)
        self.assertEqual(p2.returncode, 0, p2.stderr)
        self.assertEqual(p2.stdout, "")


if __name__ == "__main__":
    unittest.main()
