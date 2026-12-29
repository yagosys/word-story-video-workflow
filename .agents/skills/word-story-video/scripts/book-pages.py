#!/usr/bin/env python3
"""Track the next body page and read it from a user-provided PDF."""

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile


def save(path, state):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as output:
        temporary = Path(output.name)
        try:
            json.dump(state, output, ensure_ascii=False, indent=2)
            output.write("\n")
            output.flush()
            os.fsync(output.fileno())
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def digest(path):
    checksum = hashlib.sha256()
    with path.open("rb") as pdf:
        for block in iter(lambda: pdf.read(1024 * 1024), b""):
            checksum.update(block)
    return checksum.hexdigest()


def open_pdf(path):
    try:
        from pypdf import PdfReader
        from pypdf.errors import PyPdfError
    except ImportError as exc:
        raise ValueError("Use a Python environment with pypdf installed to read the PDF.") from exc

    try:
        reader = PdfReader(path)
        if reader.is_encrypted:
            raise ValueError("Provide an unlocked copy of the PDF you can read.")
        return reader
    except PyPdfError as exc:
        raise ValueError(f"Could not read the PDF: {exc}") from exc


def run(args, path):
    if args.command == "init":
        if path.exists():
            raise ValueError("This progress file already exists. Use status to resume it.")
        state = {"book": args.book, "edition": args.edition, "source": None, "pages": []}
        save(path, state)
        return state

    state = json.loads(path.read_text(encoding="utf-8"))
    page = len(state["pages"]) + 1
    previous_words = {word for entry in state["pages"] for word in entry["words"]}
    source = state["source"]

    if args.command == "status":
        return {**state, "next_body_page": page}

    if args.command == "attach":
        pdf = args.pdf.resolve()
        if pdf.suffix.lower() != ".pdf":
            raise ValueError("Provide a local PDF with fixed pages.")
        sha256 = digest(pdf)
        if source and (sha256 != source["sha256"] or args.body_start != source["body_start"]):
            raise ValueError("This series already uses a different PDF or body offset. Use a separate progress file.")
        page_count = len(open_pdf(pdf).pages)
        if not 1 <= args.body_start <= page_count:
            raise ValueError("The first body page must be within the physical PDF pages, counted from 1.")
        state["source"] = {"pdf": str(pdf), "sha256": sha256, "body_start": args.body_start, "page_count": page_count}
        save(path, state)
        return {**state, "next_body_page": page}

    if args.command == "next":
        if not source:
            raise ValueError(f"Attach a PDF for this edition before reading body page {page}.")
        pdf = Path(source["pdf"])
        if digest(pdf) != source["sha256"]:
            raise ValueError("The attached PDF changed. Restore the original or use a separate progress file.")
        pdf_page = source["body_start"] + page - 1
        if pdf_page > source["page_count"]:
            return {"end_of_pdf": True, "body_page": page}
        content = open_pdf(pdf).pages[pdf_page - 1].extract_text().strip()
        if not content:
            raise ValueError(f"No text on PDF page {pdf_page}. Inspect the page or provide its text before finishing it.")
        return {"body_page": page, "pdf_page": pdf_page, "previous_words": sorted(previous_words), "text": content}

    if args.page != page:
        raise ValueError(f"Expected body page {page}. Read current progress before finishing another page.")
    words = [word.lower() for word in (args.words or [])]
    if any(not re.fullmatch(r"[a-z]+(?:-[a-z]+)*", word) for word in words):
        raise ValueError("Record English headwords as standalone words.")
    if len(set(words)) != len(words) or previous_words.intersection(words):
        raise ValueError("Record distinct headwords that have not been selected before.")
    entry = {"body_page": page, "words": words}
    if source:
        pdf_page = source["body_start"] + page - 1
        if pdf_page > source["page_count"]:
            raise ValueError("This body page is beyond the end of the PDF.")
        entry["pdf_page"] = pdf_page
    if args.skip is not None:
        if not args.skip.strip():
            raise ValueError("Record why this page was skipped.")
        entry["skipped"] = args.skip.strip()
    if args.note:
        entry["note"] = args.note
    state["pages"].append(entry)
    save(path, state)
    return {"completed": entry, "next_body_page": page + 1}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("progress", type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init")
    init.add_argument("--book", required=True)
    init.add_argument("--edition", required=True)
    attach = commands.add_parser("attach")
    attach.add_argument("pdf", type=Path)
    attach.add_argument("--body-start", type=int, required=True)
    commands.add_parser("status")
    commands.add_parser("next")
    finish = commands.add_parser("finish")
    finish.add_argument("page", type=int)
    selection = finish.add_mutually_exclusive_group(required=True)
    selection.add_argument("--words", nargs="+")
    selection.add_argument("--skip", metavar="REASON")
    finish.add_argument("--note")

    args = parser.parse_args()
    path = args.progress.resolve()
    try:
        with path.with_suffix(path.suffix + ".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            result = run(args, path)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
