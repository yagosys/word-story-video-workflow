#!/usr/bin/env python3
"""Reconcile exact SOCKS5 grants for online, tagged Codex Cloud nodes."""

import argparse
import fcntl
import ipaddress
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile


TAG = "tag:codex-cloud"
COMMENT = "Verified Codex Cloud SOCKS5"
TAILNET = ipaddress.IPv4Network("100.64.0.0/10")


def run(*command):
    return subprocess.check_output(command, timeout=10, universal_newlines=True,
                                   env=dict(os.environ, LC_ALL="C"))


def tailnet_ip(value):
    address = ipaddress.IPv4Address(value)
    if address not in TAILNET:
        raise ValueError("Expected a Tailscale IPv4 address")
    return str(address)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, data, before=None):
    details = path.stat() if path.exists() else None
    if path.is_symlink() or (details is not None and not stat.S_ISREG(details.st_mode)):
        raise ValueError("Expected a regular file: " + str(path))
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=str(path.parent),
                                     prefix="." + path.name + ".", delete=False) as staged:
        temporary = Path(staged.name)
        try:
            if details:
                os.fchown(staged.fileno(), details.st_uid, details.st_gid)
                os.fchmod(staged.fileno(), stat.S_IMODE(details.st_mode))
            json.dump(data, staged, indent=2, ensure_ascii=False)
            staged.write("\n")
            staged.flush()
            os.fsync(staged.fileno())
            if before is not None and path.read_text(encoding="utf-8") != before:
                raise RuntimeError("Allowlist was edited during the update")
            os.replace(str(temporary), str(path))
        finally:
            if temporary.exists():
                temporary.unlink()


def peer_addresses(status, online=True):
    return {
        tailnet_ip(value)
        for peer in (status.get("Peer") or {}).values()
        if TAG in (peer.get("Tags") or []) and (peer.get("Online") or not online)
        for value in (peer.get("TailscaleIPs") or [])
        if ":" not in value
    }


def firewall_addresses(destination):
    if "Status: active" not in run("ufw", "status").splitlines():
        raise RuntimeError("UFW is inactive")
    v4 = [line for line in run("iptables", "-S", "ufw-user-input").splitlines()
          if " -i tailscale0 " in line]
    v6 = [line for line in run("ip6tables", "-S", "ufw6-user-input").splitlines()
          if " -i tailscale0 " in line]
    if v4[-1:] != ["-A ufw-user-input -i tailscale0 -j DROP"] or \
            v6 != ["-A ufw6-user-input -i tailscale0 -j DROP"]:
        raise RuntimeError("Expected Tailnet deny guards are missing")
    pattern = re.compile(r"-A ufw-user-input -s ([\d.]+)/32 -d " + re.escape(destination) +
                         r"/32 -i tailscale0 -p tcp -m tcp --dport 6007 -j ACCEPT")
    result = set()
    for line in v4[:-1]:
        match = pattern.fullmatch(line)
        if not match:
            raise RuntimeError("Unexpected existing Tailnet firewall rule")
        result.add(tailnet_ip(match[1]))
    if len(result) != len(v4) - 1:
        raise RuntimeError("Duplicate Tailnet firewall rules")
    return result


def proxy_entries(addresses):
    return {value for ip in addresses for value in (ip + "/32", "::ffff:" + ip + "/128")}


def change_rule(action, source, destination):
    command = ("insert", "1") if action == "add" else ("--force", "delete")
    run("ufw", *command, "allow", "in", "on", "tailscale0", "from", source, "to",
        destination, "port", "6007", "proto", "tcp", "comment", COMMENT)


def reconcile(config, state_path, adopt):
    destination = tailnet_ip(config["destination"])
    allowlist = Path(config["allowlist"])
    state = read_json(state_path) if state_path.exists() else {"addresses": [], "entries": []}
    owned = {tailnet_ip(value) for value in state["addresses"]}
    owned_entries = set(state["entries"])
    if not owned_entries <= proxy_entries(owned):
        raise ValueError("Ownership state contains unrelated entries")

    prefs = json.loads(run("tailscale", "debug", "prefs"))
    if prefs.get("NetfilterMode") != 0 or prefs.get("ShieldsUp") is not False:
        raise RuntimeError("Expected UFW-only Tailscale filtering with shields down")
    status = json.loads(run("tailscale", "status", "--json"))
    if destination not in (status.get("TailscaleIPs") or []):
        raise RuntimeError("Configured destination is not a local Tailnet address")
    active = firewall_addresses(destination)
    if adopt and (not adopt <= active or not adopt <= peer_addresses(status, online=False)):
        raise RuntimeError("Existing rule is not associated with a tagged Codex peer")
    owned |= adopt
    if not active <= owned:
        raise RuntimeError("Unmanaged existing Tailnet rules; review before adopting them")

    previous = allowlist.read_text(encoding="utf-8")
    entries = json.loads(previous)
    if not isinstance(entries, list) or not all(isinstance(value, str) for value in entries):
        raise ValueError("Expected a proxy allowlist containing an array of strings")
    owned_entries |= proxy_entries(adopt) & set(entries)
    desired = peer_addresses(status) if status.get("BackendState") == "Running" else set()
    keep = proxy_entries(desired)
    added = keep - set(entries)
    working_state = {"addresses": sorted(owned | desired), "entries": sorted(owned_entries | added)}
    if working_state != state:
        write_json(state_path, working_state)
    for ip in sorted(active - desired):
        change_rule("delete", ip, destination)
    updated = [value for value in entries if value not in owned_entries or value in keep] + sorted(added)
    if updated != entries:
        write_json(allowlist, updated, before=previous)
    for ip in sorted(desired - active):
        change_rule("add", ip, destination)
    if firewall_addresses(destination) != desired:
        raise RuntimeError("Live UFW rules do not match the desired Codex peers")
    final_state = {"addresses": sorted(desired), "entries": sorted((owned_entries | added) & keep)}
    if final_state != working_state:
        write_json(state_path, final_state)
    if active != desired or updated != entries:
        print("Reconciled {} online Codex Cloud peer(s).".format(len(desired)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--adopt", action="append", type=tailnet_ip, default=[])
    args = parser.parse_args()
    with args.state.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        reconcile(read_json(args.config), args.state, set(args.adopt))


if __name__ == "__main__":
    main()
