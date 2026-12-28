#!/usr/bin/env python3
"""Keep a crash-safe checkpoint for a batch of browser submissions."""

import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile


STAGES = ("files-ready", "creator-center", "duplicate-check", "upload", "form", "submit", "receipt")


def digest(path):
    sha = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            sha.update(chunk)
    return sha.hexdigest()


def checkpoint(item, stage, observation=None):
    item["checkpoint"] = {"stage": stage, "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    if observation:
        item["checkpoint"]["observation"] = observation


def save(path, data):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=str(path.parent),
                                     prefix="." + path.name + ".", delete=False) as output:
        temporary = Path(output.name)
        try:
            json.dump(data, output, ensure_ascii=False, indent=2)
            output.write("\n")
            output.flush()
            os.fsync(output.fileno())
            os.replace(str(temporary), str(path))
        finally:
            if temporary.exists():
                temporary.unlink()


def run(args):
    path = args.ledger.resolve()
    if args.command == "init":
        words = [word.lower() for word in args.words]
        if any(not re.fullmatch(r"[a-z]+(?:-[a-z]+)*", word) for word in words) or len(set(words)) != len(words):
            raise ValueError("Provide distinct English words")
        if path.exists():
            existing = json.loads(path.read_text(encoding="utf-8"))
            if words != [entry["word"] for entry in existing]:
                raise ValueError("Refusing to replace an existing batch")
            print(path)
            return
        save(path, [{"word": word, "state": "planned"} for word in words])
        print(path)
        return

    items = json.loads(path.read_text(encoding="utf-8"))
    if args.command == "list":
        print(json.dumps(items, ensure_ascii=False, indent=2))
        return
    item = next((entry for entry in items if entry["word"] == args.word.lower()), None)
    if item is None:
        raise ValueError("Word is not in this batch")

    if args.command == "ready":
        if item["state"] not in ("planned", "ready"):
            raise ValueError("A submission is pending or confirmed; retain the original media")
        media = args.file.resolve()
        if media.suffix.lower() != ".mp4" or not media.is_file() or media.stat().st_size == 0:
            raise ValueError("Provide a verified MP4")
        title = args.title.strip()
        if not title or any(entry is not item and entry.get("title") == title for entry in items):
            raise ValueError("Provide a distinct submission title")
        item.update(state="ready", file=str(media), sha256=digest(media), title=title)
        checkpoint(item, "files-ready")
    elif args.command == "checkpoint":
        if item["state"] not in ("ready", "pending"):
            raise ValueError("Only active submissions can record progress")
        observation = " ".join(args.observation.split())
        if not observation or len(observation) > 240:
            raise ValueError("Record a brief observed result or error (1–240 characters)")
        checkpoint(item, args.stage, observation)
    elif args.command == "begin":
        if item["state"] != "ready":
            raise ValueError("Only a ready video can be submitted; reconcile pending items in Bilibili")
        if digest(Path(item["file"])) != item["sha256"]:
            raise ValueError("The MP4 has changed since it was verified")
        item["state"] = "pending"
        checkpoint(item, "submit")
    elif args.command == "confirm":
        if item["state"] not in ("ready", "pending"):
            raise ValueError("Only ready or pending videos can receive a receipt")
        if args.bv and not re.fullmatch(r"BV[0-9A-Za-z]{10}", args.bv):
            raise ValueError("Expected a valid BV identifier")
        item.update(state="submitted", evidence=args.evidence, bv=args.bv, site_status=args.site_status)
        checkpoint(item, "receipt")
    save(path, items)
    print(json.dumps(item, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ledger", type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init").add_argument("words", nargs="+")
    commands.add_parser("list")
    ready = commands.add_parser("ready")
    ready.add_argument("word")
    ready.add_argument("--file", type=Path, required=True)
    ready.add_argument("--title", required=True)
    progress = commands.add_parser("checkpoint")
    progress.add_argument("word")
    progress.add_argument("stage", choices=STAGES)
    progress.add_argument("--observation", required=True)
    commands.add_parser("begin").add_argument("word")
    confirmed = commands.add_parser("confirm")
    confirmed.add_argument("word")
    confirmed.add_argument("--evidence", choices=("success-page", "matching-management-entry"), required=True)
    confirmed.add_argument("--bv")
    confirmed.add_argument("--site-status")
    args = parser.parse_args()
    try:
        args.ledger.parent.mkdir(parents=True, exist_ok=True)
        with args.ledger.with_suffix(".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            run(args)
    except (OSError, ValueError) as exc:
        parser.exit(1, str(exc) + "\n")


if __name__ == "__main__":
    main()
