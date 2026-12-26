#!/usr/bin/env python3
"""CozyTech 游戏外备份工具（纯标准库，支持 macOS / Linux / Windows）。

用法:
  python3 backup.py --profile client            # 备份存档/配置/投影等
  python3 backup.py --profile server            # 备份 world/配置/白名单等
  python3 backup.py --game-dir <dir> --dest <dir> --keep 5
  python3 backup.py --help

特性:
  * 先写临时文件再原子改名，备份中断不会留下半个压缩包
  * 自动跳过 session.lock / 日志 / 缓存等无需备份的内容
  * 备份前检测存档是否被游戏占用（session.lock 被锁定则拒绝，--force 可强制）
  * 仅保留最近 --keep 份（默认 10），自动轮换旧备份

还原方法: 关闭游戏后，把压缩包解压覆盖到游戏目录即可。
"""
import argparse
import datetime
import json
import os
import sys
import time
import zipfile

try:
    import fcntl  # POSIX 文件锁；Windows 下缺失时跳过占用检测
except ImportError:  # pragma: no cover
    fcntl = None

TOOL_VERSION = "1.0.0"

PROFILES = {
    "client": {
        "dirs": ["saves", "config", "schematics", "xaero", "MineConf"],
        "files": ["options.txt", "servers.dat"],
        "lock_glob": ("saves", "*/session.lock"),
    },
    "server": {
        "dirs": ["world", "config", "MineConf"],
        "files": ["server.properties", "ops.json", "whitelist.json", "banned-players.json", "banned-ips.json"],
        "lock_glob": ("world", "session.lock"),
    },
}

EXCLUDE_NAMES = {".DS_Store", "Thumbs.db", "session.lock"}
EXCLUDE_SUFFIXES = (".tmp", ".lock", ".part")
EXCLUDE_DIR_NAMES = {"logs", "crash-reports", ".cache", "__pycache__"}


def _excluded(rel_parts):
    for p in rel_parts[:-1]:
        if p in EXCLUDE_DIR_NAMES:
            return True
    name = rel_parts[-1]
    if name in EXCLUDE_NAMES:
        return True
    return name.endswith(EXCLUDE_SUFFIXES)


def find_world_locks(game_dir, profile):
    """返回处于“被占用”状态的 session.lock 路径列表。"""
    if fcntl is None:
        return []
    top, pattern = PROFILES[profile]["lock_glob"]
    base = os.path.join(game_dir, top)
    candidates = []
    if "*" in pattern:
        if os.path.isdir(base):
            for name in sorted(os.listdir(base)):
                p = os.path.join(base, name, pattern.split("/")[-1])
                if os.path.isfile(p):
                    candidates.append(p)
    else:
        p = os.path.join(base, pattern)
        if os.path.isfile(p):
            candidates.append(p)
    locked = []
    for p in candidates:
        try:
            with open(p, "r+b") as fh:
                try:
                    fcntl.lockf(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError:
                    locked.append(p)
                else:
                    fcntl.lockf(fh.fileno(), fcntl.LOCK_UN)
        except OSError:
            # 无法打开（例如只读挂载）时不阻断备份
            continue
    return locked


def collect_entries(game_dir, profile):
    """返回 [(绝对路径, 归档内相对路径)]，保持稳定顺序。"""
    spec = PROFILES[profile]
    entries = []
    for d in spec["dirs"]:
        root = os.path.join(game_dir, d)
        if not os.path.isdir(root):
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(n for n in dirnames if n not in EXCLUDE_DIR_NAMES and n != ".cache")
            for fn in sorted(filenames):
                fp = os.path.join(dirpath, fn)
                rel = os.path.relpath(fp, game_dir).replace(os.sep, "/")
                if _excluded(rel.split("/")):
                    continue
                if not os.path.isfile(fp):
                    continue
                entries.append((fp, rel))
    for f in spec["files"]:
        fp = os.path.join(game_dir, f)
        if os.path.isfile(fp):
            entries.append((fp, f))
    return entries


def make_archive_name(prefix, now=None):
    now = now or datetime.datetime.now()
    return "%s-backup-%s.zip" % (prefix, now.strftime("%Y%m%d-%H%M%S"))


def rotate(dest, prefix, keep, protect=None):
    """删除超过 keep 份的旧备份，返回被删除的文件名列表。"""
    if keep <= 0:
        return []
    archives = []
    for name in os.listdir(dest):
        if name.startswith(prefix + "-backup-") and name.endswith(".zip"):
            archives.append(name)
    archives.sort()
    removed = []
    while len(archives) > keep:
        victim = archives.pop(0)
        if protect and victim == protect:
            # 保护刚生成的备份，改删下一份最旧的
            if not archives:
                break
            victim = archives.pop(0)
        try:
            os.remove(os.path.join(dest, victim))
            removed.append(victim)
        except OSError:
            pass
    return removed


def run_backup(game_dir, dest, profile="client", keep=10, prefix=None, force=False, quiet=False):
    if profile not in PROFILES:
        raise ValueError("unknown profile: %s" % profile)
    game_dir = os.path.abspath(game_dir)
    dest = os.path.abspath(dest)
    prefix = prefix or ("CozyTech" if profile == "client" else "CozyTechServer")
    if not os.path.isdir(game_dir):
        raise RuntimeError("游戏目录不存在: %s" % game_dir)

    if not force:
        locked = find_world_locks(game_dir, profile)
        if locked:
            raise RuntimeError("存档正在被游戏占用，请先退出游戏再备份（或加 --force 强制）: %s" % ", ".join(locked))

    entries = collect_entries(game_dir, profile)
    if not entries:
        raise RuntimeError("没有找到可备份的内容: %s (profile=%s)" % (game_dir, profile))

    os.makedirs(dest, exist_ok=True)
    base_name = make_archive_name(prefix)
    name = base_name
    seq = 1
    while os.path.exists(os.path.join(dest, name)):
        # 同一秒内多次备份时追加 _N 后缀（"_" 排在 "." 之后，轮换排序仍按时间先后）
        name = base_name[:-4] + "_%d.zip" % seq
        seq += 1
    final_path = os.path.join(dest, name)
    tmp_path = final_path + ".tmp"
    now_iso = datetime.datetime.now().isoformat(timespec="seconds")
    meta = {
        "tool": "CozyTech backup.py",
        "toolVersion": TOOL_VERSION,
        "profile": profile,
        "createdAt": now_iso,
        "sourceDir": game_dir,
        "fileCount": len(entries),
        "note": "关闭游戏后解压覆盖到游戏目录即可还原",
    }
    try:
        with zipfile.ZipFile(tmp_path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            zf.writestr("backup-meta.json", json.dumps(meta, ensure_ascii=False, indent=2) + "\n")
            for fp, rel in entries:
                zf.write(fp, rel)
        os.replace(tmp_path, final_path)
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass

    removed = rotate(dest, prefix, keep, protect=name)
    size = os.path.getsize(final_path)
    result = {
        "archive": final_path,
        "files": len(entries),
        "bytes": size,
        "removedOld": removed,
        "createdAt": now_iso,
    }
    if not quiet:
        print("备份完成: %s" % final_path)
        print("  包含文件: %d 个, 大小: %.2f MB" % (len(entries), size / 1048576.0))
        if removed:
            print("  已轮换旧备份: %s" % ", ".join(removed))
        print("  还原方式: 关闭游戏后，把该压缩包解压覆盖到游戏目录即可。")
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description="CozyTech 游戏外备份工具")
    ap.add_argument("--game-dir", default=os.path.dirname(os.path.abspath(__file__)),
                    help="游戏目录（默认: 本脚本所在目录）")
    ap.add_argument("--dest", default=None, help="备份输出目录（默认: <游戏目录>/backups）")
    ap.add_argument("--profile", choices=sorted(PROFILES), default="client")
    ap.add_argument("--keep", type=int, default=10, help="最多保留几份备份（默认 10，0 表示不清理）")
    ap.add_argument("--prefix", default=None, help="备份文件名前缀")
    ap.add_argument("--force", action="store_true", help="即使检测到存档被占用也强制备份")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    dest = args.dest or os.path.join(args.game_dir, "backups")
    try:
        run_backup(args.game_dir, dest, profile=args.profile, keep=args.keep,
                   prefix=args.prefix, force=args.force, quiet=args.quiet)
        return 0
    except RuntimeError as e:
        print("备份失败: %s" % e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
