"""Filesystem mirrors for uploaded project documents and interview turns."""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from pathlib import Path


_SAFE_COMPONENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,159}\Z")


def _component(value: str) -> str:
    value = str(value)
    if not _SAFE_COMPONENT.fullmatch(value) or value in {".", ".."}:
        raise ValueError("Unsafe filesystem record identifier")
    return value


def _atomic_write(path: Path, data: bytes) -> None:
    directories = []
    current = path.parent
    while current != Path("runtime") and current != current.parent:
        directories.append(current)
        current = current.parent
    for directory in reversed(directories):
        directory.mkdir(mode=0o700, exist_ok=True)
        try:
            os.chmod(directory, 0o700)
        except OSError:
            pass
    fd, temporary = tempfile.mkstemp(prefix=".write-", dir=path.parent)
    try:
        try:
            os.fchmod(fd, 0o600)
        except (AttributeError, OSError):
            pass
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def store_project_document(project_id: str, document_id: str, content: bytes) -> Path:
    """Keep one byte-identical document copy per project and content digest."""
    project = _component(project_id)
    digest = _component(document_id)
    path = Path("runtime") / "project_documents" / project / digest
    if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        _atomic_write(path, content)
    else:
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    return path


def upsert_conversation_turn(record: dict) -> Path:
    """Write one interview JSONL file, replacing a matching turn_id on retry."""
    user_id = _component(record["user_id"])
    project_id = _component(record["project_id"])
    document_id = _component(record["document_id"])
    interviews_id = _component(record["interviews_id"])
    turn_id = _component(record["turn_id"])
    path = (Path("runtime") / "conversations" / user_id / project_id /
            document_id / f"{interviews_id}.jsonl")
    ordered = {
        "schema_version": record["schema_version"],
        "user_id": user_id,
        "project_id": project_id,
        "document_id": document_id,
        "interviews_id": interviews_id,
        "question_id": record["question_id"],
        "question": record["question"],
        "answer": record["answer"],
        "evaluation": record["evaluation"],
        "answered_at": record["answered_at"],
        "turn_id": turn_id,
    }
    lines = []
    if path.exists():
        lines = [line for line in path.read_bytes().splitlines() if line.strip()]
    encoded = json.dumps(ordered, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    replacement = []
    found = False
    for line in lines:
        try:
            existing = json.loads(line)
        except (json.JSONDecodeError, UnicodeDecodeError):
            replacement.append(line)
            continue
        if existing.get("turn_id") == turn_id:
            if not found:
                replacement.append(encoded)
                found = True
        else:
            replacement.append(line)
    if not found:
        replacement.append(encoded)
    _atomic_write(path, b"\n".join(replacement) + b"\n")
    return path


def migrate_conversation_user_id(old_user_id: str, new_user_id: str) -> None:
    """Move historical JSONL files when a legacy Cognito key becomes a student ID."""
    old_user_id = _component(old_user_id)
    new_user_id = _component(new_user_id)
    if old_user_id == new_user_id:
        return
    source_root = Path("runtime") / "conversations" / old_user_id
    if not source_root.exists():
        return
    destination_root = Path("runtime") / "conversations" / new_user_id
    for source in source_root.rglob("*.jsonl"):
        destination = destination_root / source.relative_to(source_root)
        destination.parent.mkdir(parents=True, exist_ok=True)
        records = []
        for path in (source, destination):
            if path.exists():
                for line in path.read_text(encoding="utf-8").splitlines():
                    if not line.strip():
                        continue
                    record = json.loads(line)
                    record["user_id"] = new_user_id
                    records.append(record)
        by_turn = {}
        for record in records:
            by_turn[record["turn_id"]] = record
        lines = [json.dumps(record, ensure_ascii=False, separators=(",", ":"))
                 for record in by_turn.values()]
        _atomic_write(destination, ("\n".join(lines) + "\n").encode("utf-8"))
        if source != destination:
            source.unlink()
    for directory in sorted(source_root.rglob("*"), reverse=True):
        if directory.is_dir():
            try:
                directory.rmdir()
            except OSError:
                pass
    try:
        source_root.rmdir()
    except OSError:
        pass
