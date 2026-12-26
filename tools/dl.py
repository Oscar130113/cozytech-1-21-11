import hashlib
import json
import os
import shutil
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_DIR = os.path.join(ROOT, "cache", "modrinth")
META_DIR = os.path.join(ROOT, "cache", "api")
os.makedirs(CACHE_DIR, exist_ok=True)
os.makedirs(META_DIR, exist_ok=True)

UA = "CozyTechPackBuilder/1.0 (personal Minecraft pack)"
_lock = threading.Lock()


def run_curl(args, timeout=180):
    cmd = ["curl", "-4", "-sSL", "--connect-timeout", "10", "--max-time", str(timeout), "-A", UA] + args
    return subprocess.run(cmd, capture_output=True, timeout=timeout + 20)


def api_get(path, cache=True):
    url = path if path.startswith("http") else "https://api.modrinth.com/v2/" + path.lstrip("/")
    key = hashlib.sha1(url.encode()).hexdigest() + ".json"
    fp = os.path.join(META_DIR, key)
    if cache and os.path.exists(fp):
        with open(fp, "r", encoding="utf-8") as f:
            return json.loads(f.read(), strict=False)
    last_err = None
    for attempt in range(3):
        r = run_curl([url, "-w", "\n%{http_code}"], timeout=35)
        out = r.stdout.decode("utf-8", "replace")
        if "\n" in out:
            body, code = out.rsplit("\n", 1)
        else:
            body, code = out, "000"
        code = code.strip()
        if code == "200":
            data = json.loads(body, strict=False)
            if cache:
                with _lock:
                    with open(fp, "w", encoding="utf-8") as f:
                        f.write(body)
            return data
        last_err = "HTTP " + code
    if "404" in str(last_err):
        return None
    raise RuntimeError("API GET failed " + url + ": " + str(last_err))


def hash_file(path, algo):
    h = hashlib.new(algo)
    with open(path, "rb") as f:
        while True:
            b = f.read(1024 * 1024)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def verify(path, hashes=None, size=None):
    if not os.path.isfile(path):
        return False
    if size is not None and os.path.getsize(path) != size:
        return False
    if hashes:
        if "sha512" in hashes and hash_file(path, "sha512") != hashes["sha512"]:
            return False
        if "sha1" in hashes and hash_file(path, "sha1") != hashes["sha1"]:
            return False
    return True


def get_total_size(url):
    r = run_curl(["-sI", "-D", "-", "-o", "/dev/null", url], timeout=25)
    txt = r.stdout.decode("utf-8", "replace")
    for line in txt.splitlines():
        if line.lower().startswith("content-length:"):
            try:
                return int(line.split(":", 1)[1].strip())
            except Exception:
                pass
    r = run_curl(["-r", "0-0", "-D", "-", "-o", "/dev/null", url], timeout=25)
    for line in r.stdout.decode("utf-8", "replace").splitlines():
        if line.lower().startswith("content-range:"):
            return int(line.strip().split("/")[-1])
    raise RuntimeError("Cannot determine size for " + url)


def download_file(url, dest, hashes=None, size=None, workers=20, force=False):
    dest = os.path.abspath(dest)
    if not force and verify(dest, hashes, size):
        return dest

    # Check global hash cache for Modrinth files
    cached = None
    if hashes and "sha512" in hashes:
        cached = os.path.join(CACHE_DIR, hashes["sha512"] + ".bin")
        if verify(cached, hashes, size):
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.copy2(cached, dest)
            return dest

    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if size is None:
        try:
            size = get_total_size(url)
        except Exception:
            size = None

    ok = False
    if size and size > 65536 and workers > 1:
        n = min(workers, max(4, size // 32768))
        bounds = []
        step = (size + n - 1) // n
        s = 0
        while s < size:
            e = min(size - 1, s + step - 1)
            bounds.append((s, e))
            s = e + 1
        tmpdir = dest + ".parts"
        os.makedirs(tmpdir, exist_ok=True)
        part_paths = [os.path.join(tmpdir, "p%04d" % i) for i in range(len(bounds))]

        def get_part(i_be):
            i, (s, e) = i_be
            want = e - s + 1
            pp = part_paths[i]
            for att in range(3):
                subprocess.run(
                    ["curl", "-4", "-sSL", "--connect-timeout", "10", "--max-time", "120",
                     "-r", "%d-%d" % (s, e), "-o", pp, url],
                    capture_output=True, timeout=140
                )
                if os.path.isfile(pp) and os.path.getsize(pp) == want:
                    return True
            return False

        with ThreadPoolExecutor(max_workers=workers) as ex:
            results = list(ex.map(get_part, enumerate(bounds)))
        if all(results):
            tmp_out = dest + ".tmp"
            with open(tmp_out, "wb") as out:
                for pp in part_paths:
                    with open(pp, "rb") as pf:
                        shutil.copyfileobj(pf, out, 1024 * 256)
            if verify(tmp_out, hashes, size):
                os.replace(tmp_out, dest)
                ok = True
        shutil.rmtree(tmpdir, ignore_errors=True)

    if not ok:
        tmp_out = dest + ".full.tmp"
        ok_full = False
        last_msg = ""
        for att in range(5):
            if os.path.exists(tmp_out):
                os.remove(tmp_out)
            r = subprocess.run(
                ["curl", "-4", "-fSL", "--connect-timeout", "15", "--max-time", "300",
                 "--retry", "2", "--retry-all-errors", "-o", tmp_out, url],
                capture_output=True, timeout=320
            )
            if r.returncode == 0 and verify(tmp_out, hashes, size):
                ok_full = True
                break
            last_msg = "rc=%s stderr=%s" % (r.returncode, r.stderr.decode("utf-8", "replace")[-200:])
            if os.path.exists(tmp_out):
                print("  retry %d for %s (got %s bytes, want %s): %s" % (att + 1, os.path.basename(dest), os.path.getsize(tmp_out), size, last_msg), flush=True)
        if not ok_full:
            if os.path.exists(tmp_out):
                os.remove(tmp_out)
            raise RuntimeError("Download/hash verification failed for " + url + " :: " + last_msg)
        os.replace(tmp_out, dest)

    if cached:
        shutil.copy2(dest, cached)
    return dest
