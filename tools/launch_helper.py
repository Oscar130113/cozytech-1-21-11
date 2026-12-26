import json
import os
import signal
import subprocess
import time

sys_path_root = os.path.dirname(os.path.abspath(__file__))

MC_DIR = os.environ.get("MC_DIR", os.path.join(os.path.expanduser("~"), ".minecraft"))
NAME = "1.21.11-Fabric-CozyTech"
IDIR = os.path.join(MC_DIR, "versions", NAME)
ORIG_DIR = os.path.join(MC_DIR, "versions", "1.21.1-Fabric 0.16.14")
JAVA_BIN = os.environ.get("JAVA_BIN", "java")

import sys
sys.path.insert(0, sys_path_root)
import build_instance as bi


def snapshot_tree(root):
    snap = {}
    for dirpath, dirnames, filenames in os.walk(root):
        for fn in filenames:
            if fn == ".DS_Store":
                continue
            fp = os.path.join(dirpath, fn)
            try:
                st = os.stat(fp)
                snap[os.path.relpath(fp, root)] = (st.st_size, st.st_mtime_ns)
            except OSError:
                pass
    return snap


def classpath_for_merged(merged):
    cp = []
    for lib in merged["libraries"]:
        if not bi.rule_allows(lib.get("rules")):
            continue
        cp_i, _ = bi.artifact_info(lib)
        if cp_i:
            p = os.path.join(bi.LIB_DIR, cp_i["path"])
            if os.path.isfile(p):
                cp.append(p)
            else:
                raise RuntimeError("Missing classpath jar: " + p)
    jar_path = os.path.join(IDIR, NAME + ".jar")
    if jar_path not in cp:
        cp.insert(0, jar_path)
    return os.pathsep.join(cp)


def client_base_args(extra_jvm=None, extra_game=None):
    merged = json.load(open(os.path.join(IDIR, NAME + ".json"), encoding="utf-8"))
    cp = classpath_for_merged(merged)
    nat = os.path.join(IDIR, "natives")
    jvm = [
        "-XstartOnFirstThread",
        "-Xms2G", "-Xmx8G",
        "-Dfile.encoding=UTF-8",
        "-Dstdout.encoding=UTF-8",
        "-Dstderr.encoding=UTF-8",
        "-Djava.library.path=" + nat,
        "-Djna.tmpdir=" + nat,
        "-Dorg.lwjgl.system.SharedLibraryExtractPath=" + nat,
        "-Dio.netty.native.workdir=" + nat,
        "-Dminecraft.launcher.brand=HMCL",
        "-Dminecraft.launcher.version=3.14-test",
        "-XX:+UseG1GC",
        "-XX:MaxGCPauseMillis=50",
    ]
    if extra_jvm:
        jvm.extend(extra_jvm)
    game = [
        "--username", "CozyTest",
        "--version", "1.21.11",
        "--gameDir", IDIR,
        "--assetsDir", os.path.join(MC_DIR, "assets"),
        "--assetIndex", "29",
        "--uuid", "00000000-0000-0000-0000-000000000001",
        "--accessToken", "0",
        "--clientId", "0",
        "--xuid", "0",
        "--userType", "legacy",
        "--versionType", "release",
        "--width", "1280",
        "--height", "800",
    ]
    if extra_game:
        game.extend(extra_game)
    return [JAVA_BIN] + jvm + ["-cp", cp, merged["mainClass"]] + game


def run_monitored(cmd, cwd, logfile, success_markers, timeout=180, check_interval=1.5, extra_fail_markers=None, on_success_delay=8.0, stdin_commands_after=None, env=None):
    """Run process, tail logfile. Return dict with success flag, reason, elapsed, log text."""
    os.makedirs(os.path.dirname(logfile), exist_ok=True)
    if os.path.exists(logfile):
        os.remove(logfile)
    t0 = time.time()
    stdout_path = os.path.join(os.path.dirname(logfile), "test_stdout_%d.log" % int(t0))
    with open(stdout_path, "w") as out_f:
        proc = subprocess.Popen(
            cmd, cwd=cwd, stdout=out_f, stderr=subprocess.STDOUT,
            stdin=subprocess.PIPE, text=True, start_new_session=True, env=env
        )
        result = {"success": False, "reason": "", "elapsed": 0.0, "stdout_path": stdout_path}
        markers = list(success_markers)
        fail_markers = ["Minecraft has crashed!", "Incompatible mods found!", "Duplicate mods found!",
                        "Uncaught exception in thread", "FormattedException: Mod resolution", "Exception in thread \"main\""]
        if extra_fail_markers:
            fail_markers.extend(extra_fail_markers)

        ok_time = None
        cmd_sent_time = None
        while time.time() - t0 < timeout:
            time.sleep(check_interval)
            rc = proc.poll()
            txt = ""
            for src_p in (stdout_path, logfile):
                if os.path.exists(src_p):
                    with open(src_p, encoding="utf-8", errors="replace") as lf:
                        txt += lf.read() + "\n"
            for fm in fail_markers:
                if fm in txt:
                    result["reason"] = "FAIL marker: " + fm
                    break
            if result["reason"]:
                break
            if rc is not None:
                result["reason"] = "Process exited early with code %s" % rc
                break
            matched = next((m for m in markers if m in txt), None)
            if matched and ok_time is None:
                ok_time = time.time()
                result["matched_marker"] = matched
            if ok_time is not None and (time.time() - ok_time) >= on_success_delay:
                if stdin_commands_after and cmd_sent_time is None:
                    for c in stdin_commands_after:
                        try:
                            proc.stdin.write(c + "\n")
                            proc.stdin.flush()
                        except Exception:
                            pass
                    cmd_sent_time = time.time()
                    result["commands_sent"] = stdin_commands_after
                elif not stdin_commands_after:
                    result["success"] = True
                    result["reason"] = "Matched marker: " + matched
                    break
                elif cmd_sent_time is not None and time.time() - cmd_sent_time >= 8.0:
                    try:
                        proc.stdin.write("stop\n")
                        proc.stdin.flush()
                    except Exception:
                        pass
                    try:
                        proc.wait(timeout=30)
                        result["success"] = (proc.returncode == 0)
                        result["returncode"] = proc.returncode
                        result["reason"] = "Server exited after stop with code %s" % proc.returncode
                        break
                    except subprocess.TimeoutExpired:
                        result["success"] = False
                        result["reason"] = "Server failed to stop within 30s after stop command"
                        break

        result["elapsed"] = round(time.time() - t0, 1)
        if proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except Exception:
                try:
                    proc.terminate()
                except Exception:
                    pass
            try:
                proc.wait(timeout=18)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except Exception:
                    proc.kill()
                proc.wait(timeout=5)
        result["returncode_final"] = proc.poll()
        full_txt = ""
        for src_p in (stdout_path, logfile):
            if os.path.exists(src_p):
                with open(src_p, encoding="utf-8", errors="replace") as lf:
                    full_txt += lf.read() + "\n"
        result["log"] = full_txt
        return result
    # unreachable mostly


def run_agent_client(jvm_props, timeout=360):
    agent_jar = os.path.join(os.path.dirname(os.path.abspath(__file__)), "testdriver", "test-agent.jar")
    extra = ["-javaagent:" + agent_jar] + list(jvm_props)
    cmd = client_base_args(extra_jvm=extra)
    logfile = os.path.join(IDIR, "logs", "latest.log")
    if os.path.exists(logfile):
        os.remove(logfile)
    stdout_path = os.path.join(IDIR, "logs", "agent_test_%d.log" % int(time.time()))
    with open(stdout_path, "w") as out_f:
        proc = subprocess.Popen(cmd, cwd=IDIR, stdout=out_f, stderr=subprocess.STDOUT, start_new_session=True)
        deadline = time.time() + timeout
        while time.time() < deadline:
            if proc.poll() is not None:
                break
            time.sleep(2.0)
        if proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except Exception:
                proc.kill()
            proc.wait(timeout=10)
            mode = "timeout_killed"
        else:
            mode = "natural_exit"
    txt = ""
    for p in (stdout_path, logfile):
        if os.path.exists(p):
            with open(p, encoding="utf-8", errors="replace") as f:
                txt += f.read() + "\n"
    return proc.returncode, mode, txt, stdout_path


def enable_cheats_and_creative(level_dat_path, difficulty=2):
    import gzip, struct
    raw = bytearray(gzip.open(level_dat_path, "rb").read())

    def nbt_tag_value_pos(name, tag_type):
        name_bytes = name.encode("utf-8")
        # NBT pattern: tag_type byte + unsigned short length + utf8 name
        pat = bytes([tag_type]) + struct.pack(">H", len(name_bytes)) + name_bytes
        idx = raw.find(pat)
        if idx < 0:
            raise RuntimeError("NBT tag not found: " + name)
        return idx + len(pat)

    raw[nbt_tag_value_pos("allowCommands", 1)] = 1
    raw[nbt_tag_value_pos("GameType", 3):nbt_tag_value_pos("GameType", 3) + 4] = struct.pack(">i", 1)
    raw[nbt_tag_value_pos("Difficulty", 1)] = difficulty
    with gzip.open(level_dat_path, "wb") as f:
        f.write(bytes(raw))
