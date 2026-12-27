#!/usr/bin/env python3
"""Open an isolated desktop Chromium through the managed Cloud TCP proxy."""

import argparse
import fcntl
import http.client
import ipaddress
import json
import os
from pathlib import Path
import select
import shutil
import socket
import socketserver
import subprocess
import sys
import time


HOME = "https://www.bilibili.com/"
DOMAINS = ("bilibili.com", "hdslb.com", "bilivideo.com")
SOCKS_REJECTED = b"\x05\x02\x00\x01\x00\x00\x00\x00\x00\x00"


def validate_target(value):
    host, _, port = (value or "").rpartition(":")
    if port != "6007" or ipaddress.IPv4Address(host) not in ipaddress.IPv4Network("100.64.0.0/10"):
        raise ValueError("BILIBILI_SOCKS_TARGET must be the proxy's Tailnet IPv4 address and port 6007")
    return value


def exact(sock, size):
    data = bytearray()
    while len(data) < size:
        chunk = sock.recv(size - len(data))
        if not chunk:
            raise EOFError("SOCKS connection closed")
        data.extend(chunk)
    return bytes(data)


class Handler(socketserver.BaseRequestHandler):
    def handle(self):
        try:
            self.forward()
        except (OSError, EOFError, ValueError, KeyError, http.client.HTTPException):
            return

    def forward(self):
        client = self.request
        client.settimeout(20)
        greeting = exact(client, 2)
        if greeting[0] != 5 or 0 not in exact(client, greeting[1]):
            client.sendall(b"\x05\xff")
            return
        client.sendall(b"\x05\x00")
        header = exact(client, 4)
        if header != b"\x05\x01\x00\x03":
            client.sendall(SOCKS_REJECTED)
            return
        length = exact(client, 1)
        name = exact(client, length[0])
        host = name.decode("ascii").lower().rstrip(".")
        port = exact(client, 2)
        if int.from_bytes(port, "big") not in (80, 443) or not any(
                host == domain or host.endswith("." + domain) for domain in DOMAINS):
            client.sendall(SOCKS_REJECTED)
            return
        with socket.create_connection(("proxy", 8088), timeout=12) as upstream:
            target = self.server.target
            upstream.sendall(("CONNECT {0} HTTP/1.1\r\nHost: {0}\r\n\r\n".format(target)).encode("ascii"))
            response = http.client.HTTPResponse(upstream, method="CONNECT")
            response.begin()
            status = response.status
            response.close()
            if status != 200:
                client.sendall(SOCKS_REJECTED)
                return
            upstream.sendall(b"\x05\x01\x00")
            if exact(upstream, 2) != b"\x05\x00":
                client.sendall(SOCKS_REJECTED)
                return
            upstream.sendall(header + length + name + port)
            reply = exact(upstream, 4)
            if reply[3] == 3:
                size = exact(upstream, 1)
                reply += size + exact(upstream, size[0] + 2)
            else:
                reply += exact(upstream, {1: 6, 4: 18}[reply[3]])
            client.sendall(reply)
            if reply[1] != 0:
                return
            upstream.settimeout(60)
            client.settimeout(60)
            peers = {client: upstream, upstream: client}
            while True:
                readable, _, _ = select.select(list(peers), [], [], 180)
                if not readable:
                    return
                for sock in readable:
                    chunk = sock.recv(65536)
                    if not chunk:
                        return
                    peers[sock].sendall(chunk)


class Relay(socketserver.ThreadingTCPServer):
    daemon_threads = True


def serve(target, directory):
    with Relay(("127.0.0.1", 0), Handler) as server:
        server.target = target
        (directory / "relay.json").write_text(json.dumps({"port": server.server_address[1],
                                                         "pid": os.getpid(), "target": target}))
        server.serve_forever()


def command_has(pid, value):
    try:
        return os.fsencode(value) in (Path("/proc") / str(pid) / "cmdline").read_bytes().split(b"\0")
    except OSError:
        return False


def start_relay(target, directory):
    status = directory / "relay.json"
    if status.exists():
        previous = json.loads(status.read_text())
        if command_has(previous["pid"], "--serve") and command_has(previous["pid"], str(directory)):
            if previous["target"] != target:
                raise RuntimeError("The existing relay uses a different target; use a different state directory")
            return previous["port"]
        status.unlink()
    with (directory / "relay.log").open("ab") as log:
        process = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--serve",
                                    "--target", target, "--state-dir", str(directory)],
                                   stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
    for _ in range(40):
        if status.exists():
            try:
                return json.loads(status.read_text())["port"]
            except json.JSONDecodeError:
                pass
        if process.poll() is not None:
            break
        time.sleep(0.1)
    raise RuntimeError("Local SOCKS relay did not start")


def web_check(port, wait):
    deadline = time.monotonic() + wait
    while True:
        probe = subprocess.run(["curl", "--noproxy", "", "--proxy", "socks5h://127.0.0.1:" + str(port),
                                "-fsSI", "--max-time", "10", "-o", "/dev/null", "-w", "%{http_code}", HOME],
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, universal_newlines=True)
        if probe.returncode == 0 and probe.stdout == "200":
            print("Bilibili homepage through managed Tailnet SOCKS5: HTTP 200", flush=True)
            return
        if time.monotonic() >= deadline:
            raise RuntimeError("Bilibili via the Tailnet proxy is not ready (HTTP {})".format(probe.stdout or "000"))
        time.sleep(3)


def desktop_environment():
    env = os.environ.copy()
    for line in subprocess.check_output(["ps", "-eo", "uid,pid,comm"], universal_newlines=True).splitlines():
        columns = line.split()
        if len(columns) != 3 or columns[0] != str(os.getuid()) or columns[2] not in ("xfce4-session", "xfwm4"):
            continue
        try:
            session = (Path("/proc") / columns[1] / "environ").read_bytes().split(b"\0")
        except OSError:
            continue
        for item in session:
            key, separator, value = item.partition(b"=")
            if separator and key in (b"DISPLAY", b"XAUTHORITY", b"XDG_RUNTIME_DIR", b"DBUS_SESSION_BUS_ADDRESS"):
                env.setdefault(os.fsdecode(key), os.fsdecode(value))
        if env.get("DISPLAY"):
            break
    if not env.get("DISPLAY"):
        raise RuntimeError("Start the Codex Cloud Desktop before launching Chromium")
    return env


def open_browser(directory, port):
    profile = "--user-data-dir=" + str(directory / "browser-profile")
    proxy = "--proxy-server=socks5://127.0.0.1:" + str(port)
    pid_path = directory / "browser.pid"
    if pid_path.exists() and command_has(int(pid_path.read_text()), profile):
        if not command_has(int(pid_path.read_text()), proxy):
            raise RuntimeError("Close the dedicated Chromium window after a relay restart, then run this command again")
        print("Proxy Chromium is already open on the Cloud Desktop.")
        return
    chromium = shutil.which("chromium") or shutil.which("google-chrome")
    if not chromium:
        raise RuntimeError("No desktop Chromium executable is available")
    with (directory / "browser.log").open("ab") as log:
        process = subprocess.Popen([chromium, profile, proxy, "--no-first-run", "--no-default-browser-check",
                                    "--disable-background-networking", "--disable-component-update", HOME],
                                   stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                   env=desktop_environment(), start_new_session=True)
    pid_path.write_text(str(process.pid))
    time.sleep(2)
    if process.poll() is not None:
        raise RuntimeError("Desktop Chromium could not start; see browser.log in the state directory")
    print("Proxy Chromium opened on the Cloud Desktop. Use this window for Bilibili.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", default=os.environ.get("BILIBILI_SOCKS_TARGET"))
    parser.add_argument("--state-dir", type=Path, default=Path(".bilibili-browser"))
    parser.add_argument("--wait", type=int, default=75)
    parser.add_argument("--check-only", action="store_true")
    parser.add_argument("--serve", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        target = validate_target(args.target)
        directory = args.state_dir.resolve()
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        if directory.stat().st_mode & 0o077:
            raise ValueError("The browser state directory must be private (mode 0700)")
        if args.serve:
            serve(target, directory)
            return
        with (directory / "startup.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            port = start_relay(target, directory)
            web_check(port, args.wait)
            if not args.check_only:
                open_browser(directory, port)
    except (OSError, ValueError, RuntimeError) as error:
        parser.exit(1, str(error) + "\n")


if __name__ == "__main__":
    main()
