"""Export Jenkins API counters and Immich output age only on the Compose bridge."""
import ipaddress
import json
import os
import sys
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

NETWORK = ipaddress.ip_network("172.18.0.0/16")
ROOT = (Path(os.environ.get("DATA_ROOT") or "/srv/appdata") / "immich/assets/encoded-video").resolve()
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def jenkins():
    def query(path):
        with OPENER.open("http://127.0.0.1:8085/" + path, timeout=2) as r:
            return json.load(r)
    executors = query("computer/api/json?tree=busyExecutors,totalExecutors")
    queue = query("queue/api/json?tree=items[id]")
    jobs = query("api/json?tree=jobs[color]")
    return {
        "jenkins_executors_total_count": int(executors["totalExecutors"]),
        "jenkins_executors_busy": int(executors["busyExecutors"]),
        "jenkins_queue_size": len(queue["items"]),
        "jenkins_jobs_count": len(jobs["jobs"]),
        "jenkins_jobs_failing": sum(job.get("color") == "red" for job in jobs["jobs"]),
    }


def immich():
    now = time.time()
    boot = now - float(Path("/proc/uptime").read_text().split()[0])
    hz = os.sysconf("SC_CLK_TCK")
    ages = []
    errors = 0
    for comm in Path("/proc").glob("[0-9]*/comm"):
        try:
            if comm.read_bytes().strip() != b"ffmpeg":
                continue
            proc = comm.parent
            args = (proc / "cmdline").read_bytes().rstrip(b"\0").split(b"\0")
            if not args[-1].startswith(b"/data/encoded-video/"):
                continue
            output = (ROOT / os.fsdecode(args[-1][len(b"/data/encoded-video/"):])).resolve()
            if not output.is_relative_to(ROOT):
                continue
            started = boot + int((proc / "stat").read_text().rsplit(")",1)[1].split()[19]) / hz
            try:
                changed = max(started, output.stat().st_mtime)
            except FileNotFoundError:
                changed = started
            ages.append(max(0, now - changed))
        except (FileNotFoundError, ProcessLookupError):
            continue
        except (OSError, ValueError, IndexError):
            errors += 1
    return {"beelink_immich_active_encoders": len(ages),
            "beelink_immich_oldest_output_age_seconds": int(max(ages, default=0)),
            "beelink_immich_probe_errors": errors}


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(4)
        super().setup()

    def log_message(self, *args):
        pass

    def do_GET(self):
        if ipaddress.ip_address(self.client_address[0]) not in NETWORK:
            return self.send_error(403)
        fetch = {"/metrics": immich, "/jenkins": jenkins}.get(self.path)
        if not fetch:
            return self.send_error(404)
        try:
            values = fetch()
            body = "".join(f"# TYPE {k} gauge\n{k} {v}\n" for k, v in values.items()).encode()
        except Exception as exc:
            print(type(exc).__name__, file=sys.stderr, flush=True)
            return self.send_error(503)
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    HTTPServer(("172.18.0.1", 9399), Handler).serve_forever()
