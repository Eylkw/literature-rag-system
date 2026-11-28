import json
import os
import hashlib
import hmac
import queue
import re
import shutil
import sqlite3
import sys
import threading
import time
import uuid
from io import BytesIO
from pathlib import Path
from urllib.parse import urlparse

import pymupdf
from dotenv import load_dotenv
from flask import Flask, g, has_request_context, jsonify, request, send_file

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

load_dotenv(ROOT / ".env")

from pageindex import PageIndexClient


DEFAULT_WORKSPACE = ROOT / "workspace"
DEFAULT_UPLOAD_DIR = ROOT / "uploads"
HIDDEN_INDEX = "_hidden.json"
ACCEPTANCE_BASELINE_INDEX = "_acceptance_baseline.json"
JOBS_INDEX = "_jobs.json"
AUDIT_LOG = "_audit_log.jsonl"
USERS_INDEX = "_users.json"
SESSIONS_INDEX = "_sessions.json"
METADATA_DB_NAME = "_metadata.db"
CONTROLLED_FILES_DIR = "_files"
INDEX_SCHEMA_VERSION = 1
DEFAULT_PROJECT_ID = "default"
SESSION_TTL_SECONDS = 12 * 60 * 60
MANUAL_RESEARCH_CASES_PATH = ROOT / "backend" / "manual_research_cases.json"
ALLOWED_EXTENSIONS = {".pdf", ".md", ".markdown"}
MAX_UPLOAD_BYTES = int(os.getenv("PAGEINDEX_MAX_UPLOAD_MB", "100")) * 1024 * 1024
PAGE_RANGE_RE = re.compile(r"^\s*\d+\s*(?:-\s*\d+\s*)?(?:,\s*\d+\s*(?:-\s*\d+\s*)?)*$")
TERM_RE = re.compile(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]+")
QUERY_EXPANSION_GROUPS = (
    ("ai", "人工智能", "机器学习", "深度学习", "大模型", "生成式人工智能", "生成式ai", "aigc", "llm"),
    ("大模型", "llm", "large language model", "生成式人工智能", "生成式ai", "aigc"),
    ("ocr", "文字识别", "光学字符识别", "扫描件", "图片型pdf"),
    ("数字孪生", "digital twin", "孪生系统", "孪生平台"),
    ("数据要素", "数据资产", "数据资源", "数据流通", "数据交易", "数据治理"),
    ("数据分析", "数据洞察", "商业智能", "bi", "数据挖掘"),
    ("知识库", "文献库", "知识管理", "企业知识管理"),
)
TRUE_QUERY_VALUES = {"1", "true", "yes"}
MAX_EMPTY_PAGE_RANGES_IN_SUMMARY = 24
DEFAULT_MAX_JOB_ATTEMPTS = 3
TERMINAL_JOB_STATUSES = {"completed", "failed"}
ACTIVE_JOB_STATUSES = {"queued", "indexing"}
OCR_REVIEW_STATUSES = {"pending", "accepted", "needs_reindex"}
OCR_REVIEW_LABELS = {
    "pending": "OCR待抽样复核",
    "accepted": "OCR已抽样复核",
    "needs_reindex": "OCR需重做",
}
INDEX_STATUS_LABELS = {
    "ready": "索引可用",
    "missing": "索引文件缺失",
    "superseded": "已被新版替代",
    "needs_reindex": "需要重新索引",
}
METADATA_CORE_FIELDS = (
    "type",
    "doc_name",
    "doc_description",
    "path",
    "source_path",
    "managed_file_path",
    "storage_backend",
    "storage_key",
    "storage_status",
    "original_filename",
    "project_id",
    "owner_user_id",
    "visibility",
    "page_count",
    "line_count",
    "file_hash",
    "file_size",
    "text_source",
    "index_schema_version",
    "index_version",
    "index_status",
    "index_status_label",
    "indexed_at",
    "lineage_root_doc_id",
    "previous_doc_id",
    "superseded_by_doc_id",
)
METADATA_BUSINESS_FIELDS = (
    "source",
    "tags",
    "uploader",
    "business_category",
    "business_status",
)
METADATA_UPDATE_FIELDS = (
    "doc_name",
    "doc_description",
    *METADATA_BUSINESS_FIELDS,
)


def _json_error(message, status=400):
    return jsonify({"error": message}), status


def _read_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _write_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _audit_log_path(workspace):
    return Path(workspace) / AUDIT_LOG


def _users_path(workspace):
    return Path(workspace) / USERS_INDEX


def _sessions_path(workspace):
    return Path(workspace) / SESSIONS_INDEX


def _default_project_id():
    return os.getenv("PAGEINDEX_DEFAULT_PROJECT_ID", DEFAULT_PROJECT_ID).strip() or DEFAULT_PROJECT_ID


def _truthy_env(name):
    return os.getenv(name, "").strip().lower() in TRUE_QUERY_VALUES


def _hash_password(password, salt=None):
    salt = salt or uuid.uuid4().hex
    digest = hashlib.pbkdf2_hmac("sha256", str(password or "").encode("utf-8"), salt.encode("utf-8"), 120000)
    return f"pbkdf2_sha256${salt}${digest.hex()}"


def _verify_password(password, password_hash):
    password_hash = str(password_hash or "")
    if not password_hash.startswith("pbkdf2_sha256$"):
        return False
    try:
        _algo, salt, expected = password_hash.split("$", 2)
    except ValueError:
        return False
    return hmac.compare_digest(_hash_password(password, salt), f"pbkdf2_sha256${salt}${expected}")


def _normalize_project_ids(value):
    if value is None or value == "":
        return [_default_project_id()]
    if isinstance(value, str):
        raw_items = re.split(r"[,，\s]+", value)
    elif isinstance(value, list):
        raw_items = value
    else:
        raw_items = [value]
    project_ids = []
    seen = set()
    for item in raw_items:
        project_id = re.sub(r"[^A-Za-z0-9_.-]+", "-", str(item or "").strip())[:80]
        if not project_id or project_id in seen:
            continue
        seen.add(project_id)
        project_ids.append(project_id)
    return project_ids or [_default_project_id()]


def _identity_store_template():
    project_ids = _normalize_project_ids(os.getenv("PAGEINDEX_ADMIN_PROJECTS") or _default_project_id())
    default_project = os.getenv("PAGEINDEX_ADMIN_DEFAULT_PROJECT", "").strip() or project_ids[0]
    if default_project not in project_ids:
        project_ids.insert(0, default_project)
    username = os.getenv("PAGEINDEX_ADMIN_USER", "admin").strip() or "admin"
    password = os.getenv("PAGEINDEX_ADMIN_PASSWORD", "admin")
    return {
        "users": [
            {
                "user_id": username,
                "username": username,
                "password_hash": _hash_password(password),
                "role": "admin",
                "project_ids": project_ids,
                "default_project_id": default_project,
            }
        ],
        "projects": [
            {"project_id": project_id, "name": "默认项目" if project_id == _default_project_id() else project_id}
            for project_id in project_ids
        ],
    }


def _load_identity_store(workspace):
    path = _users_path(workspace)
    if not path.exists():
        data = _identity_store_template()
        _write_json(path, data)
        return data
    try:
        data = _read_json(path)
    except (json.JSONDecodeError, OSError):
        data = _identity_store_template()
    if not isinstance(data, dict):
        data = _identity_store_template()
    data.setdefault("users", [])
    data.setdefault("projects", [])
    changed = False
    for user in data["users"]:
        if not isinstance(user, dict):
            continue
        if user.get("password") and not user.get("password_hash"):
            user["password_hash"] = _hash_password(user.pop("password"))
            changed = True
        user["project_ids"] = _normalize_project_ids(user.get("project_ids"))
        user.setdefault("default_project_id", user["project_ids"][0])
        if user["default_project_id"] not in user["project_ids"]:
            user["default_project_id"] = user["project_ids"][0]
            changed = True
        user.setdefault("role", "member")
    known_projects = {project.get("project_id") for project in data["projects"] if isinstance(project, dict)}
    for user in data["users"]:
        if not isinstance(user, dict):
            continue
        for project_id in user.get("project_ids") or []:
            if project_id not in known_projects:
                data["projects"].append({"project_id": project_id, "name": project_id})
                known_projects.add(project_id)
                changed = True
    if changed:
        _write_json(path, data)
    return data


def _project_summary(store, project_ids=None):
    allowed = set(project_ids or []) if project_ids is not None else None
    projects = []
    for project in store.get("projects") or []:
        if not isinstance(project, dict):
            continue
        project_id = project.get("project_id") or _default_project_id()
        if allowed is not None and project_id not in allowed:
            continue
        projects.append({"project_id": project_id, "name": project.get("name") or project_id})
    return projects


def _find_user(store, username):
    username = str(username or "").strip()
    for user in store.get("users") or []:
        if isinstance(user, dict) and str(user.get("username") or user.get("user_id") or "") == username:
            return user
    return None


def _load_sessions(workspace):
    path = _sessions_path(workspace)
    if not path.exists():
        return {}
    try:
        data = _read_json(path)
    except (json.JSONDecodeError, OSError):
        return {}
    return data if isinstance(data, dict) else {}


def _save_sessions(workspace, sessions):
    _write_json(_sessions_path(workspace), sessions)


def _create_session(workspace, user, project_id=None):
    sessions = _load_sessions(workspace)
    now = time.time()
    for token, session in list(sessions.items()):
        if not isinstance(session, dict) or float(session.get("expires_at") or 0) < now:
            sessions.pop(token, None)
    user_project_ids = _normalize_project_ids(user.get("project_ids"))
    active_project = project_id if project_id in user_project_ids else user.get("default_project_id") or user_project_ids[0]
    token = uuid.uuid4().hex + uuid.uuid4().hex
    sessions[token] = {
        "token": token,
        "user_id": user.get("user_id") or user.get("username"),
        "username": user.get("username") or user.get("user_id"),
        "role": user.get("role") or "member",
        "project_ids": user_project_ids,
        "active_project_id": active_project,
        "created_at": now,
        "expires_at": now + SESSION_TTL_SECONDS,
    }
    _save_sessions(workspace, sessions)
    return sessions[token]


def _session_identity(workspace, token):
    if not token:
        return None
    sessions = _load_sessions(workspace)
    session = sessions.get(token)
    if not isinstance(session, dict):
        return None
    if float(session.get("expires_at") or 0) < time.time():
        sessions.pop(token, None)
        _save_sessions(workspace, sessions)
        return None
    return {
        "user_id": session.get("user_id") or session.get("username"),
        "username": session.get("username") or session.get("user_id"),
        "role": session.get("role") or "member",
        "project_ids": _normalize_project_ids(session.get("project_ids")),
        "default_project_id": session.get("active_project_id") or _default_project_id(),
        "auth_type": "session",
        "project_scope_enforced": True,
    }


def _public_identity():
    return {
        "user_id": "anonymous",
        "username": "anonymous",
        "role": "admin",
        "project_ids": None,
        "default_project_id": _default_project_id(),
        "auth_type": "none",
        "project_scope_enforced": False,
    }


def _api_token_identity():
    return {
        "user_id": "api-token",
        "username": "api-token",
        "role": "admin",
        "project_ids": None,
        "default_project_id": _default_project_id(),
        "auth_type": "api_token",
        "project_scope_enforced": False,
    }


def _request_identity():
    if has_request_context():
        return getattr(g, "identity", None) or _public_identity()
    return _public_identity()


def _extract_bearer_token():
    if not has_request_context():
        return ""
    auth = request.headers.get("Authorization", "")
    return auth.removeprefix("Bearer ").strip() if auth.startswith("Bearer ") else ""


def _extract_session_token():
    if not has_request_context():
        return ""
    return request.headers.get("X-Session-Token", "").strip() or request.args.get("session_token", "").strip() or _extract_bearer_token()


def _requested_project_id():
    if not has_request_context():
        return ""
    raw_project_id = request.headers.get("X-Project-ID", "") or request.args.get("project_id", "")
    if not raw_project_id:
        return ""
    return _normalize_project_ids(str(raw_project_id))[0]


def _request_actor():
    if not has_request_context():
        return "system"
    identity = _request_identity()
    return identity.get("username") or identity.get("user_id") or request.headers.get("X-User") or request.headers.get("X-Actor") or "anonymous"


def _request_project_id():
    if has_request_context() and getattr(g, "project_id", None):
        return g.project_id
    requested_project_id = _requested_project_id()
    if requested_project_id:
        return requested_project_id
    identity = _request_identity()
    return identity.get("default_project_id") or _default_project_id()


def _request_allowed_project_ids():
    identity = _request_identity()
    if not identity.get("project_scope_enforced"):
        return None
    return set(_normalize_project_ids(identity.get("project_ids")))


def _document_project_id(item):
    return str((item or {}).get("project_id") or _default_project_id())


def _project_visible(item, project_ids=None, selected_project_id=None):
    project_id = _document_project_id(item)
    if project_ids is not None and project_id not in project_ids:
        return False
    if selected_project_id and project_ids is not None and project_id != selected_project_id:
        return False
    return True


def _document_access_allowed(workspace, doc_id):
    allowed_projects = _request_allowed_project_ids()
    if allowed_projects is None:
        return True
    record = _metadata_record_for_doc_id(workspace, doc_id) or {}
    meta_entry = _load_meta(workspace).get(str(doc_id), {})
    doc = _load_document(workspace, doc_id) or {}
    project_id = _document_project_id({**record, **meta_entry, **doc})
    return project_id in allowed_projects


def _append_audit_log(workspace, action, status="success", doc_id=None, detail=None):
    event = {
        "event_id": uuid.uuid4().hex,
        "created_at": time.time(),
        "action": action,
        "status": status,
        "actor": _request_actor(),
        "doc_id": doc_id or "",
        "detail": detail or {},
        "project_id": _request_project_id(),
    }
    if has_request_context():
        event["remote_addr"] = request.headers.get("X-Forwarded-For", request.remote_addr or "").split(",")[0].strip()
        event["method"] = request.method
        event["path"] = request.path
    path = _audit_log_path(workspace)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")
    return event


def _incoming_file_size(file):
    content_length = getattr(file, "content_length", None)
    if content_length:
        return int(content_length)
    stream = getattr(file, "stream", None)
    if not stream:
        return None
    try:
        pos = stream.tell()
        stream.seek(0, os.SEEK_END)
        size = stream.tell()
        stream.seek(pos)
        return size
    except (OSError, AttributeError):
        return None


def _peek_upload_bytes(file, limit=4096):
    stream = getattr(file, "stream", None)
    if not stream:
        return b""
    try:
        pos = stream.tell()
        head = stream.read(limit)
        stream.seek(pos)
        return head or b""
    except (OSError, AttributeError):
        return b""


def _validate_upload_file(file):
    filename = file.filename or ""
    safe_name = os.path.basename(filename)
    if not safe_name:
        raise ValueError("文件名为空")
    if safe_name != filename or safe_name in {".", ".."}:
        raise ValueError("文件名不能包含路径")
    ext = os.path.splitext(safe_name)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError("不支持的文件格式，请上传 PDF 或 Markdown 文件")

    size = _incoming_file_size(file)
    if size is not None and size > MAX_UPLOAD_BYTES:
        limit_mb = max(1, MAX_UPLOAD_BYTES // (1024 * 1024))
        raise ValueError(f"文件超过大小限制：单文件最大 {limit_mb}MB")

    head = _peek_upload_bytes(file)
    if ext == ".pdf" and head and not head.startswith(b"%PDF"):
        raise ValueError("PDF 文件头无效，请上传真实 PDF 文件")
    if ext in {".md", ".markdown"} and b"\x00" in head:
        raise ValueError("Markdown 文件包含二进制内容，已拒绝上传")
    return {"filename": safe_name, "ext": ext, "size": size}


def _file_hash(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _file_size(path):
    try:
        return os.path.getsize(path)
    except OSError:
        return None


def _same_path(left, right):
    if not left or not right:
        return False
    try:
        return Path(left).resolve() == Path(right).resolve()
    except OSError:
        return os.path.abspath(str(left)) == os.path.abspath(str(right))


def _unique_upload_path(upload_dir, filename):
    safe_name = os.path.basename(filename)
    target = Path(upload_dir) / safe_name
    if not target.exists():
        return target
    stem, ext = os.path.splitext(safe_name)
    return Path(upload_dir) / f"{stem}-{uuid.uuid4().hex[:8]}{ext}"


def _controlled_files_root(workspace):
    return Path(workspace) / CONTROLLED_FILES_DIR


def _is_within_path(path, root):
    try:
        Path(path).resolve().relative_to(Path(root).resolve())
        return True
    except (OSError, ValueError, RuntimeError):
        return False


def _storage_extension(path):
    ext = os.path.splitext(str(path))[1].lower()
    return ext if ext in ALLOWED_EXTENSIONS else ext[:20]


def _storage_key(file_hash, ext):
    return f"{file_hash[:2]}/{file_hash}{ext}"


def _controlled_file_path(workspace, file_hash, ext):
    return _controlled_files_root(workspace) / _storage_key(file_hash, ext)


def _ensure_controlled_file(workspace, file_path, file_hash=None, file_size=None):
    source = Path(file_path) if file_path else None
    if not source or not source.exists():
        return {
            "storage_status": "missing",
            "storage_backend": "controlled_directory",
            "storage_key": "",
            "managed_file_path": "",
            "file_hash": file_hash,
            "file_size": file_size,
            "original_filename": os.path.basename(str(file_path or "")),
        }

    file_hash = file_hash or _file_hash(source)
    file_size = file_size if file_size is not None else _file_size(source)
    ext = _storage_extension(source)
    target = _controlled_file_path(workspace, file_hash, ext)
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        shutil.copy2(source, target)
    return {
        "path": str(target),
        "storage_status": "available",
        "storage_backend": "controlled_directory",
        "storage_key": _storage_key(file_hash, ext),
        "managed_file_path": str(target),
        "file_hash": file_hash,
        "file_size": file_size,
        "original_filename": os.path.basename(str(source)),
    }


def _existing_source_path(existing, current_path, workspace):
    existing = existing or {}
    source_path = existing.get("source_path") or existing.get("original_path")
    if source_path:
        return source_path
    if current_path and not _is_within_path(current_path, _controlled_files_root(workspace)):
        return str(current_path)
    return ""


def _apply_controlled_file_storage(workspace, doc_id, file_path=None, file_hash=None, file_size=None):
    meta = _load_meta(workspace)
    meta_entry = meta.get(doc_id, {}) if isinstance(meta.get(doc_id), dict) else {}
    doc = _load_document(workspace, doc_id)
    existing = {**meta_entry, **(doc or {})}
    current_path = str(file_path or existing.get("path") or "")
    storage = _ensure_controlled_file(workspace, current_path, file_hash=file_hash, file_size=file_size)
    source_path = _existing_source_path(existing, current_path, workspace)
    storage["original_filename"] = existing.get("original_filename") or storage.get("original_filename") or os.path.basename(source_path or current_path)
    updates = {
        **storage,
        "source_path": source_path,
        "storage_migrated_at": existing.get("storage_migrated_at") or time.time(),
    }
    if storage.get("storage_status") != "available":
        updates.pop("path", None)
    if not updates.get("original_filename"):
        updates["original_filename"] = os.path.basename(source_path or current_path)

    if doc is not None:
        changed = False
        for key, value in updates.items():
            if value is not None and doc.get(key) != value:
                doc[key] = value
                changed = True
        if changed:
            _save_document(workspace, doc_id, doc)
    if doc_id in meta:
        changed = False
        for key, value in updates.items():
            if value is not None and meta[doc_id].get(key) != value:
                meta[doc_id][key] = value
                changed = True
        if changed:
            _save_meta(workspace, meta)
    return updates


def _sync_controlled_file_storage(workspace):
    meta = _load_meta(workspace)
    migrated = 0
    missing = 0
    for doc_id in list(meta.keys()):
        try:
            result = _apply_controlled_file_storage(workspace, doc_id)
        except (OSError, json.JSONDecodeError):
            missing += 1
            continue
        if result.get("storage_status") == "available":
            migrated += 1
        else:
            missing += 1
    return {"ok": True, "backend": "controlled_directory", "migrated_documents": migrated, "missing_documents": missing}


def _index_status_for_document(doc, meta_entry, available):
    doc = doc or {}
    meta_entry = meta_entry or {}
    if not available:
        return "missing"
    if doc.get("superseded_by_doc_id") or meta_entry.get("superseded_by_doc_id"):
        return "superseded"
    if doc.get("ocr_review_status") == "needs_reindex" or meta_entry.get("ocr_review_status") == "needs_reindex":
        return "needs_reindex"
    return "ready"


def _ensure_index_state(workspace, doc_id):
    meta = _load_meta(workspace)
    meta_entry = meta.get(doc_id, {}) if isinstance(meta.get(doc_id), dict) else {}
    doc = _load_document(workspace, doc_id)
    available = doc is not None
    status = _index_status_for_document(doc, meta_entry, available)
    now = time.time()
    indexed_at = _coerce_float_or_none((doc or {}).get("indexed_at") if doc else None)
    indexed_at = indexed_at or _coerce_float_or_none(meta_entry.get("indexed_at"))
    doc_file = Path(workspace) / f"{doc_id}.json"
    if indexed_at is None and doc_file.exists():
        indexed_at = doc_file.stat().st_mtime
    state = {
        "index_schema_version": INDEX_SCHEMA_VERSION,
        "index_version": _index_version_value(doc or meta_entry),
        "lineage_root_doc_id": _lineage_root_doc_id(doc_id, doc=doc, meta=meta_entry),
        "index_status": status,
        "index_status_label": INDEX_STATUS_LABELS.get(status, status),
        "indexed_at": indexed_at or now,
        "index_state_checked_at": now,
    }

    if doc is not None:
        changed = False
        for key, value in state.items():
            if doc.get(key) != value:
                doc[key] = value
                changed = True
        if changed:
            _save_document(workspace, doc_id, doc)
    if doc_id in meta:
        changed = False
        for key, value in state.items():
            if meta[doc_id].get(key) != value:
                meta[doc_id][key] = value
                changed = True
        if changed:
            _save_meta(workspace, meta)
    return state


def _sync_index_states(workspace):
    updated = 0
    for doc_id in list(_load_meta(workspace).keys()):
        _ensure_index_state(workspace, doc_id)
        updated += 1
    return {"ok": True, "index_schema_version": INDEX_SCHEMA_VERSION, "documents": updated}


def _safe_sync_index_states(workspace):
    try:
        return _sync_index_states(workspace)
    except (OSError, json.JSONDecodeError) as exc:
        return {"ok": False, "error": str(exc), "documents": 0}


def _strip_text_fields(value):
    if isinstance(value, dict):
        return {k: _strip_text_fields(v) for k, v in value.items() if k != "text"}
    if isinstance(value, list):
        return [_strip_text_fields(item) for item in value]
    return value


def _load_meta(workspace):
    meta_path = Path(workspace) / "_meta.json"
    if not meta_path.exists():
        return {}
    data = _read_json(meta_path)
    return data if isinstance(data, dict) else {}


def _save_meta(workspace, meta):
    _write_json(Path(workspace) / "_meta.json", meta)


def _hidden_path(workspace):
    return Path(workspace) / HIDDEN_INDEX


def _acceptance_baseline_path(workspace):
    return Path(workspace) / ACCEPTANCE_BASELINE_INDEX


def _jobs_path(workspace):
    return Path(workspace) / JOBS_INDEX


def _load_jobs(workspace):
    path = _jobs_path(workspace)
    if not path.exists():
        return {}
    try:
        data = _read_json(path)
    except (json.JSONDecodeError, OSError):
        return {}
    if isinstance(data, dict) and isinstance(data.get("jobs"), list):
        entries = data.get("jobs") or []
    elif isinstance(data, list):
        entries = data
    elif isinstance(data, dict):
        entries = data.values()
    else:
        entries = []

    jobs = {}
    for item in entries:
        if isinstance(item, dict) and item.get("job_id"):
            jobs[str(item["job_id"])] = dict(item)
    return jobs


def _save_jobs(workspace, jobs):
    ordered = sorted(
        (dict(job) for job in jobs.values()),
        key=lambda item: item.get("created_at", 0),
        reverse=True,
    )
    _write_json(_jobs_path(workspace), {"jobs": ordered})


def _load_hidden(workspace):
    path = _hidden_path(workspace)
    if not path.exists():
        return set()
    try:
        data = _read_json(path)
    except (json.JSONDecodeError, OSError):
        return set()
    if isinstance(data, list):
        return set(str(item) for item in data)
    return set()


def _save_hidden(workspace, hidden):
    _write_json(_hidden_path(workspace), sorted(hidden))


def _metadata_db_path(workspace):
    return Path(workspace) / METADATA_DB_NAME


def _metadata_connect(workspace):
    conn = sqlite3.connect(_metadata_db_path(workspace))
    conn.row_factory = sqlite3.Row
    return conn


def _ensure_metadata_db(workspace):
    schema = {
        "doc_id": "TEXT PRIMARY KEY",
        "type": "TEXT",
        "doc_name": "TEXT",
        "doc_description": "TEXT",
        "path": "TEXT",
        "source_path": "TEXT",
        "managed_file_path": "TEXT",
        "storage_backend": "TEXT",
        "storage_key": "TEXT",
        "storage_status": "TEXT",
        "original_filename": "TEXT",
        "project_id": "TEXT",
        "owner_user_id": "TEXT",
        "visibility": "TEXT",
        "page_count": "INTEGER",
        "line_count": "INTEGER",
        "file_hash": "TEXT",
        "file_size": "INTEGER",
        "text_source": "TEXT",
        "index_schema_version": "INTEGER",
        "index_version": "INTEGER",
        "index_status": "TEXT",
        "index_status_label": "TEXT",
        "indexed_at": "REAL",
        "lineage_root_doc_id": "TEXT",
        "previous_doc_id": "TEXT",
        "superseded_by_doc_id": "TEXT",
        "hidden": "INTEGER DEFAULT 0",
        "available": "INTEGER DEFAULT 0",
        "source": "TEXT",
        "tags": "TEXT",
        "uploader": "TEXT",
        "business_category": "TEXT",
        "business_status": "TEXT",
        "created_at": "REAL",
        "updated_at": "REAL",
        "last_synced_at": "REAL",
    }
    columns_sql = ", ".join(f"{name} {definition}" for name, definition in schema.items())
    with _metadata_connect(workspace) as conn:
        conn.execute(f"CREATE TABLE IF NOT EXISTS documents ({columns_sql})")
        existing_columns = {row[1] for row in conn.execute("PRAGMA table_info(documents)")}
        for name, definition in schema.items():
            if name not in existing_columns:
                conn.execute(f"ALTER TABLE documents ADD COLUMN {name} {definition}")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_documents_updated_at ON documents(updated_at)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_documents_business_category ON documents(business_category)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_documents_project_id ON documents(project_id)")


def _coerce_int_or_none(value):
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _coerce_float_or_none(value):
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _normalize_tags_value(value):
    if value is None:
        return []
    if isinstance(value, str):
        raw_items = re.split(r"[,，\n]", value)
    elif isinstance(value, list):
        raw_items = value
    else:
        raise ValueError("标签必须是数组或逗号分隔字符串")

    tags = []
    seen = set()
    for item in raw_items:
        if item is None:
            continue
        if isinstance(item, (dict, list)):
            raise ValueError("标签只能是文本")
        tag = re.sub(r"\s+", " ", str(item)).strip()[:40]
        if not tag or tag in seen:
            continue
        seen.add(tag)
        tags.append(tag)
        if len(tags) >= 20:
            break
    return tags


def _decode_tags_value(value):
    if value is None or value == "":
        return []
    if isinstance(value, list):
        return _normalize_tags_value(value)
    if isinstance(value, str):
        try:
            decoded = json.loads(value)
        except json.JSONDecodeError:
            decoded = value
        return _normalize_tags_value(decoded)
    return []


def _metadata_row_to_dict(row):
    record = dict(row)
    record["hidden"] = bool(record.get("hidden"))
    record["available"] = bool(record.get("available"))
    record["tags"] = _decode_tags_value(record.get("tags"))
    return record


def _metadata_value(field, doc, entry, existing=None):
    values = []
    for source in (doc, entry, existing or {}):
        if isinstance(source, dict) and field in source:
            values.append(source.get(field))
    for value in values:
        if value is not None and value != "":
            return value
    return values[0] if values else None


def _metadata_record_from_sources(workspace, doc_id, entry, hidden, existing=None):
    doc_file = Path(workspace) / f"{doc_id}.json"
    doc = {}
    available = doc_file.exists()
    file_updated_at = None
    if available:
        try:
            file_updated_at = doc_file.stat().st_mtime
            loaded_doc = _read_json(doc_file)
            if isinstance(loaded_doc, dict):
                doc = loaded_doc
        except (json.JSONDecodeError, OSError):
            doc = {}

    now = time.time()
    record = {"doc_id": str(doc_id)}
    for field in METADATA_CORE_FIELDS:
        value = _metadata_value(field, doc, entry, existing)
        if field == "project_id" and (value is None or value == ""):
            value = _default_project_id()
        elif field == "owner_user_id" and (value is None or value == ""):
            value = "system"
        elif field == "visibility" and (value is None or value == ""):
            value = "project"
        if field in {"page_count", "line_count", "file_size", "index_schema_version", "index_version"}:
            value = _coerce_int_or_none(value)
        elif field in {"indexed_at"}:
            value = _coerce_float_or_none(value)
        record[field] = value

    for field in METADATA_BUSINESS_FIELDS:
        value = _metadata_value(field, doc, entry, existing)
        record[field] = _normalize_tags_value(value) if field == "tags" else ("" if value is None else str(value))

    created_at = _coerce_float_or_none(_metadata_value("created_at", doc, entry, existing)) or file_updated_at or now
    updated_at = _coerce_float_or_none(_metadata_value("updated_at", doc, entry, existing)) or file_updated_at or created_at
    if file_updated_at:
        updated_at = max(updated_at, file_updated_at)
    record.update(
        {
            "hidden": 1 if hidden else 0,
            "available": 1 if available else 0,
            "created_at": created_at,
            "updated_at": updated_at,
            "last_synced_at": now,
        }
    )
    return record


def _metadata_record_for_storage(record):
    stored = dict(record)
    stored["hidden"] = 1 if stored.get("hidden") else 0
    stored["available"] = 1 if stored.get("available") else 0
    stored["tags"] = json.dumps(_normalize_tags_value(stored.get("tags")), ensure_ascii=False)
    return stored


def _upsert_metadata_record(conn, record):
    stored = _metadata_record_for_storage(record)
    columns = ["doc_id", *METADATA_CORE_FIELDS, "hidden", "available", *METADATA_BUSINESS_FIELDS, "created_at", "updated_at", "last_synced_at"]
    placeholders = ", ".join("?" for _ in columns)
    update_columns = [column for column in columns if column != "doc_id"]
    update_sql = ", ".join(f"{column}=excluded.{column}" for column in update_columns)
    conn.execute(
        f"INSERT INTO documents ({', '.join(columns)}) VALUES ({placeholders}) ON CONFLICT(doc_id) DO UPDATE SET {update_sql}",
        [stored.get(column) for column in columns],
    )


def _metadata_records_by_doc_id(workspace):
    try:
        _ensure_metadata_db(workspace)
        with _metadata_connect(workspace) as conn:
            rows = conn.execute("SELECT * FROM documents").fetchall()
        return {str(row["doc_id"]): _metadata_row_to_dict(row) for row in rows}
    except sqlite3.Error:
        return {}


def _metadata_record_for_doc_id(workspace, doc_id):
    try:
        _ensure_metadata_db(workspace)
        with _metadata_connect(workspace) as conn:
            row = conn.execute("SELECT * FROM documents WHERE doc_id = ?", (str(doc_id),)).fetchone()
        return _metadata_row_to_dict(row) if row else None
    except sqlite3.Error:
        return None


def _merge_metadata_record(item, record):
    if not record:
        return item
    merged = dict(item)
    for field in METADATA_CORE_FIELDS:
        value = record.get(field)
        if value is not None and value != "":
            merged[field] = value
    for field in METADATA_BUSINESS_FIELDS:
        merged[field] = record.get(field) if field != "tags" else list(record.get("tags") or [])
    if record.get("created_at") is not None:
        merged["created_at"] = record.get("created_at")
    if record.get("updated_at") is not None:
        merged["updated_at"] = max(_coerce_float_or_none(merged.get("updated_at")) or 0, record.get("updated_at") or 0)
    if record.get("last_synced_at") is not None:
        merged["metadata_db_synced_at"] = record.get("last_synced_at")
    merged["metadata_store"] = "sqlite"
    return merged


def _sync_metadata_db(workspace):
    _ensure_metadata_db(workspace)
    meta = _load_meta(workspace)
    hidden = _load_hidden(workspace)
    synced = 0
    with _metadata_connect(workspace) as conn:
        existing_rows = conn.execute("SELECT * FROM documents").fetchall()
        existing = {str(row["doc_id"]): _metadata_row_to_dict(row) for row in existing_rows}
        for doc_id, entry in meta.items():
            record = _metadata_record_from_sources(workspace, doc_id, entry if isinstance(entry, dict) else {}, doc_id in hidden, existing.get(str(doc_id)))
            _upsert_metadata_record(conn, record)
            synced += 1
    return {"ok": True, "store": "sqlite", "documents": synced}


def _safe_sync_metadata_db(workspace):
    try:
        return _sync_metadata_db(workspace)
    except sqlite3.Error as exc:
        return {"ok": False, "store": "sqlite", "error": str(exc), "documents": 0}


def _clean_metadata_text(value, max_length):
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        raise ValueError("元数据字段必须是文本")
    return re.sub(r"\s+", " ", str(value)).strip()[:max_length]


def _normalize_metadata_update(data):
    if not isinstance(data, dict):
        raise ValueError("请求体必须是 JSON 对象")
    updates = {}
    for field in METADATA_UPDATE_FIELDS:
        if field not in data:
            continue
        if field == "tags":
            updates[field] = _normalize_tags_value(data.get(field))
        elif field == "doc_name":
            value = _clean_metadata_text(data.get(field), 200)
            if not value:
                raise ValueError("文献名称不能为空")
            updates[field] = value
        elif field == "doc_description":
            updates[field] = _clean_metadata_text(data.get(field), 1000)
        elif field == "source":
            updates[field] = _clean_metadata_text(data.get(field), 200)
        else:
            updates[field] = _clean_metadata_text(data.get(field), 120)
    if not updates:
        raise ValueError("没有可更新的元数据字段")
    return updates


def _mirror_document_metadata_to_json(workspace, doc_id, updates):
    meta = _load_meta(workspace)
    if doc_id in meta:
        meta[doc_id].update(updates)
        _save_meta(workspace, meta)

    doc = _load_document(workspace, doc_id)
    if doc is not None:
        doc.update(updates)
        _save_document(workspace, doc_id, doc)


def _update_document_metadata(workspace, doc_id, updates):
    _sync_metadata_db(workspace)
    persisted = dict(updates)
    persisted["updated_at"] = time.time()
    _mirror_document_metadata_to_json(workspace, doc_id, persisted)

    _ensure_metadata_db(workspace)
    with _metadata_connect(workspace) as conn:
        row = conn.execute("SELECT * FROM documents WHERE doc_id = ?", (str(doc_id),)).fetchone()
        record = _metadata_row_to_dict(row) if row else {"doc_id": str(doc_id), "created_at": persisted["updated_at"]}
        record.update(persisted)
        record.setdefault("hidden", str(doc_id) in _load_hidden(workspace))
        record.setdefault("available", (Path(workspace) / f"{doc_id}.json").exists())
        record["last_synced_at"] = persisted["updated_at"]
        _upsert_metadata_record(conn, record)
    return _metadata_record_for_doc_id(workspace, doc_id)


def _request_flag(name):
    return has_request_context() and request.args.get(name) in TRUE_QUERY_VALUES


def _canonical_path_key(path):
    if not path:
        return ""
    try:
        return str(Path(path).expanduser().resolve())
    except (OSError, RuntimeError):
        return os.path.abspath(os.path.expanduser(str(path)))


def _document_source_keys(item):
    keys = []
    file_hash = str(item.get("file_hash") or "").strip()
    if file_hash:
        keys.append(f"hash:{file_hash}")
    canonical_path = _canonical_path_key(item.get("path"))
    if canonical_path:
        keys.append(f"path:{canonical_path}")
    return keys or [f"doc:{item.get('doc_id', '')}"]


def _document_preference_key(item):
    try:
        updated_at = float(item.get("updated_at") or 0)
    except (TypeError, ValueError):
        updated_at = 0.0
    return (
        bool(item.get("available")),
        not bool(item.get("hidden")),
        bool(item.get("file_hash")),
        bool(item.get("file_size")),
        updated_at,
    )


def _dedupe_active_documents_by_source(documents):
    selected = []
    claimed_keys = set()
    for item in sorted(documents, key=_document_preference_key, reverse=True):
        if not item.get("available"):
            selected.append(item)
            continue
        source_keys = _document_source_keys(item)
        if any(source_key in claimed_keys for source_key in source_keys):
            continue
        selected.append(item)
        claimed_keys.update(source_keys)
    selected.sort(key=lambda item: item.get("updated_at", 0), reverse=True)
    return selected


def _document_list(workspace, include_hidden=None, include_duplicates=None):
    if include_hidden is None:
        include_hidden = _request_flag("include_hidden")
    if include_duplicates is None:
        include_duplicates = _request_flag("include_duplicates")
    hidden = _load_hidden(workspace)
    metadata_records = _metadata_records_by_doc_id(workspace)
    allowed_projects = _request_allowed_project_ids()
    selected_project_id = _request_project_id() if allowed_projects is not None else None
    documents = []
    for doc_id, entry in _load_meta(workspace).items():
        is_hidden = doc_id in hidden
        if is_hidden and not include_hidden:
            continue
        item = {"doc_id": doc_id, **entry}
        item = _merge_metadata_record(item, metadata_records.get(str(doc_id)))
        item.setdefault("project_id", _default_project_id())
        if not _project_visible(item, allowed_projects, selected_project_id):
            continue
        item["hidden"] = is_hidden
        doc_file = Path(workspace) / f"{doc_id}.json"
        item["available"] = doc_file.exists()
        if doc_file.exists():
            item["updated_at"] = max(_coerce_float_or_none(item.get("updated_at")) or 0, doc_file.stat().st_mtime)
            try:
                item["index_coverage"] = _public_index_coverage(doc=_read_json(doc_file), meta=item)
            except (json.JSONDecodeError, OSError):
                item["index_coverage"] = _public_index_coverage(meta=item)
        documents.append(item)
    documents.sort(key=lambda item: item.get("updated_at", 0), reverse=True)
    if not include_duplicates:
        documents = _dedupe_active_documents_by_source(documents)
    return documents


def _load_document(workspace, doc_id):
    path = Path(workspace) / f"{doc_id}.json"
    if not path.exists():
        return None
    return _read_json(path)


def _save_document(workspace, doc_id, doc):
    _write_json(Path(workspace) / f"{doc_id}.json", doc)


def _render_pdf_page_image(doc, page_number, dpi=150):
    if doc.get("type") != "pdf":
        raise ValueError("仅 PDF 文献支持原页预览")
    pdf_path = doc.get("path")
    if not pdf_path or not os.path.exists(pdf_path):
        raise FileNotFoundError("原 PDF 文件不存在，无法生成原页预览")

    with pymupdf.open(pdf_path) as pdf:
        if page_number < 1 or page_number > len(pdf):
            raise ValueError(f"页码超出范围：请输入 1-{len(pdf)}")
        page = pdf[page_number - 1]
        matrix = pymupdf.Matrix(dpi / 72, dpi / 72)
        pix = page.get_pixmap(matrix=matrix, alpha=False)
        return pix.tobytes("png")


HIGHLIGHT_UNAVAILABLE_REASON = "当前页暂未获取到原图坐标高亮，已展示原页和索引片段。"


def _pdf_page_highlights(doc, page_number, keyword, occurrence=None):
    if doc.get("type") != "pdf":
        raise ValueError("仅 PDF 文献支持原页坐标高亮")
    keyword = str(keyword or "").strip()
    if not keyword:
        raise ValueError("缺少高亮关键词")
    pdf_path = doc.get("path")
    if not pdf_path or not os.path.exists(pdf_path):
        raise FileNotFoundError("原 PDF 文件不存在，无法生成原页坐标高亮")

    with pymupdf.open(pdf_path) as pdf:
        if page_number < 1 or page_number > len(pdf):
            raise ValueError(f"页码超出范围：请输入 1-{len(pdf)}")
        page = pdf[page_number - 1]
        page_rect = page.rect
        page_width = float(page_rect.width or 1)
        page_height = float(page_rect.height or 1)
        rects = []
        for rect in page.search_for(keyword):
            x0 = max(0.0, min(float(rect.x0), page_width))
            y0 = max(0.0, min(float(rect.y0), page_height))
            x1 = max(0.0, min(float(rect.x1), page_width))
            y1 = max(0.0, min(float(rect.y1), page_height))
            width = max(0.0, x1 - x0)
            height = max(0.0, y1 - y0)
            if not width or not height:
                continue
            rects.append(
                {
                    "x": x0 / page_width,
                    "y": y0 / page_height,
                    "width": width / page_width,
                    "height": height / page_height,
                }
            )

        selected_occurrence = None
        if occurrence is not None:
            try:
                selected_occurrence = int(occurrence)
            except (TypeError, ValueError):
                selected_occurrence = None
            if selected_occurrence and selected_occurrence > 0:
                rects = [rects[selected_occurrence - 1]] if selected_occurrence <= len(rects) else []

    return {
        "available": bool(rects),
        "reason": "" if rects else HIGHLIGHT_UNAVAILABLE_REASON,
        "coordinate_source": "pdf_text_layer" if rects else "unavailable",
        "rects": rects,
        "selected_occurrence": selected_occurrence,
        "page_width": page_width,
        "page_height": page_height,
    }


def _find_duplicate_document(workspace, file_path, project_id=None):
    meta = _load_meta(workspace)
    incoming_hash = _file_hash(file_path)
    incoming_size = _file_size(file_path)
    incoming_name = os.path.basename(file_path)
    project_id = project_id or _request_project_id()
    for doc_id, entry in meta.items():
        record = _metadata_record_for_doc_id(workspace, doc_id) or {}
        if project_id and _document_project_id({**entry, **record}) != project_id:
            continue
        if entry.get("file_hash") and entry.get("file_hash") == incoming_hash:
            return doc_id, entry, incoming_hash, incoming_size

    for doc_id, entry in meta.items():
        record = _metadata_record_for_doc_id(workspace, doc_id) or {}
        if project_id and _document_project_id({**entry, **record}) != project_id:
            continue
        existing_path = entry.get("path")
        if not existing_path or os.path.basename(existing_path) != incoming_name:
            continue
        if entry.get("file_size") != incoming_size:
            continue
        if _same_path(existing_path, file_path):
            continue
        if os.path.exists(existing_path) and _file_hash(existing_path) == incoming_hash:
            if not entry.get("file_hash"):
                _annotate_indexed_document(workspace, doc_id, incoming_hash, incoming_size)
                entry["file_hash"] = incoming_hash
                entry["file_size"] = incoming_size
            return doc_id, entry, incoming_hash, incoming_size

    for doc_id, entry in meta.items():
        record = _metadata_record_for_doc_id(workspace, doc_id) or {}
        if project_id and _document_project_id({**entry, **record}) != project_id:
            continue
        existing_path = entry.get("path")
        if not existing_path or os.path.basename(existing_path) != incoming_name:
            continue
        if entry.get("file_hash") or entry.get("file_size"):
            continue
        if _same_path(existing_path, file_path):
            continue
        if not os.path.exists(existing_path):
            continue
        if _file_size(existing_path) != incoming_size:
            continue
        if _file_hash(existing_path) == incoming_hash:
            _annotate_indexed_document(workspace, doc_id, incoming_hash, incoming_size)
            entry["file_hash"] = incoming_hash
            entry["file_size"] = incoming_size
            return doc_id, entry, incoming_hash, incoming_size
    return None, None, incoming_hash, incoming_size


def _annotate_indexed_document(workspace, doc_id, file_hash, file_size, project_id=None, owner_user_id=None):
    meta = _load_meta(workspace)
    project_id = project_id or _request_project_id()
    owner_user_id = owner_user_id or _request_identity().get("user_id") or "system"
    permission_updates = {"project_id": project_id, "owner_user_id": owner_user_id, "visibility": "project"}
    if doc_id in meta:
        meta[doc_id]["file_hash"] = file_hash
        meta[doc_id]["file_size"] = file_size
        meta[doc_id].update(permission_updates)
        _save_meta(workspace, meta)
    doc_path = Path(workspace) / f"{doc_id}.json"
    original_path = None
    if doc_path.exists():
        doc = _read_json(doc_path)
        original_path = doc.get("path")
        doc["file_hash"] = file_hash
        doc["file_size"] = file_size
        doc.update(permission_updates)
        _write_json(doc_path, doc)
    _apply_controlled_file_storage(workspace, doc_id, file_path=original_path, file_hash=file_hash, file_size=file_size)


def _int_value(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _index_version_value(item):
    return max(1, _int_value((item or {}).get("index_version"), 1))


def _lineage_root_doc_id(doc_id, doc=None, meta=None):
    doc = doc or {}
    meta = meta or {}
    return str(
        doc.get("lineage_root_doc_id")
        or meta.get("lineage_root_doc_id")
        or doc.get("source_doc_id")
        or meta.get("source_doc_id")
        or doc_id
    )


def _ensure_initial_index_version(workspace, doc_id):
    meta = _load_meta(workspace)
    meta_entry = meta.get(doc_id, {})
    doc = _load_document(workspace, doc_id)
    root_doc_id = _lineage_root_doc_id(doc_id, doc=doc, meta=meta_entry)
    version = _index_version_value(doc or meta_entry)
    changed = False

    state = _ensure_index_state(workspace, doc_id)
    doc = _load_document(workspace, doc_id)
    if doc is not None:
        if doc.get("index_version") != version:
            doc["index_version"] = version
            changed = True
        if doc.get("lineage_root_doc_id") != root_doc_id:
            doc["lineage_root_doc_id"] = root_doc_id
            changed = True
        if changed:
            _save_document(workspace, doc_id, doc)

    meta = _load_meta(workspace)
    if doc_id in meta:
        meta_changed = False
        if meta[doc_id].get("index_version") != version:
            meta[doc_id]["index_version"] = version
            meta_changed = True
        if meta[doc_id].get("lineage_root_doc_id") != root_doc_id:
            meta[doc_id]["lineage_root_doc_id"] = root_doc_id
            meta_changed = True
        if meta_changed:
            _save_meta(workspace, meta)

    return {"index_version": version, "lineage_root_doc_id": root_doc_id, "index_status": state.get("index_status")}


def _next_reindex_version(workspace, source_doc_id):
    meta = _load_meta(workspace)
    source_doc = _load_document(workspace, source_doc_id)
    source_entry = meta.get(source_doc_id, {})
    root_doc_id = _lineage_root_doc_id(source_doc_id, doc=source_doc, meta=source_entry)
    versions = [_index_version_value(source_doc or source_entry)]

    for candidate_doc_id, entry in meta.items():
        candidate_root = _lineage_root_doc_id(candidate_doc_id, meta=entry)
        if str(candidate_doc_id) == root_doc_id or candidate_root == root_doc_id:
            versions.append(_index_version_value(entry))

    return root_doc_id, max(versions or [1]) + 1


def _annotate_reindex_version(workspace, new_doc_id, source_doc_id, job_id):
    root_doc_id, version = _next_reindex_version(workspace, source_doc_id)
    now = time.time()
    version_info = {
        "index_version": version,
        "lineage_root_doc_id": root_doc_id,
        "previous_doc_id": source_doc_id,
        "supersedes_doc_id": source_doc_id,
        "reindex_job_id": job_id,
        "reindexed_at": now,
        "index_schema_version": INDEX_SCHEMA_VERSION,
        "index_status": "ready",
        "index_status_label": INDEX_STATUS_LABELS["ready"],
        "indexed_at": now,
    }

    new_doc = _load_document(workspace, new_doc_id)
    if new_doc is not None:
        new_doc.update(version_info)
        _save_document(workspace, new_doc_id, new_doc)

    source_doc = _load_document(workspace, source_doc_id)
    if source_doc is not None:
        source_doc["superseded_by_doc_id"] = new_doc_id
        source_doc["superseded_by_job_id"] = job_id
        source_doc["superseded_at"] = now
        source_doc.setdefault("index_version", 1)
        source_doc.setdefault("lineage_root_doc_id", root_doc_id)
        source_doc["index_status"] = "superseded"
        source_doc["index_status_label"] = INDEX_STATUS_LABELS["superseded"]
        _save_document(workspace, source_doc_id, source_doc)

    meta = _load_meta(workspace)
    if new_doc_id in meta:
        meta[new_doc_id].update(version_info)
    if source_doc_id in meta:
        meta[source_doc_id]["superseded_by_doc_id"] = new_doc_id
        meta[source_doc_id]["superseded_by_job_id"] = job_id
        meta[source_doc_id]["superseded_at"] = now
        meta[source_doc_id].setdefault("index_version", 1)
        meta[source_doc_id].setdefault("lineage_root_doc_id", root_doc_id)
        meta[source_doc_id]["index_status"] = "superseded"
        meta[source_doc_id]["index_status_label"] = INDEX_STATUS_LABELS["superseded"]
    if meta:
        _save_meta(workspace, meta)

    return version_info


def _document_versions(workspace, doc_id):
    meta = _load_meta(workspace)
    doc = _load_document(workspace, doc_id)
    meta_entry = meta.get(doc_id, {})
    if doc is None and not meta_entry:
        return None

    root_doc_id = _lineage_root_doc_id(doc_id, doc=doc, meta=meta_entry)
    versions = []
    for item in _document_list(workspace, include_hidden=True, include_duplicates=True):
        item_doc_id = str(item.get("doc_id"))
        item_root = _lineage_root_doc_id(item_doc_id, meta=item)
        if item_doc_id != root_doc_id and item_root != root_doc_id:
            continue
        versions.append(
            {
                "doc_id": item_doc_id,
                "doc_name": item.get("doc_name", ""),
                "index_version": _index_version_value(item),
                "lineage_root_doc_id": item_root,
                "previous_doc_id": item.get("previous_doc_id") or item.get("supersedes_doc_id"),
                "superseded_by_doc_id": item.get("superseded_by_doc_id"),
                "reindex_job_id": item.get("reindex_job_id"),
                "reindexed_at": item.get("reindexed_at"),
                "hidden": bool(item.get("hidden")),
                "available": bool(item.get("available")),
                "updated_at": item.get("updated_at", 0),
                "index_status": item.get("index_status"),
                "index_status_label": item.get("index_status_label"),
                "current": not item.get("hidden") and not item.get("superseded_by_doc_id"),
            }
        )
    versions.sort(key=lambda item: (item["index_version"], item.get("updated_at") or 0), reverse=True)
    return {"doc_id": doc_id, "lineage_root_doc_id": root_doc_id, "versions": versions}


def _compact_text(text):
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _make_snippet(text, keyword, radius=80):
    text = _compact_text(text)
    lowered = text.lower()
    lowered_keyword = keyword.lower()
    pos = lowered.find(lowered_keyword)
    if pos < 0:
        return text[: radius * 2]
    start = max(0, pos - radius)
    end = min(len(text), pos + len(keyword) + radius)
    prefix = "..." if start > 0 else ""
    suffix = "..." if end < len(text) else ""
    return prefix + text[start:end] + suffix


def _node_title(node):
    return node.get("title") or node.get("node_title") or ""


def _iter_structure_text(nodes, path=None):
    path = path or []
    for node in nodes or []:
        title = _node_title(node)
        framework = path + ([title] if title else [])
        text = node.get("text") or node.get("summary") or node.get("prefix_summary") or ""
        if text:
            yield {
                "location": node.get("line_num"),
                "location_label": f"行 {node.get('line_num')}" if node.get("line_num") else "行 -",
                "text": text,
                "title": title,
                "framework": framework,
            }
        if node.get("nodes"):
            yield from _iter_structure_text(node["nodes"], framework)


def _normalize_keyword_text(text):
    return re.sub(r"[\s\u3000\W_]+", "", str(text or "").lower())


def _keyword_match_type(text, keyword, allow_exact=True):
    if allow_exact and keyword.lower() in str(text or "").lower():
        return "exact"
    normalized_keyword = _normalize_keyword_text(keyword)
    if normalized_keyword and normalized_keyword in _normalize_keyword_text(text):
        return "normalized"
    return None


def _keyword_occurrence_count(text, keyword):
    text = str(text or "").lower()
    keyword = str(keyword or "").lower()
    if not keyword:
        return 0
    count = 0
    cursor = 0
    while cursor < len(text):
        index = text.find(keyword, cursor)
        if index < 0:
            break
        count += 1
        cursor = index + len(keyword)
    return count


SOURCE_LABELS = {
    "page": "原文可复核命中",
    "structure": "结构摘要线索",
    "metadata": "文献信息线索",
}


def _format_source_breakdown(source_counts):
    parts = []
    for source in ("page", "structure", "metadata"):
        count = int((source_counts or {}).get(source) or 0)
        if count:
            parts.append(f"{SOURCE_LABELS[source]} {count} 处")
    return f"（{'，'.join(parts)}）" if parts else ""


def _empty_source_counts():
    return {source: 0 for source in SOURCE_LABELS}


def _source_counts(matches):
    counts = _empty_source_counts()
    for match in matches or []:
        source = match.get("source") or "unknown"
        counts[source] = counts.get(source, 0) + 1
    return counts


def _merge_source_counts(documents, field_name):
    counts = _empty_source_counts()
    for document in documents or []:
        for source, count in (document.get(field_name) or {}).items():
            counts[source] = counts.get(source, 0) + int(count or 0)
    return counts


def _new_search_trace(search_type):
    return {
        "search_id": f"{search_type}-{uuid.uuid4().hex[:12]}",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }


def _build_audit(
    search_type,
    query,
    mode,
    strategy,
    candidate_documents,
    searched_documents,
    skipped_documents,
    searched_pages,
    searched_lines,
    ocr_documents,
    matched_documents,
    total_matches,
    shown_matches,
    source_counts,
    shown_source_counts,
    coverage_summary=None,
    audit_documents=None,
):
    candidate_documents = int(candidate_documents or 0)
    searched_documents = int(searched_documents or 0)
    skipped_documents = int(skipped_documents or 0)
    total_matches = int(total_matches or 0)
    shown_matches = int(shown_matches or 0)
    document_coverage_complete = skipped_documents == 0 and searched_documents == candidate_documents
    match_return_complete = shown_matches == total_matches
    coverage_summary = coverage_summary or {}
    searchable_pages = int(coverage_summary.get("searchable_pages") or 0)
    empty_pages = int(coverage_summary.get("empty_pages") or 0)
    indexed_characters = int(coverage_summary.get("indexed_characters") or 0)
    coverage_warning_documents = int(coverage_summary.get("coverage_warning_documents") or 0)

    if document_coverage_complete:
        document_statement = f"已检索全部候选文献 {searched_documents}/{candidate_documents}，没有跳过文献。"
    else:
        document_statement = f"已检索 {searched_documents}/{candidate_documents} 篇候选文献，存在 {skipped_documents} 篇跳过。"

    if match_return_complete:
        match_statement = f"已返回全部 {shown_matches}/{total_matches} 处结果。"
    else:
        match_statement = f"当前展示 {shown_matches}/{total_matches} 处结果，仍有 {total_matches - shown_matches} 处未展示。"

    coverage_parts = []
    if searched_pages:
        coverage_parts.append(f"可检索文本页 {searchable_pages}/{searched_pages}")
    if searched_lines:
        coverage_parts.append(f"行 {searched_lines}")
    if empty_pages:
        coverage_parts.append(f"索引文本为空 {empty_pages} 页")
    if ocr_documents:
        coverage_parts.append(f"OCR {ocr_documents} 篇")
    if indexed_characters:
        coverage_parts.append(f"索引字符约 {indexed_characters} 个")
    index_coverage_statement = "；".join(coverage_parts) if coverage_parts else "暂无可检索文本覆盖统计"

    no_hit_explanation = ""
    if total_matches == 0:
        no_hit_parts = [
            f"未命中说明：本次已检索 {searched_documents}/{candidate_documents} 篇候选文献",
            f"覆盖{index_coverage_statement}",
            f"未在原文、结构摘要或文献信息中发现“{query}”。",
        ]
        if skipped_documents:
            no_hit_parts.append(f"另有 {skipped_documents} 篇因索引文件缺失等原因跳过。")
        if empty_pages:
            no_hit_parts.append(f"其中索引文本为空 {empty_pages} 页，扫描件质量或 OCR 抽取不足可能影响召回。")
        no_hit_explanation = " ".join(no_hit_parts)

    searched_no_hit_documents = max(0, searched_documents - int(matched_documents or 0))
    coverage_checklist = [
        {
            "key": "searched",
            "label": "已检索文献",
            "count": searched_documents,
            "total": candidate_documents,
            "detail": f"本次实际进入索引检索的文献 {searched_documents}/{candidate_documents} 篇。",
        },
        {
            "key": "matched",
            "label": "已检索有命中",
            "count": int(matched_documents or 0),
            "total": searched_documents,
            "detail": f"{int(matched_documents or 0)} 篇已检索文献发现命中，可继续打开片段和原页复核。",
        },
        {
            "key": "searched_no_hit",
            "label": "已检索无命中",
            "count": searched_no_hit_documents,
            "total": searched_documents,
            "detail": f"{searched_no_hit_documents} 篇已检索文献没有发现当前查询词。",
        },
        {
            "key": "skipped",
            "label": "未参与检索",
            "count": skipped_documents,
            "total": candidate_documents,
            "detail": "这些文献未进入本次检索，通常需要重新索引或检查文件抽取状态。",
        },
    ]

    no_hit_diagnostic = {}
    if total_matches == 0:
        risk_parts = []
        if skipped_documents:
            risk_parts.append(f"跳过 {skipped_documents} 篇文献")
        if empty_pages:
            risk_parts.append(f"索引文本为空 {empty_pages} 页")
        if coverage_warning_documents:
            risk_parts.append(f"{coverage_warning_documents} 篇文献存在索引覆盖风险")
        if candidate_documents <= 0:
            reason_code = "empty_scope"
            primary_reason = "当前没有候选文献进入检索范围。"
        elif searched_documents <= 0:
            reason_code = "no_searchable_documents"
            primary_reason = "候选文献没有可读取索引，系统无法执行正文检索。"
        elif skipped_documents:
            reason_code = "no_match_in_indexed_text_with_skips"
            primary_reason = f"已检索文献中没有发现“{query}”，但仍有文献未参与检索。"
        elif empty_pages or coverage_warning_documents:
            reason_code = "no_match_in_indexed_text_with_coverage_risk"
            primary_reason = f"已检索文本中没有发现“{query}”，但存在索引覆盖风险。"
        else:
            reason_code = "no_match_in_indexed_text"
            primary_reason = f"已检索文本中没有发现“{query}”。"
        coverage_risk_statement = (
            "；".join(risk_parts) + "，这些内容可能造成漏检。"
            if risk_parts
            else "当前未发现跳过文献或空白索引页；未命中结论基于当前已索引文本。"
        )
        recommended_actions = [
            "检查索引覆盖清单，确认未参与检索或空白页是否需要处理。",
            "如文献是扫描件或图片型 PDF，请先重新 OCR 或重新索引后再检索。",
            "尝试缩短关键词、替换同义词，或先用整体全面搜索扩大范围。",
        ]
        no_hit_diagnostic = {
            "title": "为什么没有命中",
            "reason_code": reason_code,
            "primary_reason": primary_reason,
            "scope_statement": f"已检索 {searched_documents}/{candidate_documents} 篇候选文献，覆盖 {index_coverage_statement}。",
            "coverage_risk_statement": coverage_risk_statement,
            "recommended_actions": recommended_actions,
        }

    return {
        "search_type": search_type,
        "query": query,
        "mode": mode,
        "strategy": strategy or "",
        "candidate_documents": candidate_documents,
        "searched_documents": searched_documents,
        "skipped_documents": skipped_documents,
        "document_coverage_complete": document_coverage_complete,
        "document_coverage_statement": document_statement,
        "searched_pages": int(searched_pages or 0),
        "searched_lines": int(searched_lines or 0),
        "ocr_documents": int(ocr_documents or 0),
        "searchable_pages": searchable_pages,
        "empty_pages": empty_pages,
        "indexed_characters": indexed_characters,
        "coverage_warning_documents": coverage_warning_documents,
        "index_coverage_statement": index_coverage_statement,
        "matched_documents": int(matched_documents or 0),
        "total_matches": total_matches,
        "shown_matches": shown_matches,
        "verifiable_matches": int((source_counts or {}).get("page") or 0),
        "verifiable_shown": int((shown_source_counts or {}).get("page") or 0),
        "structure_clues": int((source_counts or {}).get("structure") or 0),
        "metadata_clues": int((source_counts or {}).get("metadata") or 0),
        "match_return_complete": match_return_complete,
        "match_return_statement": match_statement,
        "match_return_hint": "如需查看全部命中，请继续结果内筛选。",
        "no_hit_explanation": no_hit_explanation,
        "coverage_checklist": coverage_checklist,
        "no_hit_diagnostic": no_hit_diagnostic,
        "documents": audit_documents or [],
    }


def _document_coverage(doc):
    if not doc:
        return {
            "pages": 0,
            "lines": 0,
            "ocr_documents": 0,
            "searchable_pages": 0,
            "empty_pages": 0,
            "empty_page_numbers": [],
            "ignored_empty_pages": 0,
            "ignored_empty_page_numbers": [],
            "indexed_characters": 0,
        }
    page_items = doc.get("pages") or []
    pages = int(doc.get("page_count") or len(page_items) or 0)
    lines = int(doc.get("line_count") or 0)
    searchable_page_numbers = set()
    indexed_characters = 0
    empty_page_numbers = []
    ignored_empty_page_numbers = []
    if doc.get("type") == "pdf":
        use_sequential_numbers = bool(pages and len(page_items) == pages)
        for index, page in enumerate(page_items, 1):
            if use_sequential_numbers:
                page_number = index
            else:
                try:
                    page_number = int(page.get("page") or index)
                except (TypeError, ValueError):
                    page_number = index
            text = _compact_text(page.get("content", ""))
            if text:
                searchable_page_numbers.add(page_number)
                indexed_characters += len(text)
        if pages:
            empty_page_numbers = [
                page_number
                for page_number in range(1, pages + 1)
                if page_number not in searchable_page_numbers
            ]
            ignored_candidates = set(_normalize_page_numbers(doc.get("ignored_empty_pages"), pages))
            ignored_empty_page_numbers = [
                page_number
                for page_number in empty_page_numbers
                if page_number in ignored_candidates
            ]
            empty_page_numbers = [
                page_number
                for page_number in empty_page_numbers
                if page_number not in ignored_candidates
            ]
    else:
        for item in _iter_structure_text(doc.get("structure", [])):
            indexed_characters += len(_compact_text(item.get("text", "")))
    searchable_pages = len(searchable_page_numbers) if doc.get("type") == "pdf" else 0
    empty_pages = len(empty_page_numbers) if doc.get("type") == "pdf" else 0
    ignored_empty_pages = len(ignored_empty_page_numbers) if doc.get("type") == "pdf" else 0
    return {
        "pages": pages,
        "lines": lines,
        "searchable_pages": searchable_pages,
        "empty_pages": empty_pages,
        "empty_page_numbers": empty_page_numbers,
        "ignored_empty_pages": ignored_empty_pages,
        "ignored_empty_page_numbers": ignored_empty_page_numbers,
        "indexed_characters": indexed_characters,
        "ocr_documents": 1 if doc.get("text_source") == "ocr" else 0,
    }


def _metadata_coverage(meta):
    if not meta:
        return {
            "pages": 0,
            "lines": 0,
            "ocr_documents": 0,
            "searchable_pages": 0,
            "empty_pages": 0,
            "empty_page_numbers": [],
            "ignored_empty_pages": 0,
            "ignored_empty_page_numbers": [],
            "indexed_characters": 0,
        }
    stored_coverage = meta.get("index_coverage") if isinstance(meta.get("index_coverage"), dict) else {}
    return {
        "pages": int(meta.get("page_count") or 0),
        "lines": int(meta.get("line_count") or 0),
        "searchable_pages": int(stored_coverage.get("searchable_pages") or 0),
        "empty_pages": int(stored_coverage.get("empty_pages") or 0),
        "empty_page_numbers": [int(item) for item in (stored_coverage.get("empty_page_numbers") or []) if str(item).isdigit()],
        "ignored_empty_pages": int(stored_coverage.get("ignored_empty_pages") or 0),
        "ignored_empty_page_numbers": [
            int(item)
            for item in (stored_coverage.get("ignored_empty_page_numbers") or [])
            if str(item).isdigit()
        ],
        "indexed_characters": int(stored_coverage.get("indexed_characters") or 0),
        "ocr_documents": 1 if meta.get("text_source") == "ocr" else 0,
    }


def _normalize_page_numbers(page_numbers, page_count=0):
    normalized = set()
    max_page = int(page_count or 0)
    for item in page_numbers or []:
        try:
            number = int(item)
        except (TypeError, ValueError):
            continue
        if number <= 0:
            continue
        if max_page and number > max_page:
            continue
        normalized.add(number)
    return sorted(normalized)


def _page_range_summary(page_numbers, max_ranges=MAX_EMPTY_PAGE_RANGES_IN_SUMMARY):
    numbers = _normalize_page_numbers(page_numbers)
    if not numbers:
        return ""
    ranges = []
    start = previous = numbers[0]
    for number in numbers[1:]:
        if number == previous + 1:
            previous = number
            continue
        ranges.append((start, previous))
        start = previous = number
    ranges.append((start, previous))

    visible_ranges = ranges[:max_ranges]
    parts = [str(start) if start == end else f"{start}-{end}" for start, end in visible_ranges]
    suffix = ""
    if len(ranges) > max_ranges:
        suffix = f" 等 {len(numbers)} 页"
    return f"第 {'、'.join(parts)} 页{suffix}"


def _index_coverage_statement(coverage):
    page_count = int(coverage.get("pages") or 0)
    searchable_pages = int(coverage.get("searchable_pages") or 0)
    empty_pages = int(coverage.get("empty_pages") or 0)
    ignored_empty_pages = int(coverage.get("ignored_empty_pages") or 0)
    indexed_characters = int(coverage.get("indexed_characters") or 0)
    lines = int(coverage.get("lines") or 0)
    parts = []
    if page_count:
        parts.append(f"可检索文本页 {searchable_pages}/{page_count}")
    if empty_pages:
        parts.append(f"索引文本为空 {empty_pages} 页")
    if ignored_empty_pages:
        parts.append(f"已确认无需检索 {ignored_empty_pages} 页")
    if lines:
        parts.append(f"行 {lines}")
    if indexed_characters:
        parts.append(f"索引字符约 {indexed_characters} 个")
    return "；".join(parts) if parts else "暂无可检索文本统计"


def _ocr_review_info(doc=None, meta=None):
    source = doc or meta or {}
    is_ocr = source.get("text_source") == "ocr"
    raw_status = str(source.get("ocr_review_status") or "").strip()
    if raw_status not in OCR_REVIEW_STATUSES:
        raw_status = "pending" if is_ocr else ""
    sample_pages = _normalize_page_numbers(source.get("ocr_review_sample_pages") or [], source.get("page_count") or 0)
    return {
        "status": raw_status,
        "status_label": OCR_REVIEW_LABELS.get(raw_status, "非OCR文档"),
        "sample_pages": sample_pages,
        "sample_page_summary": _page_range_summary(sample_pages),
        "note": str(source.get("ocr_review_note") or ""),
        "reviewed_at": source.get("ocr_reviewed_at"),
    }


def _public_index_coverage(doc=None, meta=None):
    coverage = _document_coverage(doc) if doc else _metadata_coverage(meta or {})
    empty_page_numbers = coverage.get("empty_page_numbers") or []
    ignored_empty_page_numbers = coverage.get("ignored_empty_page_numbers") or []
    ocr_review = _ocr_review_info(doc=doc, meta=meta)
    return {
        "page_count": int(coverage.get("pages") or 0),
        "line_count": int(coverage.get("lines") or 0),
        "searchable_pages": int(coverage.get("searchable_pages") or 0),
        "empty_pages": int(coverage.get("empty_pages") or 0),
        "empty_page_numbers": empty_page_numbers,
        "empty_page_summary": _page_range_summary(empty_page_numbers),
        "ignored_empty_pages": int(coverage.get("ignored_empty_pages") or 0),
        "ignored_empty_page_numbers": ignored_empty_page_numbers,
        "ignored_empty_page_summary": _page_range_summary(ignored_empty_page_numbers),
        "indexed_characters": int(coverage.get("indexed_characters") or 0),
        "ocr": bool(coverage.get("ocr_documents")),
        "ocr_review": ocr_review,
        "ocr_review_status": ocr_review["status"],
        "ocr_review_status_label": ocr_review["status_label"],
        "ocr_review_sample_pages": ocr_review["sample_pages"],
        "ocr_review_sample_page_summary": ocr_review["sample_page_summary"],
        "ocr_review_note": ocr_review["note"],
        "ocr_reviewed_at": ocr_review["reviewed_at"],
        "coverage_statement": _index_coverage_statement(coverage),
    }


def _coverage_rate(searchable_pages, page_count):
    page_count = int(page_count or 0)
    searchable_pages = int(searchable_pages or 0)
    if page_count <= 0:
        return None
    return round(searchable_pages * 100 / page_count, 1)


def _index_coverage_status(item, coverage, available):
    if not available:
        return "unavailable"
    doc_type = item.get("type") or ""
    page_count = int(coverage.get("pages") or 0)
    searchable_pages = int(coverage.get("searchable_pages") or 0)
    empty_pages = int(coverage.get("empty_pages") or 0)
    ignored_empty_pages = int(coverage.get("ignored_empty_pages") or 0)
    indexed_characters = int(coverage.get("indexed_characters") or 0)
    line_count = int(coverage.get("lines") or 0)
    if doc_type == "pdf":
        if page_count and searchable_pages >= page_count and not empty_pages:
            return "complete"
        if page_count and ignored_empty_pages >= page_count and not empty_pages:
            return "complete"
        if page_count and searchable_pages <= 0:
            return "empty"
        if empty_pages:
            return "partial"
        return "complete" if indexed_characters else "empty"
    return "complete" if indexed_characters or line_count else "empty"


def _index_coverage_status_label(status):
    return {
        "complete": "覆盖完整",
        "partial": "部分页缺少文本",
        "empty": "无可检索文本",
        "unavailable": "索引文件缺失",
    }.get(status, "未知")


def _index_coverage_warning(status):
    return status in {"partial", "empty", "unavailable"}


def _index_coverage_document_entry(workspace, item):
    doc_id = item.get("doc_id")
    doc = _load_document(workspace, doc_id)
    available = bool(doc)
    coverage = _document_coverage(doc) if doc else _metadata_coverage(item)
    status = _index_coverage_status(item if item else doc or {}, coverage, available)
    coverage_statement = _index_coverage_statement(coverage)
    text_source = (doc or item or {}).get("text_source") or "indexed"
    ocr_review = _ocr_review_info(doc=doc, meta=item)
    ocr_review_status = ocr_review["status"]
    empty_page_numbers = coverage.get("empty_page_numbers") or []
    empty_page_summary = _page_range_summary(empty_page_numbers)
    if text_source == "ocr":
        coverage_statement += f"；OCR文本；{ocr_review['status_label']}"
    ignored_empty_pages = int(coverage.get("ignored_empty_pages") or 0)
    ignored_empty_page_numbers = coverage.get("ignored_empty_page_numbers") or []
    ignored_empty_page_summary = _page_range_summary(ignored_empty_page_numbers)
    if status == "unavailable":
        risk = "索引文件缺失，当前检索不会覆盖该文献。"
    elif status == "partial":
        page_hint = f"（{empty_page_summary}）" if empty_page_summary else ""
        risk = f"存在 {int(coverage.get('empty_pages') or 0)} 页索引文本为空{page_hint}，可能影响召回。"
        if ignored_empty_pages:
            risk += f" 已确认无需检索 {ignored_empty_pages} 页，不计入漏检风险。"
    elif status == "empty":
        page_hint = f"（{empty_page_summary}）" if empty_page_summary else ""
        risk = f"未发现可检索文本{page_hint}，扫描件质量或 OCR 抽取不足可能影响召回。"
    elif ignored_empty_pages:
        page_hint = f"（{ignored_empty_page_summary}）" if ignored_empty_page_summary else ""
        risk = f"已确认无需检索 {ignored_empty_pages} 页{page_hint}，不计入漏检风险。"
    elif text_source == "ocr" and ocr_review_status == "needs_reindex":
        risk = "OCR 抽样复核未通过，建议重新 OCR 或重新索引。"
    elif text_source == "ocr" and ocr_review_status != "accepted":
        risk = "OCR 文本已进入索引，但尚未抽样对照原页确认识别质量。"
    else:
        risk = "当前未发现索引缺口。"
    warning = _index_coverage_warning(status) or (text_source == "ocr" and ocr_review_status != "accepted")
    return {
        "doc_id": str(doc_id or ""),
        "doc_name": (doc or {}).get("doc_name") or item.get("doc_name") or str(doc_id or ""),
        "type": (doc or {}).get("type") or item.get("type") or "",
        "available": available,
        "status": status,
        "status_label": _index_coverage_status_label(status),
        "warning": warning,
        "page_count": int(coverage.get("pages") or 0),
        "line_count": int(coverage.get("lines") or 0),
        "searchable_pages": int(coverage.get("searchable_pages") or 0),
        "empty_pages": int(coverage.get("empty_pages") or 0),
        "empty_page_numbers": empty_page_numbers,
        "empty_page_summary": empty_page_summary,
        "ignored_empty_pages": ignored_empty_pages,
        "ignored_empty_page_numbers": ignored_empty_page_numbers,
        "ignored_empty_page_summary": ignored_empty_page_summary,
        "indexed_characters": int(coverage.get("indexed_characters") or 0),
        "coverage_rate": _coverage_rate(coverage.get("searchable_pages"), coverage.get("pages")),
        "ocr": bool(coverage.get("ocr_documents")),
        "ocr_review_status": ocr_review_status,
        "ocr_review_status_label": ocr_review["status_label"],
        "ocr_review_sample_pages": ocr_review["sample_pages"],
        "ocr_review_sample_page_summary": ocr_review["sample_page_summary"],
        "ocr_review_note": ocr_review["note"],
        "ocr_reviewed_at": ocr_review["reviewed_at"],
        "text_source": text_source,
        "coverage_statement": coverage_statement,
        "risk_statement": risk,
    }


def _intake_handling_policy():
    return {
        "title": "入库异常处理策略",
        "policies": [
            {
                "key": "empty_pages",
                "label": "空白页",
                "detection": "PDF 页没有进入可检索文本时列为空白页。",
                "handling": "可打开原页预览；确认为封面、目录空页或无需检索内容时，可标记为空白/无需检索。",
                "action": "仍需检索的空白页应重新 OCR 或重新索引。",
            },
            {
                "key": "bad_pages",
                "label": "坏页或抽取失败",
                "detection": "索引文件缺失、PDF 无可检索页或索引字符为空时列为抽取风险。",
                "handling": "保留原文件和当前索引记录，允许对文献发起重新索引任务。",
                "action": "如果原文件损坏或扫描质量差，先替换/修复原文件，再重新索引。",
            },
            {
                "key": "duplicate_documents",
                "label": "重复文献",
                "detection": "优先使用文件 hash 判断重复；历史索引缺少 hash 时回退到同名、同大小和内容 hash 校验。",
                "handling": "默认复用已有索引，不重复生成；文献列表默认隐藏同源重复索引。",
                "action": "需要审计时可通过 include_duplicates 查看重复记录。",
            },
            {
                "key": "same_filename",
                "label": "同名文件",
                "detection": "上传目录中已存在同名文件时先生成唯一保存路径，避免覆盖旧文件。",
                "handling": "同名但内容不同会作为新上传任务处理；同名且内容一致会复用已有索引。",
                "action": "建议业务侧补充来源、标签和上传人，后续阶段迁入数据库统一管理。",
            },
            {
                "key": "ocr_quality",
                "label": "OCR 质量",
                "detection": "OCR 生成的文本会标记 text_source=ocr，并进入待抽样复核状态。",
                "handling": "可记录 OCR 已抽检或 OCR 需重做；未抽检和需重做都计入风险。",
                "action": "抽检失败时重新 OCR 或重新索引，再复跑检索验收。",
            },
        ],
    }


def _build_index_coverage_report(workspace):
    documents = [
        _index_coverage_document_entry(workspace, item)
        for item in _document_list(workspace, include_hidden=False, include_duplicates=False)
    ]
    documents.sort(key=lambda item: (not item["warning"], item["doc_name"]))
    total_documents = len(documents)
    available_documents = sum(1 for item in documents if item["available"])
    unavailable_documents = total_documents - available_documents
    total_pages = sum(int(item.get("page_count") or 0) for item in documents)
    searchable_pages = sum(int(item.get("searchable_pages") or 0) for item in documents)
    empty_pages = sum(int(item.get("empty_pages") or 0) for item in documents)
    ignored_empty_pages = sum(int(item.get("ignored_empty_pages") or 0) for item in documents)
    total_lines = sum(int(item.get("line_count") or 0) for item in documents)
    indexed_characters = sum(int(item.get("indexed_characters") or 0) for item in documents)
    warning_documents = sum(1 for item in documents if item["warning"])
    ocr_documents = sum(1 for item in documents if item["ocr"])
    ocr_review_pending_documents = sum(1 for item in documents if item["ocr"] and item.get("ocr_review_status") == "pending")
    ocr_reviewed_documents = sum(1 for item in documents if item["ocr"] and item.get("ocr_review_status") == "accepted")
    ocr_reindex_required_documents = sum(1 for item in documents if item["ocr"] and item.get("ocr_review_status") == "needs_reindex")
    ocr_gap_documents = ocr_review_pending_documents + ocr_reindex_required_documents
    coverage_complete = bool(total_documents) and warning_documents == 0 and unavailable_documents == 0
    if not total_documents:
        status = "empty"
        coverage_statement = "当前文献库为空，请先上传并完成索引。"
        risk_statement = "暂无可评估索引覆盖。"
    else:
        status = "complete" if coverage_complete else "partial"
        coverage_parts = [f"当前库 {total_documents} 篇文献，已可检索 {available_documents}/{total_documents} 篇"]
        if total_pages:
            coverage_parts.append(f"可检索文本页 {searchable_pages}/{total_pages}")
        if total_lines:
            coverage_parts.append(f"行 {total_lines}")
        if indexed_characters:
            coverage_parts.append(f"索引字符约 {indexed_characters} 个")
        if ignored_empty_pages:
            coverage_parts.append(f"已确认无需检索 {ignored_empty_pages} 页")
        coverage_statement = "；".join(coverage_parts) + "。"

        risk_parts = []
        if warning_documents:
            risk_parts.append(f"索引缺口：{warning_documents} 篇文献需关注")
        if empty_pages:
            risk_parts.append(f"索引文本为空 {empty_pages} 页")
        if unavailable_documents:
            risk_parts.append(f"索引文件缺失 {unavailable_documents} 篇")
        if ignored_empty_pages:
            risk_parts.append(f"已确认无需检索 {ignored_empty_pages} 页不计入风险")
        if ocr_reindex_required_documents:
            risk_parts.append(f"OCR 抽检需重做 {ocr_reindex_required_documents} 篇")
        if ocr_review_pending_documents:
            risk_parts.append(f"OCR 待抽样复核 {ocr_review_pending_documents} 篇")
        elif ocr_documents:
            risk_parts.append(f"OCR 文本 {ocr_documents} 篇，已记录抽样复核状态")
        risk_statement = "；".join(risk_parts) + "。" if risk_parts else "当前未发现索引缺口，检索范围可覆盖全部已登记文献。"

    return {
        "summary": {
            "status": status,
            "coverage_complete": coverage_complete,
            "total_documents": total_documents,
            "available_documents": available_documents,
            "unavailable_documents": unavailable_documents,
            "pdf_documents": sum(1 for item in documents if item.get("type") == "pdf"),
            "markdown_documents": sum(1 for item in documents if item.get("type") in {"md", "markdown"}),
            "total_pages": total_pages,
            "searchable_pages": searchable_pages,
            "empty_pages": empty_pages,
            "ignored_empty_pages": ignored_empty_pages,
            "total_lines": total_lines,
            "indexed_characters": indexed_characters,
            "ocr_documents": ocr_documents,
            "ocr_review_pending_documents": ocr_review_pending_documents,
            "ocr_reviewed_documents": ocr_reviewed_documents,
            "ocr_reindex_required_documents": ocr_reindex_required_documents,
            "ocr_gap_documents": ocr_gap_documents,
            "ocr_gap_rate": _metric_rate(ocr_gap_documents, ocr_documents),
            "warning_documents": warning_documents,
            "coverage_rate": _coverage_rate(searchable_pages, total_pages),
            "coverage_statement": coverage_statement,
            "risk_statement": risk_statement,
        },
        "documents": documents,
        "handling_policy": _intake_handling_policy(),
        "notes": [
            "覆盖完整表示索引层面未发现空白页或缺失索引文件。",
            "索引文本为空的页面不会被关键词检索命中，需要重新 OCR 或检查 PDF 文本层。",
            "该报告说明检索边界；召回可信度还应结合可信度测试和原页复核一起判断。",
        ],
    }


def _merge_audit_coverage(audit_documents):
    summary = {
        "searchable_pages": 0,
        "empty_pages": 0,
        "indexed_characters": 0,
        "coverage_warning_documents": 0,
    }
    for document in audit_documents or []:
        searchable_pages = int(document.get("searchable_pages") or 0)
        empty_pages = int(document.get("empty_pages") or 0)
        indexed_characters = int(document.get("indexed_characters") or 0)
        summary["searchable_pages"] += searchable_pages
        summary["empty_pages"] += empty_pages
        summary["indexed_characters"] += indexed_characters
        if empty_pages or (document.get("searched") and int(document.get("page_count") or 0) and not searchable_pages):
            summary["coverage_warning_documents"] += 1
    return summary


def _normalized_source_counts(source_counts):
    counts = _empty_source_counts()
    for source, count in (source_counts or {}).items():
        counts[source] = int(count or 0)
    return counts


def _audit_document_entry(
    doc_id,
    doc=None,
    meta=None,
    searched=False,
    skipped=False,
    skipped_reason="",
    match_count=0,
    shown_match_count=0,
    source_counts=None,
    shown_source_counts=None,
):
    meta = meta or {}
    doc = doc or {}
    coverage = _document_coverage(doc) if doc else _metadata_coverage(meta)
    source_counts = _normalized_source_counts(source_counts)
    shown_source_counts = _normalized_source_counts(shown_source_counts)
    page_count = int(coverage["pages"] or 0)
    line_count = int(coverage["lines"] or 0)
    searchable_pages = int(coverage["searchable_pages"] or 0)
    empty_pages = int(coverage["empty_pages"] or 0)
    indexed_characters = int(coverage["indexed_characters"] or 0)
    text_source = doc.get("text_source") or meta.get("text_source") or "indexed"

    if skipped:
        coverage_statement = f"跳过：{skipped_reason or '索引文件不可用'}。"
    else:
        coverage_statement = f"已检索 {_index_coverage_statement(coverage)}"
        if text_source == "ocr":
            coverage_statement += " · OCR文本"
        coverage_statement += "。"

    match_count = int(match_count or 0)
    shown_match_count = int(shown_match_count or 0)
    if shown_match_count == match_count:
        return_statement = f"已展示 {shown_match_count}/{match_count} 处。"
    else:
        return_statement = f"当前展示 {shown_match_count}/{match_count} 处。"

    if skipped:
        participation_status = "skipped"
        participation_label = "未参与检索"
    elif match_count:
        participation_status = "matched"
        participation_label = "已检索有命中"
    else:
        participation_status = "searched_no_hit"
        participation_label = "已检索无命中"

    coverage_risk_reasons = []
    if skipped:
        coverage_risk_reasons.append(skipped_reason or "索引文件不可用")
    if empty_pages:
        coverage_risk_reasons.append(f"索引文本为空 {empty_pages} 页")
    if page_count and searchable_pages == 0 and (doc.get("type") or meta.get("type")) == "pdf":
        coverage_risk_reasons.append("PDF 没有可检索文本页")
    if searched and not indexed_characters:
        coverage_risk_reasons.append("索引字符为空")

    return {
        "doc_id": str(doc_id or ""),
        "doc_name": doc.get("doc_name") or meta.get("doc_name") or str(doc_id or ""),
        "type": doc.get("type") or meta.get("type") or "",
        "searched": bool(searched),
        "skipped": bool(skipped),
        "skipped_reason": skipped_reason or "",
        "participation_status": participation_status,
        "participation_label": participation_label,
        "coverage_risk": bool(coverage_risk_reasons),
        "coverage_risk_reason": "；".join(coverage_risk_reasons),
        "page_count": page_count,
        "line_count": line_count,
        "searchable_pages": searchable_pages,
        "empty_pages": empty_pages,
        "indexed_characters": indexed_characters,
        "index_coverage": _public_index_coverage(doc=doc, meta=meta),
        "text_source": text_source,
        "ocr": bool(coverage["ocr_documents"]),
        "match_count": match_count,
        "shown_match_count": shown_match_count,
        "source_counts": source_counts,
        "shown_source_counts": shown_source_counts,
        "verifiable_matches": int(source_counts.get("page") or 0),
        "verifiable_shown": int(shown_source_counts.get("page") or 0),
        "structure_clues": int(source_counts.get("structure") or 0),
        "metadata_clues": int(source_counts.get("metadata") or 0),
        "coverage_statement": coverage_statement,
        "match_return_statement": return_statement,
    }


def _apply_shown_counts_to_audit_documents(audit_documents, returned_documents):
    returned_by_doc = {document.get("doc_id"): document for document in returned_documents or []}
    for audit_document in audit_documents or []:
        returned_document = returned_by_doc.get(audit_document.get("doc_id"))
        if not returned_document:
            continue
        shown_source_counts = _normalized_source_counts(returned_document.get("shown_source_counts"))
        shown_match_count = int(returned_document.get("shown_match_count") or 0)
        audit_document["shown_match_count"] = shown_match_count
        audit_document["shown_source_counts"] = shown_source_counts
        audit_document["verifiable_shown"] = int(shown_source_counts.get("page") or 0)
        if shown_match_count == int(audit_document.get("match_count") or 0):
            audit_document["match_return_statement"] = f"已展示 {shown_match_count}/{audit_document['match_count']} 处。"
        else:
            audit_document["match_return_statement"] = f"当前展示 {shown_match_count}/{audit_document['match_count']} 处。"
    return audit_documents or []


def _build_evidence(
    search_type,
    mode,
    candidate_documents,
    searched_documents,
    skipped_documents,
    searched_pages,
    searched_lines,
    ocr_documents,
    documents,
    total_matches,
    strategy=None,
    query=None,
    audit_documents=None,
):
    shown_matches = sum(int(document.get("shown_match_count") or 0) for document in documents or [])
    source_count_documents = audit_documents if audit_documents is not None else documents
    source_counts = _merge_source_counts(source_count_documents, "source_counts")
    shown_source_counts = _merge_source_counts(documents, "shown_source_counts")
    matched_documents = sum(1 for document in source_count_documents or [] if int(document.get("match_count") or 0))
    coverage_summary = _merge_audit_coverage(audit_documents or [])
    trace = _new_search_trace(search_type)
    audit = _build_audit(
        search_type=search_type,
        query=query or "",
        mode=mode,
        strategy=strategy,
        candidate_documents=candidate_documents,
        searched_documents=searched_documents,
        skipped_documents=skipped_documents,
        searched_pages=searched_pages,
        searched_lines=searched_lines,
        ocr_documents=ocr_documents,
        matched_documents=matched_documents,
        total_matches=total_matches,
        shown_matches=shown_matches,
        source_counts=source_counts,
        shown_source_counts=shown_source_counts,
        coverage_summary=coverage_summary,
        audit_documents=audit_documents,
    )
    audit.update(trace)
    return {
        **trace,
        "search_type": search_type,
        "scope": {
            "mode": mode,
            "strategy": strategy or "",
            "candidate_documents": int(candidate_documents or 0),
            "searched_documents": int(searched_documents or 0),
            "skipped_documents": int(skipped_documents or 0),
            "matched_documents": matched_documents,
            "searched_pages": int(searched_pages or 0),
            "searched_lines": int(searched_lines or 0),
            "ocr_documents": int(ocr_documents or 0),
            "searchable_pages": int(coverage_summary.get("searchable_pages") or 0),
            "empty_pages": int(coverage_summary.get("empty_pages") or 0),
            "indexed_characters": int(coverage_summary.get("indexed_characters") or 0),
            "coverage_warning_documents": int(coverage_summary.get("coverage_warning_documents") or 0),
        },
        "matches": {
            "total": int(total_matches or 0),
            "shown": shown_matches,
            "source_counts": source_counts,
            "shown_source_counts": shown_source_counts,
        },
        "audit": audit,
        "source_labels": SOURCE_LABELS,
        "notes": [
            "原文命中可通过页码、索引原文片段和右侧原页图片复核。",
            "结构摘要线索用于章节定位，不等同于原文逐字出现。",
            "未命中只代表当前已索引文本和OCR结果中未发现；扫描件质量会影响覆盖率。",
        ],
    }


def _build_search_assurance(evidence):
    evidence = evidence or {}
    audit = evidence.get("audit") or {}
    skipped_documents = int(audit.get("skipped_documents") or 0)
    empty_pages = int(audit.get("empty_pages") or 0)
    coverage_warning_documents = int(audit.get("coverage_warning_documents") or 0)
    match_return_complete = bool(audit.get("match_return_complete"))

    risk_items = []
    if skipped_documents:
        risk_items.append(f"{skipped_documents} 篇文献没有进入本次检索，原因通常是索引文件缺失或不可读取")
    if empty_pages:
        risk_items.append(f"{empty_pages} 页索引文本为空，关键词检索不会覆盖这些页面")
    if coverage_warning_documents and not empty_pages:
        risk_items.append(f"{coverage_warning_documents} 篇文献存在索引覆盖风险")

    if risk_items:
        omission_risk_statement = f"注意：{'；'.join(risk_items)}。这部分内容可能造成漏检。"
    else:
        omission_risk_statement = "当前未发现文献跳过或空白索引页；检索遗漏风险主要来自原 PDF 文本层或 OCR 质量。"

    match_return_statement = audit.get("match_return_statement") or "暂无命中返回统计。"
    if not match_return_complete and audit.get("match_return_hint"):
        match_return_statement = f"{match_return_statement} {audit.get('match_return_hint')}"

    repair_actions = [
        {
            "key": "review_sources",
            "label": "复核命中来源",
            "detail": "优先查看原文命中，打开索引原文片段和原页图片核对上下文。",
        },
        {
            "key": "check_coverage",
            "label": "检查索引覆盖",
            "detail": "查看文献覆盖、空白页、跳过文献，确认本次检索边界。",
        },
    ]
    if skipped_documents or empty_pages or coverage_warning_documents:
        repair_actions.append(
            {
                "key": "repair_index",
                "label": "修复索引缺口",
                "detail": "对空白页或扫描页重新 OCR，并重新索引受影响文献。",
            }
        )
    if not match_return_complete and evidence.get("search_type") == "keyword":
        repair_actions.append(
            {
                "key": "show_all_matches",
                "label": "查看全部命中",
                "detail": "当前结果被截断时，继续结果内筛选或加载全部命中。",
            }
        )
    elif not match_return_complete:
        repair_actions.append(
            {
                "key": "refine_results",
                "label": "结果内筛选",
                "detail": "Research 结果较多时，在当前结果文献内继续输入关键词缩小范围。",
            }
        )

    risk_level = "warning" if (skipped_documents or empty_pages or coverage_warning_documents) else "ok"
    if not match_return_complete and risk_level == "ok":
        risk_level = "notice"

    return {
        "title": "本次检索可信度",
        "risk_level": risk_level,
        "scope_statement": " ".join(
            part
            for part in [
                audit.get("document_coverage_statement"),
                f"覆盖范围：{audit.get('index_coverage_statement')}。",
            ]
            if part
        ),
        "omission_risk_statement": omission_risk_statement,
        "match_return_statement": match_return_statement,
        "verification_statement": "原文命中可通过页码、索引原文片段和原页图片复核；结构摘要线索只用于章节定位，不等同于正文逐字出现。",
        "repair_actions": repair_actions,
    }


def _keyword_search_with_count(doc, keyword, limit=30):
    keyword = keyword.strip()
    if not keyword:
        return [], 0, _empty_source_counts()

    candidates = []
    if doc.get("type") == "pdf" and doc.get("pages"):
        for page in doc.get("pages", []):
            page_num = page.get("page")
            page_content = str(page.get("content", ""))
            page_framework = _find_framework_for_location(doc.get("structure", []), page_num, "pdf")
            page_candidates = []
            page_match_index = 0
            lines = page_content.splitlines()
            for line_number, line in enumerate(lines, 1):
                match_type = _keyword_match_type(line, keyword)
                if not match_type:
                    continue
                line_occurrences = _keyword_occurrence_count(line, keyword) if match_type == "exact" else 0
                page_candidates.append(
                    {
                        "location": page_num,
                        "line": line_number,
                        "location_label": f"第 {page_num} 页 · 第 {line_number} 行",
                        "text": line,
                        "title": "",
                        "framework": page_framework,
                        "source": "page",
                        "match_type": match_type,
                        "page_match_index": page_match_index + 1 if line_occurrences else None,
                    }
                )
                page_match_index += line_occurrences
            if not page_candidates:
                match_type = _keyword_match_type(page_content, keyword, allow_exact=False)
                if match_type:
                    page_candidates.append(
                        {
                            "location": page_num,
                            "line": None,
                            "location_label": f"第 {page_num} 页",
                            "text": _compact_text(page_content),
                            "title": "",
                            "framework": page_framework,
                            "source": "page",
                            "match_type": match_type,
                        }
                    )
            candidates.extend(page_candidates)
    else:
        for candidate in _iter_structure_text(doc.get("structure", [])):
            match_type = _keyword_match_type(candidate.get("text", ""), keyword)
            if not match_type:
                continue
            candidate["source"] = "structure"
            candidate["match_type"] = match_type
            candidates.append(candidate)

    source_counts = _source_counts(candidates)
    results = []
    total_count = 0
    for candidate in candidates:
        text = candidate.get("text", "")
        total_count += 1
        if len(results) < limit:
            results.append(
                {
                    "index": len(results) + 1,
                    "location": candidate.get("location"),
                    "location_label": candidate.get("location_label"),
                    "title": candidate.get("title", ""),
                    "framework": candidate.get("framework") or [],
                    "source": candidate.get("source"),
                    "match_type": candidate.get("match_type"),
                    "page_match_index": candidate.get("page_match_index"),
                    "snippet": _make_snippet(text, keyword),
                }
            )
    return results, total_count, source_counts


def _keyword_search(doc, keyword, limit=30):
    results, _total_count, _source_counts = _keyword_search_with_count(doc, keyword, limit)
    return results


def _keyword_search_documents(workspace, keyword, per_doc_limit=30, doc_limit=100, doc_ids=None):
    documents = []
    audit_documents = []
    searched_documents = 0
    skipped_documents = 0
    searched_pages = 0
    searched_lines = 0
    ocr_documents = 0
    if doc_ids is None:
        candidates = _document_list(workspace)
    else:
        seen = set()
        candidates = []
        for doc_id in doc_ids:
            doc_id = str(doc_id or "").strip()
            if not doc_id or doc_id in seen:
                continue
            if not _document_access_allowed(workspace, doc_id):
                continue
            seen.add(doc_id)
            candidates.append({"doc_id": doc_id})

    for item in candidates:
        doc_id = item["doc_id"]
        doc = _load_document(workspace, doc_id)
        if not doc:
            skipped_documents += 1
            audit_documents.append(
                _audit_document_entry(
                    doc_id,
                    meta=item,
                    searched=False,
                    skipped=True,
                    skipped_reason="索引文件缺失",
                )
            )
            continue
        searched_documents += 1
        coverage = _document_coverage(doc)
        searched_pages += coverage["pages"]
        searched_lines += coverage["lines"]
        ocr_documents += coverage["ocr_documents"]
        results, total_count, source_counts = _keyword_search_with_count(doc, keyword, per_doc_limit)
        audit_documents.append(
            _audit_document_entry(
                doc_id,
                doc=doc,
                meta=item,
                searched=True,
                skipped=False,
                match_count=total_count,
                source_counts=source_counts,
            )
        )
        if not results:
            continue
        documents.append(
            {
                "rank": 0,
                "doc_id": doc_id,
                "doc_name": doc.get("doc_name") or doc_id,
                "doc_description": doc.get("doc_description", ""),
                "type": doc.get("type", ""),
                "match_count": total_count,
                "shown_match_count": len(results),
                "source_counts": source_counts,
                "shown_source_counts": _source_counts(results),
                "results": results,
            }
        )

    total_matches = sum(int(document.get("match_count") or 0) for document in audit_documents)
    documents.sort(key=lambda item: (-item["match_count"], item["doc_name"]))
    documents = documents[:doc_limit]
    for rank, document in enumerate(documents, 1):
        document["rank"] = rank
    _apply_shown_counts_to_audit_documents(audit_documents, documents)
    return {
        "documents": documents,
        "audit_documents": audit_documents,
        "searched_documents": searched_documents,
        "skipped_documents": skipped_documents,
        "candidate_documents": len(candidates),
        "searched_pages": searched_pages,
        "searched_lines": searched_lines,
        "ocr_documents": ocr_documents,
        "total_matches": total_matches,
    }


def _append_unique_term(terms, seen, term):
    term = str(term or "").strip().lower()
    if len(term) < 2 or term in seen:
        return
    seen.add(term)
    terms.append(term)


def _expand_query_terms(query, terms, seen):
    normalized_query = _normalize_keyword_text(query)
    normalized_terms = {_normalize_keyword_text(term) for term in terms}
    for group in QUERY_EXPANSION_GROUPS:
        normalized_group = [_normalize_keyword_text(term) for term in group]
        activated = any(
            marker and (marker in normalized_query or marker in normalized_terms)
            for marker in normalized_group
        )
        if not activated:
            continue
        for term in group:
            _append_unique_term(terms, seen, term)


def _unique_terms(query):
    query = _compact_text(query)
    terms = []
    seen = set()
    for raw in TERM_RE.findall(query):
        term = raw.lower()
        if len(term) < 2:
            continue
        _append_unique_term(terms, seen, term)
        has_cjk = re.search(r"[\u4e00-\u9fff]", term)
        if has_cjk and len(term) > 4:
            for index in range(len(term) - 1):
                _append_unique_term(terms, seen, term[index : index + 2])
            for index in range(len(term) - 2):
                _append_unique_term(terms, seen, term[index : index + 3])

    _expand_query_terms(query, terms, seen)
    return terms or ([query.lower()] if query else [])


def _location_label(doc_type, node):
    if doc_type == "pdf":
        start = node.get("start_index") or node.get("page") or node.get("line_num")
        end = node.get("end_index") or start
        if start and end and start != end:
            return f"第 {start}-{end} 页"
        if start:
            return f"第 {start} 页"
        return "页 -"
    line_num = node.get("line_num")
    return f"行 {line_num}" if line_num else "行 -"


def _node_covers_location(doc_type, node, location):
    if not location:
        return False
    if doc_type == "pdf":
        start = node.get("start_index") or node.get("page")
        end = node.get("end_index") or start
        return bool(start and end and int(start) <= int(location) <= int(end))
    line_num = node.get("line_num")
    return bool(line_num and int(line_num) <= int(location))


def _find_framework_for_location(nodes, location, doc_type):
    best = []

    def visit(items, path):
        nonlocal best
        for node in items or []:
            title = _node_title(node)
            next_path = path + ([title] if title else [])
            if _node_covers_location(doc_type, node, location) and len(next_path) >= len(best):
                best = next_path
            visit(node.get("nodes") or [], next_path)

    visit(nodes, [])
    return best


def _iter_structure_units(nodes, doc_type, path=None):
    path = path or []
    for node in nodes or []:
        title = _node_title(node)
        framework = path + ([title] if title else [])
        text_parts = [
            title,
            node.get("summary", ""),
            node.get("prefix_summary", ""),
            node.get("text", ""),
        ]
        text = "\n".join(part for part in text_parts if part)
        if text:
            yield {
                "location": node.get("start_index") or node.get("line_num"),
                "line": None,
                "location_label": _location_label(doc_type, node),
                "title": title,
                "framework": framework,
                "source": "structure",
                "text": text,
            }
        yield from _iter_structure_units(node.get("nodes") or [], doc_type, framework)


def _iter_research_units(doc):
    doc_type = doc.get("type")
    structure = doc.get("structure", [])
    if doc_type == "pdf" and doc.get("pages"):
        for page in doc.get("pages", []):
            page_num = page.get("page")
            lines = str(page.get("content", "")).splitlines() or [page.get("content", "")]
            for line_number, line in enumerate(lines, 1):
                text = _compact_text(line)
                if not text:
                    continue
                framework = _find_framework_for_location(structure, page_num, doc_type)
                yield {
                    "location": page_num,
                    "line": line_number,
                    "location_label": f"第 {page_num} 页 · 第 {line_number} 行",
                    "title": framework[-1] if framework else "",
                    "framework": framework,
                    "source": "page",
                    "text": text,
                }
    yield from _iter_structure_units(structure, doc_type)


def _metadata_text(doc):
    tags = doc.get("tags") or []
    if isinstance(tags, str):
        tags_text = tags
    else:
        tags_text = " ".join(str(tag) for tag in tags)
    parts = [
        doc.get("doc_name", ""),
        doc.get("doc_description", ""),
        doc.get("source", ""),
        tags_text,
        doc.get("uploader", ""),
        doc.get("business_category", ""),
        doc.get("business_status", ""),
        os.path.basename(doc.get("path", "")),
    ]
    return "\n".join(str(part) for part in parts if part)


def _metadata_match(doc, query, terms):
    text = _metadata_text(doc)
    score, matched_terms = _score_research_text(text, query, terms)
    if score <= 0:
        return None
    lowered_query = query.lower()
    doc_name = str(doc.get("doc_name", ""))
    file_name = os.path.basename(doc.get("path", ""))
    metadata_exact_name = lowered_query in {doc_name.lower(), file_name.lower()}
    if query and lowered_query in doc_name.lower():
        title = "文献名称"
        score += 80
    elif query and lowered_query in file_name.lower():
        title = "原始文件名"
        score += 70
    else:
        title = "文档描述"
        score += 40
    return {
        "score": score,
        "location": None,
        "line": None,
        "location_label": "文献信息",
        "title": title,
        "framework": ["文献信息"],
        "source": "metadata",
        "metadata_exact_name": metadata_exact_name,
        "snippet": _best_snippet(text, query, matched_terms),
        "matched_terms": matched_terms[:6],
    }


def _score_research_text(text, query, terms):
    text = _compact_text(text)
    lowered = text.lower()
    lowered_query = query.lower()
    score = 0
    matched_terms = []

    if lowered_query and lowered_query in lowered:
        score += 100 + len(lowered_query)
        matched_terms.append(query)

    for term in terms:
        if term and term in lowered:
            score += 10 + min(len(term), 12)
            matched_terms.append(term)

    unique_terms = []
    seen_terms = set()
    for term in matched_terms:
        marker = term.lower()
        if marker in seen_terms:
            continue
        seen_terms.add(marker)
        unique_terms.append(term)
    return score, unique_terms


def _best_snippet(text, query, matched_terms):
    if query and query.lower() in _compact_text(text).lower():
        return _make_snippet(text, query, radius=120)
    for term in matched_terms:
        if term:
            return _make_snippet(text, term, radius=120)
    return _compact_text(text)[:240]


def _research_source_priority(match):
    if match.get("source") == "metadata" and match.get("metadata_exact_name"):
        return 0
    if match.get("source") == "page":
        return 1
    if match.get("source") == "structure":
        return 2
    if match.get("source") == "metadata":
        return 3
    return 4


def _looks_like_catalog_line(text):
    text = _compact_text(text)
    if re.search(r"\.{6,}|…{2,}", text):
        return True
    if re.match(r"^[图表]\s*\d+", text) and re.search(r"\d+\s*$", text):
        return True
    return False


def _research_body_priority(match):
    if match.get("source") != "page":
        return 0
    text = _compact_text(match.get("snippet", ""))
    if _looks_like_catalog_line(text):
        return 2
    if len(text) >= 20 and re.search(r"[。；，、,.!?！？;]", text):
        return 0
    return 1


def _research_exact_query_match(text, query):
    query = _compact_text(query)
    if not query:
        return False
    raw_text = str(text or "")
    if query.lower() in raw_text.lower():
        return True
    normalized_query = _normalize_keyword_text(query)
    return bool(normalized_query and normalized_query in _normalize_keyword_text(raw_text))


def _research_relevance_level(score):
    score = int(score or 0)
    if score >= 150:
        return "high"
    if score >= 70:
        return "medium"
    return "low"


def _research_relevance_details(match, query):
    source = match.get("source") or "unknown"
    matched_terms = [str(term) for term in (match.get("matched_terms") or []) if str(term).strip()]
    relevance_score = int(match.get("score") or 0)
    reasons = []
    searchable_text = "\n".join(
        part for part in [
            match.get("title", ""),
            match.get("snippet", ""),
            " ".join(match.get("framework") or []),
        ] if part
    )

    if _research_exact_query_match(searchable_text, query):
        relevance_score += 80
        reasons.append("完整查询或规范化查询直接命中")
    if matched_terms:
        relevance_score += min(len(matched_terms), 6) * 8
        reasons.append(f"命中 {min(len(matched_terms), 6)} 个查询词或扩展词")

    if source == "page":
        relevance_score += 40
        reasons.append("来自可复核原文")
        body_priority = _research_body_priority(match)
        if body_priority == 0:
            relevance_score += 25
            reasons.append("更像正文句子")
        elif body_priority == 2:
            relevance_score -= 35
            reasons.append("疑似目录或图表索引行，排序降权")
    elif source == "structure":
        relevance_score += 20
        reasons.append("来自结构摘要线索")
    elif source == "metadata":
        if match.get("metadata_exact_name"):
            relevance_score += 55
            reasons.append("文献名称精确命中")
        else:
            relevance_score += 10
            reasons.append("来自文献信息线索")

    return {
        "relevance_score": relevance_score,
        "relevance_level": _research_relevance_level(relevance_score),
        "relevance_explanation": "；".join(reasons) if reasons else "基础关键词命中。",
    }


def _annotate_research_relevance(matches, query):
    for match in matches or []:
        match.update(_research_relevance_details(match, query))
    return matches or []


DOCUMENT_RANKING_TIER_LABELS = {
    "document_name": "文献名称优先",
    "page": "原文证据优先",
    "structure": "结构线索优先",
    "metadata_name": "文献名称线索",
    "metadata": "文献信息线索",
    "none": "无命中",
}


def _research_source_count_summary(source_counts):
    source_counts = _normalized_source_counts(source_counts)
    parts = []
    for source, label in (
        ("page", "原文可复核命中"),
        ("structure", "结构摘要线索"),
        ("metadata", "文献信息线索"),
    ):
        count = int(source_counts.get(source) or 0)
        if count:
            parts.append(f"{label} {count} 处")
    return "，".join(parts) if parts else "暂无命中来源"


def _research_core_query_terms(query):
    query = _compact_text(query)
    terms = []
    seen = set()
    for raw in TERM_RE.findall(query):
        term = str(raw or "").strip().lower()
        if len(term) < 2 or term in seen:
            continue
        seen.add(term)
        terms.append(term)
    return terms or ([query.lower()] if query else [])


def _research_document_query_coverage(document, query):
    terms = _research_core_query_terms(query)
    if not terms:
        return {
            "query_term_coverage_count": 0,
            "query_term_coverage_total": 0,
            "query_term_coverage_ratio": 0,
            "query_term_coverage_characters": 0,
            "query_term_coverage_terms": [],
        }
    separator = chr(10)
    matches = document.get("matches") or []
    match_text = separator.join(
        separator.join(
            [
                str(match.get("title") or ""),
                str(match.get("snippet") or ""),
                " ".join(match.get("framework") or []),
                " ".join(str(term) for term in (match.get("matched_terms") or [])),
            ]
        )
        for match in matches
    )
    searchable_text = separator.join(
        [
            str(document.get("doc_name") or ""),
            str(document.get("doc_description") or ""),
            match_text,
        ]
    )
    lowered_text = searchable_text.lower()
    normalized_text = _normalize_keyword_text(searchable_text)
    covered_terms = []
    for term in terms:
        normalized_term = _normalize_keyword_text(term)
        if term in lowered_text or (normalized_term and normalized_term in normalized_text):
            covered_terms.append(term)
    return {
        "query_term_coverage_count": len(covered_terms),
        "query_term_coverage_total": len(terms),
        "query_term_coverage_ratio": round(len(covered_terms) / len(terms), 4),
        "query_term_coverage_characters": sum(len(term) for term in covered_terms),
        "query_term_coverage_terms": covered_terms,
    }


def _research_metadata_name_hit(match):
    return match.get("source") == "metadata" and match.get("title") in {"文献名称", "原始文件名"}


def _research_document_ranking_details(document, search_strategy, query):
    source_counts = _normalized_source_counts(document.get("source_counts"))
    query_coverage = _research_document_query_coverage(document, query)
    matches = document.get("matches") or []
    page_hits = int(source_counts.get("page") or 0)
    structure_hits = int(source_counts.get("structure") or 0)
    metadata_hits = int(source_counts.get("metadata") or 0)
    best_relevance_score = max(
        [int(match.get("relevance_score") or match.get("score") or 0) for match in matches] or [0]
    )
    exact_name_hit = any(match.get("metadata_exact_name") for match in matches)
    name_hit = any(_research_metadata_name_hit(match) for match in matches)

    if search_strategy == "document_first" and (exact_name_hit or name_hit):
        tier = "document_name"
        priority = 400
        reason = "查询直接指向文献名称，先在命中文献内检索并返回证据"
    elif page_hits:
        tier = "page"
        priority = 300
        reason = "该文献存在可通过页码、索引片段和原页复核的原文命中"
    elif structure_hits:
        tier = "structure"
        priority = 200
        reason = "该文献存在结构摘要线索，但需要继续打开章节或原文复核"
    elif exact_name_hit or name_hit:
        tier = "metadata_name"
        priority = 120
        reason = "该文献名称或原始文件名命中查询，可用于定位文献"
    elif metadata_hits:
        tier = "metadata"
        priority = 100
        reason = "该文献仅在标题、描述等文献信息中命中"
    else:
        tier = "none"
        priority = 0
        reason = "当前返回结果没有可识别的命中来源"

    covered_count = int(query_coverage.get("query_term_coverage_count") or 0)
    covered_total = int(query_coverage.get("query_term_coverage_total") or 0)
    covered_terms = "、".join(query_coverage.get("query_term_coverage_terms") or [])
    coverage_statement = f"核心查询词覆盖 {covered_count}/{covered_total}"
    if covered_terms:
        coverage_statement += f"（{covered_terms}）"
    explanation = (
        f"{reason}；{coverage_statement}；来源分布：{_research_source_count_summary(source_counts)}；"
        f"最高片段相关性 {best_relevance_score} 分。"
    )
    return {
        "ranking_priority": priority,
        "ranking_tier": tier,
        "ranking_tier_label": DOCUMENT_RANKING_TIER_LABELS.get(tier, tier),
        "ranking_explanation": explanation,
        "best_relevance_score": best_relevance_score,
        **query_coverage,
    }


def _research_document_sort_key(item):
    source_counts = _normalized_source_counts(item.get("source_counts"))
    return (
        -int(item.get("ranking_priority") or 0),
        -int(item.get("query_term_coverage_count") or 0),
        -float(item.get("query_term_coverage_ratio") or 0),
        -int(item.get("query_term_coverage_characters") or 0),
        -int(item.get("best_relevance_score") or 0),
        -int(item.get("relevance_score") or item.get("score") or 0),
        -int(source_counts.get("page") or 0),
        -int(source_counts.get("structure") or 0),
        -int(item.get("score") or 0),
        -int(item.get("match_count") or 0),
        str(item.get("doc_name") or ""),
    )


def _research_location_sort_value(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return 10**9


def _research_match_sort_key(match):
    return (
        _research_source_priority(match),
        _research_body_priority(match),
        -int(match.get("relevance_score") or match.get("score") or 0),
        _research_location_sort_value(match.get("location")),
        _research_location_sort_value(match.get("line")),
        -match.get("score", 0),
        str(match.get("location_label") or ""),
    )


def _research_diversity_key(match):
    source = match.get("source") or "unknown"
    if source == "page":
        return (source, match.get("location"))
    if source == "structure":
        return (source, tuple(match.get("framework") or []), match.get("location_label"))
    if source == "metadata":
        return (source, match.get("title"), bool(match.get("metadata_exact_name")))
    return (source, match.get("location_label"))


def _diversify_research_matches(matches):
    grouped = {}
    group_order = []
    for match in matches:
        key = _research_diversity_key(match)
        if key not in grouped:
            grouped[key] = []
            group_order.append(key)
        grouped[key].append(match)

    diversified = []
    while group_order:
        next_group_order = []
        for key in group_order:
            items = grouped[key]
            diversified.append(items.pop(0))
            if items:
                next_group_order.append(key)
        group_order = next_group_order
    return diversified


def _research_document(doc, query, per_doc_limit, include_metadata=True):
    terms = _unique_terms(query)
    matches = []
    seen = set()

    if include_metadata:
        metadata_match = _metadata_match(doc, query, terms)
        if metadata_match:
            matches.append(metadata_match)
            seen.add((metadata_match.get("location_label"), metadata_match.get("title"), metadata_match.get("snippet")))

    for unit in _iter_research_units(doc):
        score, matched_terms = _score_research_text(unit.get("text", ""), query, terms)
        if score <= 0:
            continue
        snippet = _best_snippet(unit.get("text", ""), query, matched_terms)
        key = (unit.get("location_label"), unit.get("title"), snippet)
        if key in seen:
            continue
        seen.add(key)
        matches.append(
            {
                "score": score,
                "location": unit.get("location"),
                "line": unit.get("line"),
                "location_label": unit.get("location_label"),
                "title": unit.get("title", ""),
                "framework": unit.get("framework") or [],
                "source": unit.get("source", "structure"),
                "snippet": snippet,
                "matched_terms": matched_terms[:6],
            }
        )

    matches = _annotate_research_relevance(matches, query)
    matches.sort(key=_research_match_sort_key)
    matches = _diversify_research_matches(matches)
    total_count = len(matches)
    source_counts = _source_counts(matches)
    matches = matches[:per_doc_limit]
    for index, match in enumerate(matches, 1):
        match["index"] = index
    return matches, total_count, source_counts


def _metadata_matched_doc_ids(workspace, doc_ids, query):
    terms = _unique_terms(query)
    matches = []
    skipped = 0
    for candidate_doc_id in doc_ids:
        doc = _load_document(workspace, candidate_doc_id)
        if not doc:
            skipped += 1
            continue
        match = _metadata_match(doc, query, terms)
        if not match:
            continue
        matches.append((candidate_doc_id, match["score"]))
    matches.sort(key=lambda item: (-item[1], item[0]))
    return [doc_id for doc_id, _score in matches], skipped


def _document_name_query_score(doc, query):
    query = _compact_text(query).lower()
    if not query:
        return 0
    names = []
    doc_name = str(doc.get("doc_name") or "")
    file_name = os.path.basename(doc.get("path", ""))
    for value in (doc_name, file_name):
        value = _compact_text(value).lower()
        if not value:
            continue
        names.append(value)
        stem, _ext = os.path.splitext(value)
        if stem:
            names.append(stem)

    for name in names:
        if query == name:
            return 100
        if re.search(rf"(?<![A-Za-z0-9_.-]){re.escape(name)}(?![A-Za-z0-9_.-])", query):
            return 90
    return 0


def _document_name_matched_doc_ids(workspace, doc_ids, query):
    matches = []
    skipped = 0
    for candidate_doc_id in doc_ids:
        doc = _load_document(workspace, candidate_doc_id)
        if not doc:
            skipped += 1
            continue
        score = _document_name_query_score(doc, query)
        if score <= 0:
            continue
        matches.append((candidate_doc_id, score))
    matches.sort(key=lambda item: (-item[1], item[0]))
    return [doc_id for doc_id, _score in matches], skipped


def _safe_int(value, default, min_value, max_value):
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = default
    return max(min_value, min(number, max_value))


def _research_search(workspace, query, mode, doc_id=None, per_doc_limit=8, doc_limit=20):
    if mode == "single":
        if doc_id and _document_access_allowed(workspace, doc_id):
            doc_ids = [doc_id]
            candidate_items = [{"doc_id": doc_id}]
            candidate_documents = 1
        else:
            doc_ids = []
            candidate_items = []
            candidate_documents = 0
        search_strategy = "single_document"
        skipped_documents = 0
    else:
        all_items = _document_list(workspace)
        item_by_id = {item["doc_id"]: item for item in all_items}
        all_doc_ids = [item["doc_id"] for item in all_items]
        name_doc_ids, _name_skipped_documents = _document_name_matched_doc_ids(workspace, all_doc_ids, query)
        if name_doc_ids:
            doc_ids = name_doc_ids
            candidate_items = [item_by_id.get(candidate_doc_id, {"doc_id": candidate_doc_id}) for candidate_doc_id in doc_ids]
            search_strategy = "document_first"
            skipped_documents = 0
        else:
            doc_ids = all_doc_ids
            candidate_items = all_items
            search_strategy = "library"
            skipped_documents = 0
        candidate_documents = len(doc_ids)

    documents = []
    audit_documents = []
    searched_documents = 0
    searched_pages = 0
    searched_lines = 0
    ocr_documents = 0
    for item in candidate_items:
        candidate_doc_id = item["doc_id"]
        doc = _load_document(workspace, candidate_doc_id)
        if not doc:
            skipped_documents += 1
            audit_documents.append(
                _audit_document_entry(
                    candidate_doc_id,
                    meta=item,
                    searched=False,
                    skipped=True,
                    skipped_reason="索引文件缺失",
                )
            )
            continue
        searched_documents += 1
        coverage = _document_coverage(doc)
        searched_pages += coverage["pages"]
        searched_lines += coverage["lines"]
        ocr_documents += coverage["ocr_documents"]
        matches, total_count, source_counts = _research_document(doc, query, per_doc_limit=per_doc_limit, include_metadata=True)
        audit_documents.append(
            _audit_document_entry(
                candidate_doc_id,
                doc=doc,
                meta=item,
                searched=True,
                skipped=False,
                match_count=total_count,
                source_counts=source_counts,
            )
        )
        if not matches:
            continue
        score = sum(match["score"] for match in matches)
        relevance_score = sum(int(match.get("relevance_score") or match["score"]) for match in matches)
        document_result = {
            "rank": 0,
            "doc_id": candidate_doc_id,
            "doc_name": doc.get("doc_name") or candidate_doc_id,
            "doc_description": doc.get("doc_description", ""),
            "type": doc.get("type", ""),
            "match_count": total_count,
            "shown_match_count": len(matches),
            "source_counts": source_counts,
            "shown_source_counts": _source_counts(matches),
            "score": score,
            "relevance_score": relevance_score,
            "matches": matches,
        }
        document_result.update(_research_document_ranking_details(document_result, search_strategy, query))
        documents.append(document_result)

    total_matches = sum(int(document.get("match_count") or 0) for document in audit_documents)
    documents.sort(key=_research_document_sort_key)
    documents = documents[:doc_limit]
    for rank, document in enumerate(documents, 1):
        document["rank"] = rank
    _apply_shown_counts_to_audit_documents(audit_documents, documents)
    return {
        "documents": documents,
        "audit_documents": audit_documents,
        "total_matches": total_matches,
        "searched_documents": searched_documents,
        "skipped_documents": skipped_documents,
        "searched_pages": searched_pages,
        "searched_lines": searched_lines,
        "ocr_documents": ocr_documents,
        "search_strategy": search_strategy,
        "candidate_documents": candidate_documents,
    }


EVALUATION_SCOPE_LABELS = {
    "single": "单文献精确检索",
    "library": "全库检索",
    "refined": "结果内范围复检",
}


def _evaluation_keyword_from_text(text):
    text = _compact_text(text)
    for term in TERM_RE.findall(text):
        term = term.strip()
        if not term:
            continue
        if re.search(r"[\u4e00-\u9fff]", term):
            if len(term) >= 6:
                return term[:8]
            if len(term) >= 2:
                return term
        elif len(term) >= 4:
            return term[:12]
    return text[:12].strip() if len(text) >= 2 else ""


def _evaluation_source_units(doc):
    if doc.get("type") == "pdf" and doc.get("pages"):
        for page in doc.get("pages", []):
            page_num = page.get("page")
            for line_number, line in enumerate(str(page.get("content", "")).splitlines(), 1):
                text = _compact_text(line)
                if len(text) < 2:
                    continue
                yield {
                    "source": "page",
                    "location": page_num,
                    "line": line_number,
                    "location_label": f"第 {page_num} 页 · 第 {line_number} 行",
                    "text": text,
                }
        return

    for item in _iter_structure_text(doc.get("structure", [])):
        text = _compact_text(item.get("text", ""))
        if len(text) < 2:
            continue
        yield {
            "source": "structure",
            "location": item.get("location"),
            "line": None,
            "location_label": item.get("location_label") or "行 -",
            "text": text,
        }


def _build_evaluation_cases(workspace, sample_size):
    grouped_cases = []
    candidate_count = 0
    for item in _document_list(workspace):
        doc_id = item.get("doc_id")
        doc = _load_document(workspace, doc_id)
        if not doc:
            continue

        cases_for_doc = []
        for unit in _evaluation_source_units(doc):
            keyword = _evaluation_keyword_from_text(unit.get("text", ""))
            if not keyword:
                continue
            case_key = "|".join(
                [
                    str(doc_id),
                    str(unit.get("source") or ""),
                    str(unit.get("location") or ""),
                    str(unit.get("line") or ""),
                    keyword,
                ]
            )
            case_id = hashlib.sha1(case_key.encode("utf-8")).hexdigest()[:12]
            cases_for_doc.append(
                {
                    "case_id": case_id,
                    "doc_id": doc_id,
                    "doc_name": doc.get("doc_name") or item.get("doc_name") or doc_id,
                    "keyword": keyword,
                    "expected": {
                        "doc_id": doc_id,
                        "doc_name": doc.get("doc_name") or item.get("doc_name") or doc_id,
                        "source": unit.get("source"),
                        "location": unit.get("location"),
                        "line": unit.get("line"),
                        "location_label": unit.get("location_label"),
                        "fragment": _make_snippet(unit.get("text", ""), keyword, radius=42),
                        "text_source": doc.get("text_source") or "indexed",
                    },
                }
            )
        if cases_for_doc:
            cases_for_doc.sort(key=lambda case: (str(case["expected"].get("location") or ""), str(case["expected"].get("line") or ""), case["keyword"]))
            candidate_count += len(cases_for_doc)
            grouped_cases.append(cases_for_doc)

    selected = []
    cursor = 0
    while len(selected) < sample_size and grouped_cases:
        next_groups = []
        for cases in grouped_cases:
            if cursor < len(cases) and len(selected) < sample_size:
                selected.append(cases[cursor])
            if cursor + 1 < len(cases):
                next_groups.append(cases)
        grouped_cases = next_groups
        cursor += 1
    return selected, candidate_count


def _build_acceptance_baseline(workspace, sample_size):
    cases, candidate_count = _build_evaluation_cases(workspace, sample_size)
    trace = {
        "baseline_id": f"baseline-{uuid.uuid4().hex[:12]}",
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    coverage = _build_index_coverage_report(workspace)
    baseline = {
        **trace,
        "exists": True,
        "sample_size": int(sample_size),
        "candidate_case_count": int(candidate_count or 0),
        "case_count": len(cases),
        "cases": cases,
        "coverage_summary_at_creation": coverage.get("summary") or {},
        "sample_policy": {
            "strategy": "已保存基准集：从当前文献库已索引文本中确定性抽取并持久化，后续复跑使用同一批样本。",
            "checks": "复跑时每条样本仍验证单文献精确检索、全库检索、结果内范围复检。",
            "limits": "基准集只覆盖创建时抽到的已索引文本；新增文献或大规模重建索引后建议重新生成基准集。",
        },
    }
    _write_json(_acceptance_baseline_path(workspace), baseline)
    return baseline


def _empty_acceptance_baseline():
    return {
        "exists": False,
        "baseline_id": "",
        "created_at": "",
        "sample_size": 0,
        "candidate_case_count": 0,
        "case_count": 0,
        "cases": [],
        "sample_policy": {
            "strategy": "暂无已保存基准集，请先保存当前样本为基准集。",
            "checks": "",
            "limits": "",
        },
        "message": "暂无已保存基准集，请先保存当前样本为基准集。",
    }


def _load_acceptance_baseline(workspace):
    path = _acceptance_baseline_path(workspace)
    if not path.exists():
        return _empty_acceptance_baseline()
    try:
        data = _read_json(path)
    except (json.JSONDecodeError, OSError):
        return _empty_acceptance_baseline()
    if not isinstance(data, dict) or not isinstance(data.get("cases"), list):
        return _empty_acceptance_baseline()
    data["exists"] = True
    data["case_count"] = len(data.get("cases") or [])
    data["sample_size"] = int(data.get("sample_size") or data["case_count"])
    data["candidate_case_count"] = int(data.get("candidate_case_count") or data["case_count"])
    data.setdefault("sample_policy", _empty_acceptance_baseline()["sample_policy"])
    return data


def _result_matches_evaluation_case(result, case):
    expected = case.get("expected") or {}
    return (
        str(result.get("source") or "") == str(expected.get("source") or "")
        and str(result.get("location") or "") == str(expected.get("location") or "")
        and str(result.get("location_label") or "") == str(expected.get("location_label") or "")
    )


def _check_results_for_evaluation_case(results, case):
    for result in results or []:
        if _result_matches_evaluation_case(result, case):
            return True
    return False


def _evaluation_check(label, passed, total_matches, shown_matches, detail):
    return {
        "label": label,
        "passed": bool(passed),
        "total_matches": int(total_matches or 0),
        "shown_matches": int(shown_matches or 0),
        "detail": detail,
    }


def _run_evaluation_case(workspace, case):
    started_at = time.perf_counter()
    keyword = case["keyword"]
    expected = case["expected"]
    doc = _load_document(workspace, expected.get("doc_id"))
    checks = {}

    if not doc:
        missing = _evaluation_check(EVALUATION_SCOPE_LABELS["single"], False, 0, 0, "预期文献索引文件缺失。")
        checks["single"] = missing
        checks["library"] = _evaluation_check(EVALUATION_SCOPE_LABELS["library"], False, 0, 0, "预期文献索引文件缺失。")
        checks["refined"] = _evaluation_check(EVALUATION_SCOPE_LABELS["refined"], False, 0, 0, "预期文献索引文件缺失。")
        return {**case, "status": "failed", "checks": checks, "latency_ms": round((time.perf_counter() - started_at) * 1000, 2)}

    single_results, single_total, _single_source_counts = _keyword_search_with_count(doc, keyword, limit=5000)
    single_passed = _check_results_for_evaluation_case(single_results, case)
    checks["single"] = _evaluation_check(
        EVALUATION_SCOPE_LABELS["single"],
        single_passed,
        single_total,
        len(single_results),
        "预期页码/行号已命中。" if single_passed else "单文献检索未返回预期页码/行号。",
    )

    library_result = _keyword_search_documents(workspace, keyword, per_doc_limit=5000, doc_limit=200)
    library_doc = next((item for item in library_result["documents"] if item.get("doc_id") == expected.get("doc_id")), None)
    library_results = library_doc.get("results", []) if library_doc else []
    library_passed = _check_results_for_evaluation_case(library_results, case)
    checks["library"] = _evaluation_check(
        EVALUATION_SCOPE_LABELS["library"],
        library_passed,
        library_result["total_matches"],
        sum(int(item.get("shown_match_count") or 0) for item in library_result["documents"]),
        "全库检索可定位到预期文献和页码/行号。" if library_passed else "全库检索未返回预期文献或预期页码/行号。",
    )

    refined_doc_ids = [item.get("doc_id") for item in library_result["documents"] if item.get("doc_id")]
    refined_result = _keyword_search_documents(workspace, keyword, per_doc_limit=5000, doc_limit=200, doc_ids=refined_doc_ids)
    refined_doc = next((item for item in refined_result["documents"] if item.get("doc_id") == expected.get("doc_id")), None)
    refined_results = refined_doc.get("results", []) if refined_doc else []
    refined_passed = _check_results_for_evaluation_case(refined_results, case)
    checks["refined"] = _evaluation_check(
        EVALUATION_SCOPE_LABELS["refined"],
        refined_passed,
        refined_result["total_matches"],
        sum(int(item.get("shown_match_count") or 0) for item in refined_result["documents"]),
        "结果内范围复检仍可定位到预期页码/行号。" if refined_passed else "结果内范围复检未返回预期页码/行号。",
    )

    passed = all(check["passed"] for check in checks.values())
    return {
        **case,
        "status": "passed" if passed else "failed",
        "checks": checks,
        "latency_ms": round((time.perf_counter() - started_at) * 1000, 2),
    }


def _build_evaluation_report_from_cases(workspace, cases, sample_size, candidate_count):
    evaluated_cases = [_run_evaluation_case(workspace, case) for case in cases]
    passed_cases = sum(1 for case in evaluated_cases if case["status"] == "passed")
    failed_cases = len(evaluated_cases) - passed_cases
    scope_summary = {}
    for scope, label in EVALUATION_SCOPE_LABELS.items():
        total = len(evaluated_cases)
        passed = sum(1 for case in evaluated_cases if case.get("checks", {}).get(scope, {}).get("passed"))
        scope_summary[scope] = {
            "label": label,
            "total": total,
            "passed": passed,
            "failed": total - passed,
        }

    status = "empty" if not evaluated_cases else ("passed" if failed_cases == 0 else "failed")
    pass_rate = round((passed_cases / len(evaluated_cases)) * 100, 2) if evaluated_cases else 0
    metrics = {
        "recall": _pass_rate_metric(passed_cases, len(evaluated_cases)),
        "accuracy": _pass_rate_metric(passed_cases, len(evaluated_cases)),
        "latency_ms": _latency_metric(evaluated_cases),
    }
    return {
        "status": status,
        "sample_size": int(sample_size),
        "candidate_case_count": candidate_count,
        "case_count": len(evaluated_cases),
        "passed_cases": passed_cases,
        "failed_cases": failed_cases,
        "pass_rate": pass_rate,
        "scope_summary": scope_summary,
        "metrics": metrics,
        "cases": evaluated_cases,
        "notes": [
            "评测样本从已索引文本中确定性抽取，检查预期文献、页码/行号是否能被真实检索链路找回。",
            "该报告验证索引内召回可信度；若原 PDF 文本抽取或 OCR 本身缺失，仍需结合索引覆盖清单判断。",
        ],
    }


def _build_evaluation_report(workspace, sample_size):
    cases, candidate_count = _build_evaluation_cases(workspace, sample_size)
    return _build_evaluation_report_from_cases(workspace, cases, sample_size, candidate_count)


def _manual_research_check(label, passed, detail):
    return {
        "label": label,
        "passed": bool(passed),
        "detail": detail,
    }


def _load_manual_research_cases(cases=None):
    if cases is None:
        if not MANUAL_RESEARCH_CASES_PATH.exists():
            return []
        try:
            data = _read_json(MANUAL_RESEARCH_CASES_PATH)
        except (json.JSONDecodeError, OSError):
            return []
        cases = data.get("cases") if isinstance(data, dict) else data
    elif isinstance(cases, dict):
        cases = cases.get("cases")

    normalized_cases = []
    for index, item in enumerate(cases or [], 1):
        if not isinstance(item, dict):
            continue
        query = _compact_text(item.get("query") or "")
        expected = item.get("expected") if isinstance(item.get("expected"), dict) else {}
        if not query or not expected:
            continue
        case_id = str(item.get("case_id") or "").strip()
        if not case_id:
            case_key = json.dumps({"query": query, "expected": expected}, ensure_ascii=False, sort_keys=True)
            case_id = hashlib.sha1(case_key.encode("utf-8")).hexdigest()[:12]
        max_rank = _safe_int(expected.get("max_rank"), default=3, min_value=1, max_value=200)
        top_k = _safe_int(item.get("top_k"), default=max_rank, min_value=1, max_value=200)
        normalized_cases.append(
            {
                "case_id": case_id,
                "title": str(item.get("title") or f"人工标注用例 {index}"),
                "query": query,
                "expected": {
                    **expected,
                    "max_rank": max_rank,
                },
                "forbidden": item.get("forbidden") if isinstance(item.get("forbidden"), list) else [],
                "top_k": top_k,
                "tags": [str(tag) for tag in (item.get("tags") or [])],
                "notes": str(item.get("notes") or ""),
            }
        )
    return normalized_cases


def _manual_document_matches_rule(document, rule):
    rule = rule or {}
    doc_id = str(document.get("doc_id") or document.get("id") or "")
    doc_name = str(document.get("doc_name") or "")
    if rule.get("doc_id") and str(rule.get("doc_id")) != doc_id:
        return False
    expected_name = str(rule.get("doc_name") or "").strip().lower()
    if expected_name and expected_name != doc_name.lower():
        return False
    name_contains = str(rule.get("doc_name_contains") or "").strip().lower()
    if name_contains and name_contains not in doc_name.lower():
        return False
    return bool(rule.get("doc_id") or expected_name or name_contains)


def _manual_expected_document_available(workspace, expected):
    for item in _document_list(workspace):
        if not _manual_document_matches_rule(item, expected):
            continue
        if _load_document(workspace, item.get("doc_id")):
            return True, item
    return False, None


def _manual_required_sources_passed(document, expected):
    required_sources = [str(source) for source in (expected.get("required_sources") or []) if str(source).strip()]
    if not required_sources:
        return True, "未限定命中来源。"
    source_counts = _normalized_source_counts(document.get("source_counts") if document else {})
    matched_sources = [source for source in required_sources if int(source_counts.get(source) or 0)]
    if matched_sources:
        return True, f"命中来源满足要求：{', '.join(matched_sources)}。"
    return False, f"未在预期文献中发现要求来源：{', '.join(required_sources)}。"


def _manual_required_terms_passed(document, expected):
    terms = [str(term).strip().lower() for term in (expected.get("must_include_terms") or []) if str(term).strip()]
    if not terms:
        return True, "未限定片段必含词。"
    matches = (document.get("matches") or []) if document else []
    searchable_text = "\n".join(
        [
            str(document.get("doc_name") or "") if document else "",
            str(document.get("doc_description") or "") if document else "",
            "\n".join(str(match.get("snippet") or "") for match in matches),
        ]
    ).lower()
    missing_terms = [term for term in terms if term not in searchable_text]
    if not missing_terms:
        return True, "预期必含词均出现在返回文献或片段中。"
    return False, f"返回文献缺少必含词：{', '.join(missing_terms)}。"


def _manual_research_case_result(workspace, case, per_doc_limit=8, doc_limit=20):
    started_at = time.perf_counter()
    expected = case.get("expected") or {}
    expected_available, expected_item = _manual_expected_document_available(workspace, expected)
    if not expected_available:
        return {
            **case,
            "status": "skipped",
            "status_label": "跳过",
            "skipped_reason": "预期文献不在当前文献库或索引不可用。",
            "checks": {},
            "result_summary": {},
            "latency_ms": round((time.perf_counter() - started_at) * 1000, 2),
        }

    result = _research_search(
        workspace,
        case["query"],
        mode="all",
        per_doc_limit=per_doc_limit,
        doc_limit=max(doc_limit, int(case.get("top_k") or 0), int(expected.get("max_rank") or 0)),
    )
    documents = result.get("documents") or []
    expected_document = next((doc for doc in documents if _manual_document_matches_rule(doc, expected)), None)
    expected_rank = int(expected_document.get("rank") or 0) if expected_document else None
    max_rank = int(expected.get("max_rank") or 3)
    top_k = int(case.get("top_k") or max_rank)
    forbidden_hits = [
        doc
        for doc in documents[:top_k]
        for rule in (case.get("forbidden") or [])
        if _manual_document_matches_rule(doc, rule)
    ]

    recall_passed = bool(expected_document)
    ranking_passed = bool(expected_document and expected_rank <= max_rank)
    source_passed, source_detail = _manual_required_sources_passed(expected_document, expected)
    terms_passed, terms_detail = _manual_required_terms_passed(expected_document, expected)
    false_positive_passed = not forbidden_hits
    checks = {
        "recall": _manual_research_check(
            "召回",
            recall_passed,
            f"预期文献已返回，排名第 {expected_rank}。" if recall_passed else "预期文献未出现在 Research 返回结果中。",
        ),
        "ranking": _manual_research_check(
            "排序",
            ranking_passed,
            f"预期文献排名第 {expected_rank}，要求进入前 {max_rank}。" if expected_document else f"预期文献未返回，无法满足前 {max_rank} 排名要求。",
        ),
        "source": _manual_research_check("命中来源", bool(expected_document and source_passed), source_detail),
        "terms": _manual_research_check("片段必含词", bool(expected_document and terms_passed), terms_detail),
        "false_positive": _manual_research_check(
            "误命中",
            false_positive_passed,
            "未发现禁入文献。" if false_positive_passed else "禁入文献进入了返回结果：" + "、".join(doc.get("doc_name") or doc.get("doc_id") or "-" for doc in forbidden_hits),
        ),
    }
    passed = all(check.get("passed") for check in checks.values())
    latency_ms = round((time.perf_counter() - started_at) * 1000, 2)
    return {
        **case,
        "status": "passed" if passed else "failed",
        "status_label": "通过" if passed else "失败",
        "expected_available_doc_id": expected_item.get("doc_id") if expected_item else "",
        "checks": checks,
        "latency_ms": latency_ms,
        "result_summary": {
            "returned_documents": len(documents),
            "total_matches": int(result.get("total_matches") or 0),
            "expected_rank": expected_rank,
            "expected_doc_id": expected_document.get("doc_id") if expected_document else "",
            "expected_doc_name": expected_document.get("doc_name") if expected_document else "",
            "latency_ms": latency_ms,
            "top_documents": [
                {
                    "rank": doc.get("rank"),
                    "doc_id": doc.get("doc_id"),
                    "doc_name": doc.get("doc_name"),
                    "ranking_tier": doc.get("ranking_tier"),
                    "ranking_explanation": doc.get("ranking_explanation"),
                }
                for doc in documents[:top_k]
            ],
        },
    }


def _metric_rate(passed, total):
    return round(int(passed or 0) * 100 / int(total or 0), 2) if int(total or 0) else 0


def _pass_rate_metric(passed, total):
    return {"passed": int(passed or 0), "total": int(total or 0), "rate": _metric_rate(passed, total)}


def _latency_metric(items):
    values = [float(item.get("latency_ms") or 0) for item in items or [] if item.get("latency_ms") is not None]
    if not values:
        return {"average_ms": 0, "max_ms": 0, "min_ms": 0, "samples": 0}
    return {
        "average_ms": round(sum(values) / len(values), 2),
        "max_ms": round(max(values), 2),
        "min_ms": round(min(values), 2),
        "samples": len(values),
    }


def _manual_research_metric(cases, check_key):
    applicable_cases = [case for case in cases if case.get("status") != "skipped"]
    total = len(applicable_cases)
    passed = sum(1 for case in applicable_cases if (case.get("checks") or {}).get(check_key, {}).get("passed"))
    return _pass_rate_metric(passed, total)


def _build_manual_research_evaluation_report(workspace, cases=None, per_doc_limit=8, doc_limit=20):
    manual_cases = _load_manual_research_cases(cases)
    evaluated_cases = [
        _manual_research_case_result(workspace, case, per_doc_limit=per_doc_limit, doc_limit=doc_limit)
        for case in manual_cases
    ]
    applicable_cases = [case for case in evaluated_cases if case.get("status") != "skipped"]
    passed_cases = sum(1 for case in applicable_cases if case.get("status") == "passed")
    failed_cases = sum(1 for case in applicable_cases if case.get("status") == "failed")
    skipped_cases = len(evaluated_cases) - len(applicable_cases)
    if not evaluated_cases:
        status = "empty"
        status_label = "暂无人工用例"
    elif not applicable_cases:
        status = "skipped"
        status_label = "用例均跳过"
    elif failed_cases:
        status = "failed"
        status_label = "人工评测未通过"
    else:
        status = "passed"
        status_label = "人工评测通过"
    summary = {
        "status": status,
        "status_label": status_label,
        "case_count": len(evaluated_cases),
        "applicable_cases": len(applicable_cases),
        "skipped_cases": skipped_cases,
        "passed_cases": passed_cases,
        "failed_cases": failed_cases,
        "accuracy": _pass_rate_metric(passed_cases, len(applicable_cases)),
        "recall": _manual_research_metric(evaluated_cases, "recall"),
        "ranking": _manual_research_metric(evaluated_cases, "ranking"),
        "source": _manual_research_metric(evaluated_cases, "source"),
        "terms": _manual_research_metric(evaluated_cases, "terms"),
        "false_positive": _manual_research_metric(evaluated_cases, "false_positive"),
        "latency_ms": _latency_metric(applicable_cases or evaluated_cases),
    }
    return {
        "title": "人工标注 Research 评测",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "status": status,
        "status_label": status_label,
        "case_count": summary["case_count"],
        "applicable_cases": summary["applicable_cases"],
        "skipped_cases": skipped_cases,
        "passed_cases": passed_cases,
        "failed_cases": failed_cases,
        "summary": summary,
        "sample_policy": {
            "strategy": "人工标注问题：每条用例写明查询、期望文献、排名要求、命中来源要求和禁入文献。",
            "checks": "检查召回率、预期文献排名、命中来源、片段必含词和误命中。",
            "limits": "用例只对当前文献库中存在且索引可用的期望文献生效；缺失文献会标记为跳过。",
        },
        "cases": evaluated_cases,
    }


def _acceptance_case_failure_reason(case):
    failed_checks = [
        f"{check.get('label') or scope}：{check.get('detail') or '未通过'}"
        for scope, check in (case.get("checks") or {}).items()
        if not check.get("passed")
    ]
    return "；".join(failed_checks) if failed_checks else "全部检查通过"


def _acceptance_baseline_summary(baseline):
    baseline = baseline or {}
    return {
        "exists": bool(baseline.get("exists")),
        "baseline_id": baseline.get("baseline_id") or "",
        "created_at": baseline.get("created_at") or "",
        "sample_size": int(baseline.get("sample_size") or 0),
        "case_count": int(baseline.get("case_count") or len(baseline.get("cases") or [])),
        "candidate_case_count": int(baseline.get("candidate_case_count") or 0),
    }


def _ocr_gap_metric(coverage_summary):
    coverage_summary = coverage_summary or {}
    ocr_documents = int(coverage_summary.get("ocr_documents") or 0)
    pending = int(coverage_summary.get("ocr_review_pending_documents") or 0)
    reindex_required = int(coverage_summary.get("ocr_reindex_required_documents") or 0)
    reviewed = int(coverage_summary.get("ocr_reviewed_documents") or 0)
    gap_documents = int(coverage_summary.get("ocr_gap_documents") or pending + reindex_required)
    return {
        "ocr_documents": ocr_documents,
        "reviewed_documents": reviewed,
        "pending_documents": pending,
        "reindex_required_documents": reindex_required,
        "gap_documents": gap_documents,
        "gap_rate": _metric_rate(gap_documents, ocr_documents),
    }


def _build_acceptance_report(workspace, sample_size, baseline=None):
    if baseline and baseline.get("exists"):
        baseline_cases = baseline.get("cases") or []
        evaluation = _build_evaluation_report_from_cases(
            workspace,
            baseline_cases,
            len(baseline_cases),
            int(baseline.get("candidate_case_count") or len(baseline_cases)),
        )
        sample_policy = dict(baseline.get("sample_policy") or {})
    else:
        evaluation = _build_evaluation_report(workspace, sample_size)
        sample_policy = {
            "strategy": "确定性固定样本：按当前文献库索引内容轮询抽取，每条样本绑定文献、页码/行号和关键词。",
            "checks": "每条样本依次验证单文献精确检索、全库检索、结果内范围复检是否能找回预期位置。",
            "limits": "该验收验证已索引文本内召回；原 PDF 文本层缺失、OCR 误识别或空白页仍需结合索引覆盖报告复核。",
        }
    coverage = _build_index_coverage_report(workspace)
    coverage_summary = coverage.get("summary") or {}
    manual_research_evaluation = _build_manual_research_evaluation_report(workspace)
    trace = {
        "acceptance_id": f"acceptance-{uuid.uuid4().hex[:12]}",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    cases = []
    for case in evaluation.get("cases") or []:
        passed = case.get("status") == "passed"
        cases.append(
            {
                **case,
                "acceptance_result": "通过" if passed else "失败",
                "failure_reason": _acceptance_case_failure_reason(case),
            }
        )

    failed_cases = int(evaluation.get("failed_cases") or 0)
    case_count = int(evaluation.get("case_count") or 0)
    coverage_complete = bool(coverage_summary.get("coverage_complete"))
    if not case_count:
        status = "empty"
        status_label = "暂无样本"
        acceptance_statement = "固定样本验收未运行：当前没有可从已索引文本中抽取的样本。"
    elif failed_cases:
        status = "failed"
        status_label = "验收未通过"
        acceptance_statement = f"固定样本验收未通过：{failed_cases}/{case_count} 条样本未能被检索链路找回，请先查看失败原因。"
    elif not coverage_complete:
        status = "warning"
        status_label = "样本通过但有覆盖风险"
        acceptance_statement = "固定样本全部通过，但索引覆盖仍存在风险；请结合索引覆盖清单处理空白页、缺失索引或 OCR 抽样问题。"
    else:
        status = "passed"
        status_label = "验收通过"
        acceptance_statement = "固定样本全部通过，当前已索引文本的单文献、全库和结果内复检链路均可找回预期位置。"

    fixed_metrics = evaluation.get("metrics") or {}
    manual_summary = manual_research_evaluation.get("summary") or {}
    ocr_gap = _ocr_gap_metric(coverage_summary)
    metrics = {
        "fixed_sample": fixed_metrics,
        "manual_research": manual_summary,
        "ocr_gap": ocr_gap,
        "latency_ms": {
            "fixed_sample": fixed_metrics.get("latency_ms") or {},
            "manual_research": manual_summary.get("latency_ms") or {},
        },
    }
    summary = {
        "status": status,
        "status_label": status_label,
        "case_count": case_count,
        "candidate_case_count": int(evaluation.get("candidate_case_count") or 0),
        "passed_cases": int(evaluation.get("passed_cases") or 0),
        "failed_cases": failed_cases,
        "pass_rate": float(evaluation.get("pass_rate") or 0),
        "fixed_sample_accuracy_rate": (fixed_metrics.get("accuracy") or {}).get("rate", float(evaluation.get("pass_rate") or 0)),
        "manual_research_accuracy_rate": (manual_summary.get("accuracy") or {}).get("rate", 0),
        "ocr_gap_rate": ocr_gap.get("gap_rate", 0),
        "coverage_complete": coverage_complete,
        "coverage_warning_documents": int(coverage_summary.get("warning_documents") or 0),
        "available_documents": int(coverage_summary.get("available_documents") or 0),
        "total_documents": int(coverage_summary.get("total_documents") or 0),
        "searchable_pages": int(coverage_summary.get("searchable_pages") or 0),
        "total_pages": int(coverage_summary.get("total_pages") or 0),
        "metrics": metrics,
    }
    return {
        **trace,
        "title": "固定样本可信度验收",
        "status": status,
        "status_label": status_label,
        "sample_size": int(evaluation.get("sample_size") or sample_size),
        "candidate_case_count": summary["candidate_case_count"],
        "case_count": case_count,
        "passed_cases": summary["passed_cases"],
        "failed_cases": failed_cases,
        "pass_rate": summary["pass_rate"],
        "scope_summary": evaluation.get("scope_summary") or {},
        "metrics": metrics,
        "coverage_summary": coverage_summary,
        "summary": summary,
        "sample_policy": sample_policy,
        "baseline": _acceptance_baseline_summary(baseline),
        "manual_research_evaluation": manual_research_evaluation,
        "acceptance_statement": acceptance_statement,
        "cases": cases,
        "notes": [
            "验收通过不代表原始 PDF 没有抽取缺口；它证明当前已索引文本中的固定样本可以被真实检索链路找回。",
            "如存在索引覆盖风险，请先处理空白页、缺失索引或 OCR 抽样，再重新运行验收。",
        ],
    }


def _answer_citation_from_match(document, match, citation_index):
    framework = [str(item) for item in (match.get("framework") or []) if str(item).strip()]
    return {
        "citation_id": f"E{citation_index}",
        "doc_id": document.get("doc_id") or "",
        "doc_name": document.get("doc_name") or document.get("doc_id") or "",
        "type": document.get("type") or "",
        "source": match.get("source") or "",
        "location": match.get("location"),
        "line": match.get("line"),
        "location_label": match.get("location_label") or "-",
        "title": match.get("title") or "",
        "framework": framework,
        "framework_path": " / ".join(framework),
        "snippet": _compact_text(match.get("snippet") or ""),
        "relevance_score": int(match.get("relevance_score") or match.get("score") or 0),
        "relevance_level": match.get("relevance_level") or "",
        "relevance_explanation": match.get("relevance_explanation") or "",
    }


def _evidence_answer_citations(documents, citation_limit=6):
    citations = []
    for document in documents or []:
        for match in document.get("matches") or []:
            if match.get("source") not in {"page", "structure"}:
                continue
            citations.append(_answer_citation_from_match(document, match, len(citations) + 1))
            if len(citations) >= citation_limit:
                return citations
    return citations


def _format_evidence_answer(citations):
    if not citations:
        return "未找到可支持结论的证据。当前回答层不会基于文献信息线索或模型猜测生成结论，请扩大检索范围、换用关键词，或先补充/修复索引。"
    lines = ["基于当前已索引证据，可支持以下回答："]
    for citation in citations[:4]:
        location = citation.get("location_label") or "-"
        framework = citation.get("framework_path")
        path_text = f"，路径：{framework}" if framework else ""
        snippet = citation.get("snippet") or ""
        lines.append(
            f"- {snippet}（证据 {citation['citation_id']}：{citation.get('doc_name')}，{location}{path_text}）"
        )
    lines.append("以上回答只来自列出的证据片段；未列出证据的内容不作为结论。")
    return "\n".join(lines)


def _build_evidence_answer(workspace, query, mode="all", doc_id=None, per_doc_limit=6, doc_limit=8, citation_limit=6):
    search_result = _research_search(
        workspace,
        query=query,
        mode=mode,
        doc_id=doc_id,
        per_doc_limit=per_doc_limit,
        doc_limit=doc_limit,
    )
    documents = search_result["documents"]
    evidence = _build_evidence(
        search_type="answer",
        mode=mode,
        candidate_documents=search_result["candidate_documents"],
        searched_documents=search_result["searched_documents"],
        skipped_documents=search_result["skipped_documents"],
        searched_pages=search_result["searched_pages"],
        searched_lines=search_result["searched_lines"],
        ocr_documents=search_result["ocr_documents"],
        documents=documents,
        total_matches=search_result["total_matches"],
        strategy=search_result["search_strategy"],
        query=query,
        audit_documents=search_result["audit_documents"],
    )
    citations = _evidence_answer_citations(documents, citation_limit=citation_limit)
    answer_trace = _new_search_trace("answer")
    status = "answered" if citations else "insufficient_evidence"
    answer = _format_evidence_answer(citations)
    return {
        **answer_trace,
        "answer_id": answer_trace["search_id"],
        "research_search_id": evidence["search_id"],
        "query": query,
        "mode": mode,
        "answer_status": status,
        "answer": answer,
        "citations": citations,
        "citation_count": len(citations),
        "documents": documents,
        "evidence": evidence,
        "search_assurance": _build_search_assurance(evidence),
        "policy": {
            "grounding": "回答只允许使用 citations 中列出的原文或结构摘要证据。",
            "insufficient_evidence": "没有原文或结构摘要证据时返回未找到可支持结论的证据。",
            "verification": "每条证据包含文献名、页码或行号、PageIndex 路径和片段。",
        },
    }


def create_app(workspace=None, upload_dir=None, start_worker=True):
    workspace = Path(workspace or DEFAULT_WORKSPACE)
    upload_dir = Path(upload_dir or DEFAULT_UPLOAD_DIR)
    workspace.mkdir(parents=True, exist_ok=True)
    upload_dir.mkdir(parents=True, exist_ok=True)
    _sync_controlled_file_storage(workspace)
    _safe_sync_index_states(workspace)
    _safe_sync_metadata_db(workspace)
    jobs = _load_jobs(workspace)
    jobs_lock = threading.Lock()
    job_queue = queue.Queue()

    app = Flask(__name__)
    api_token = os.getenv("PAGEINDEX_API_TOKEN", "").strip()
    login_enabled = _truthy_env("PAGEINDEX_LOGIN_ENABLED")
    configured_origins = {
        origin.strip().rstrip("/")
        for origin in os.getenv("PAGEINDEX_ALLOWED_ORIGINS", "http://127.0.0.1:3200,http://localhost:3200").split(",")
        if origin.strip()
    }

    def snapshot_job(job):
        return dict(job)

    def persist_jobs():
        _save_jobs(workspace, jobs)

    def add_job(job):
        job.setdefault("attempt", 0)
        job.setdefault("retry_count", 0)
        job.setdefault("max_attempts", DEFAULT_MAX_JOB_ATTEMPTS if job.get("file_path") else 1)
        with jobs_lock:
            jobs[job["job_id"]] = job
            persist_jobs()

    def restore_persisted_jobs():
        restored_job_ids = []
        now = time.time()
        with jobs_lock:
            for job in jobs.values():
                if job.get("status") not in {"queued", "indexing"}:
                    continue
                file_path = job.get("file_path")
                job["restart_count"] = int(job.get("restart_count") or 0) + 1
                if start_worker and file_path and Path(file_path).exists():
                    job["status"] = "queued"
                    job["stage"] = "queued"
                    job["message"] = "服务重启后已恢复等待索引"
                    job["updated_at"] = now
                    job["resumed_at"] = now
                    restored_job_ids.append(job["job_id"])
                else:
                    job["status"] = "failed"
                    job["stage"] = "failed"
                    job["message"] = "服务重启，任务已中断，请重新上传或重新索引"
                    job["last_error"] = job["message"]
                    job["updated_at"] = now
                    job["completed_at"] = now
            if restored_job_ids or any(job.get("message") == "服务重启，任务已中断，请重新上传或重新索引" for job in jobs.values()):
                persist_jobs()
        return restored_job_ids

    def active_reindex_job_for_document(source_doc_id):
        with jobs_lock:
            active_jobs = [
                job for job in jobs.values()
                if job.get("force_reindex")
                and str(job.get("source_doc_id")) == str(source_doc_id)
                and job.get("status") not in {"completed", "failed"}
            ]
            if not active_jobs:
                return None
            active_jobs.sort(key=lambda item: item.get("created_at", 0))
            return snapshot_job(active_jobs[0])

    def require_document_access(doc_id):
        if _document_access_allowed(workspace, doc_id):
            return None
        return _json_error("无权访问该项目文献", 403)

    def update_job(job_id, **updates):
        with jobs_lock:
            if job_id not in jobs:
                return
            jobs[job_id].update(updates)
            jobs[job_id]["updated_at"] = time.time()
            persist_jobs()

    def index_file_for_job(job_id, file_path):
        with jobs_lock:
            job_options = dict(jobs.get(job_id) or {})
        attempt = int(job_options.get("attempt") or 0) + 1
        max_attempts = max(int(job_options.get("max_attempts") or DEFAULT_MAX_JOB_ATTEMPTS), attempt)
        update_job(
            job_id,
            status="indexing",
            stage="extracting",
            message=f"正在提取文本并生成 PageIndex（第 {attempt}/{max_attempts} 次尝试）",
            attempt=attempt,
            max_attempts=max_attempts,
            last_started_at=time.time(),
        )
        try:
            with jobs_lock:
                job_options = dict(jobs.get(job_id) or {})
            force_reindex = bool(job_options.get("force_reindex"))
            source_doc_id = job_options.get("source_doc_id")
            job_project_id = job_options.get("project_id") or _default_project_id()
            job_owner_user_id = job_options.get("owner_user_id") or "system"
            if force_reindex:
                duplicate_id, duplicate_entry = None, None
                file_hash = _file_hash(file_path)
                file_size = _file_size(file_path)
            else:
                duplicate_id, duplicate_entry, file_hash, file_size = _find_duplicate_document(workspace, file_path, project_id=job_project_id)
            if duplicate_id:
                update_job(
                    job_id,
                    status="completed",
                    stage="duplicate",
                    message="检测到重复文献，已复用已有索引",
                    doc_id=duplicate_id,
                    doc_name=duplicate_entry.get("doc_name", ""),
                    completed_at=time.time(),
                )
                return
            client = PageIndexClient(workspace=str(workspace))
            update_job(job_id, stage="indexing", message="正在调用模型生成树结构和摘要")
            doc_id = client.index(str(file_path))
            _annotate_indexed_document(workspace, doc_id, file_hash, file_size, project_id=job_project_id, owner_user_id=job_owner_user_id)
            if force_reindex and source_doc_id and source_doc_id != doc_id:
                version_info = _annotate_reindex_version(workspace, doc_id, str(source_doc_id), job_id)
                hidden = _load_hidden(workspace)
                hidden.add(str(source_doc_id))
                _save_hidden(workspace, hidden)
            else:
                version_info = _ensure_initial_index_version(workspace, doc_id)
            _safe_sync_metadata_db(workspace)
            meta = json.loads(client.get_document(doc_id))
            update_job(
                job_id,
                status="completed",
                stage="completed",
                message=(f"重新索引完成，生成 v{version_info.get('index_version')}" if force_reindex else "索引完成"),
                doc_id=doc_id,
                doc_name=meta.get("doc_name", ""),
                completed_at=time.time(),
                **version_info,
            )
        except Exception as exc:
            error_message = str(exc)
            with jobs_lock:
                failed_job = dict(jobs.get(job_id) or {})
            attempt = int(failed_job.get("attempt") or attempt)
            max_attempts = int(failed_job.get("max_attempts") or max_attempts)
            if attempt < max_attempts:
                update_job(
                    job_id,
                    status="queued",
                    stage="retry_waiting",
                    message=f"索引失败，准备第 {attempt + 1}/{max_attempts} 次重试：{error_message}",
                    last_error=error_message,
                    retry_count=int(failed_job.get("retry_count") or 0) + 1,
                )
                job_queue.put(job_id)
            else:
                update_job(
                    job_id,
                    status="failed",
                    stage="failed",
                    message=f"索引失败：{error_message}",
                    last_error=error_message,
                    completed_at=time.time(),
                )

    def worker():
        while True:
            job_id = job_queue.get()
            try:
                with jobs_lock:
                    job = jobs.get(job_id)
                if job and job.get("status") in ACTIVE_JOB_STATUSES:
                    index_file_for_job(job_id, Path(job["file_path"]))
            finally:
                job_queue.task_done()

    restored_job_ids = restore_persisted_jobs()
    for restored_job_id in restored_job_ids:
        job_queue.put(restored_job_id)

    if start_worker:
        threading.Thread(target=worker, daemon=True).start()

    def allowed_cors_origin():
        origin = (request.headers.get("Origin") or "").rstrip("/")
        if not origin:
            return ""
        if origin in configured_origins:
            return origin
        parsed_origin = urlparse(origin)
        request_host = (request.host or "").split(":", 1)[0]
        if parsed_origin.scheme in {"http", "https"} and parsed_origin.port in {3200, 3202} and parsed_origin.hostname == request_host:
            return origin
        return ""

    def resolve_request_project(identity):
        requested_project_id = _requested_project_id()
        if identity.get("project_scope_enforced"):
            project_ids = _normalize_project_ids(identity.get("project_ids"))
            project_id = requested_project_id or identity.get("default_project_id") or project_ids[0]
            if project_id not in project_ids:
                return None
            return project_id
        return requested_project_id or identity.get("default_project_id") or _default_project_id()

    def identity_response(identity=None, token=None):
        identity = identity or _request_identity()
        public_identity = {
            "user_id": identity.get("user_id") or "anonymous",
            "username": identity.get("username") or identity.get("user_id") or "anonymous",
            "role": identity.get("role") or "member",
            "auth_type": identity.get("auth_type") or "none",
            "project_scope_enforced": bool(identity.get("project_scope_enforced")),
            "project_ids": identity.get("project_ids"),
            "default_project_id": identity.get("default_project_id") or _default_project_id(),
        }
        if login_enabled:
            store = _load_identity_store(workspace)
            allowed_projects = public_identity["project_ids"] if public_identity["project_scope_enforced"] else None
            projects = _project_summary(store, allowed_projects)
        else:
            projects = [{"project_id": _default_project_id(), "name": "默认项目"}]
        active_project_id = _request_project_id()
        payload = {
            "login_enabled": login_enabled,
            "identity": public_identity,
            "user": public_identity,
            "projects": projects,
            "active_project_id": active_project_id,
            "default_project_id": public_identity["default_project_id"],
        }
        if token:
            payload["token"] = token
        return payload

    def job_access_allowed(job):
        allowed_projects = _request_allowed_project_ids()
        if allowed_projects is None:
            return True
        project_id = str((job or {}).get("project_id") or _default_project_id())
        selected_project_id = _request_project_id()
        return project_id in allowed_projects and (not selected_project_id or project_id == selected_project_id)

    @app.before_request
    def establish_request_identity():
        if request.method == "OPTIONS":
            return "", 204

        g.identity = _public_identity()
        g.project_id = _default_project_id()
        bearer_token = _extract_bearer_token()
        has_api_token = bool(api_token)
        api_token_valid = has_api_token and (
            bearer_token == api_token or request.headers.get("X-API-Token") == api_token
        )

        if api_token_valid:
            g.identity = _api_token_identity()
        elif has_api_token and not login_enabled and request.path != "/api/health":
            _append_audit_log(workspace, "auth_rejected", status="failed", detail={"path": request.path})
            return _json_error("未授权：请提供有效 API Token", 401)
        elif login_enabled and request.path not in {"/api/health", "/api/login"}:
            identity = _session_identity(workspace, _extract_session_token())
            if not identity:
                _append_audit_log(workspace, "session_rejected", status="failed", detail={"path": request.path})
                return _json_error("未登录或会话已过期，请重新登录", 401)
            g.identity = identity

        project_id = resolve_request_project(g.identity)
        if project_id is None:
            _append_audit_log(workspace, "project_rejected", status="failed", detail={"path": request.path, "project_id": _requested_project_id()})
            return _json_error("无权访问该项目空间", 403)
        g.project_id = project_id

    @app.after_request
    def add_cors_headers(response):
        origin = allowed_cors_origin()
        if origin:
            response.headers["Access-Control-Allow-Origin"] = origin
            response.headers["Vary"] = "Origin"
        response.headers["Access-Control-Allow-Headers"] = "Content-Type,Authorization,X-API-Token,X-Session-Token,X-Project-ID,X-User,X-Actor"
        response.headers["Access-Control-Allow-Methods"] = "GET,POST,PATCH,OPTIONS"
        return response

    @app.route("/api/health")
    def health():
        return jsonify({"ok": True, "service": "PageIndex Backend"})

    @app.route("/api/login", methods=["POST", "OPTIONS"])
    def login():
        if request.method == "OPTIONS":
            return "", 204
        if not login_enabled:
            return _json_error("当前未启用登录模式", 400)
        data = request.get_json(silent=True) or {}
        username = str(data.get("username") or "").strip()
        password = data.get("password") or ""
        if not username or not password:
            return _json_error("请输入用户名和密码", 400)

        store = _load_identity_store(workspace)
        user = _find_user(store, username)
        if not user or not _verify_password(password, user.get("password_hash")):
            _append_audit_log(workspace, "login_failed", status="failed", detail={"username": username})
            return _json_error("用户名或密码错误", 401)

        requested_project_id = data.get("project_id")
        project_id = _normalize_project_ids(requested_project_id)[0] if requested_project_id else None
        if project_id and project_id not in _normalize_project_ids(user.get("project_ids")):
            _append_audit_log(workspace, "login_project_rejected", status="failed", detail={"username": username, "project_id": project_id})
            return _json_error("无权访问该项目空间", 403)
        session = _create_session(workspace, user, project_id=project_id)
        identity = _session_identity(workspace, session["token"])
        g.identity = identity
        g.project_id = session.get("active_project_id") or identity.get("default_project_id") or _default_project_id()
        _append_audit_log(workspace, "login_success", status="success", detail={"username": username})
        return jsonify(identity_response(identity, token=session["token"]))

    @app.route("/api/logout", methods=["POST", "OPTIONS"])
    def logout():
        if request.method == "OPTIONS":
            return "", 204
        token = _extract_session_token()
        if token:
            sessions = _load_sessions(workspace)
            if token in sessions:
                sessions.pop(token, None)
                _save_sessions(workspace, sessions)
        _append_audit_log(workspace, "logout", status="success")
        return jsonify({"ok": True})

    @app.route("/api/me")
    def me():
        return jsonify(identity_response())

    @app.route("/api/projects")
    def projects():
        return jsonify(identity_response())

    @app.route("/api/documents")
    def documents():
        return jsonify({"documents": _document_list(workspace)})

    @app.route("/api/jobs")
    def list_jobs():
        with jobs_lock:
            visible_jobs = [snapshot_job(job) for job in jobs.values() if job_access_allowed(job)]
            ordered = sorted(visible_jobs, key=lambda item: item["created_at"], reverse=True)
        return jsonify({"jobs": ordered})

    @app.route("/api/metadata/status")
    def metadata_status():
        storage_status = _sync_controlled_file_storage(workspace)
        index_status = _safe_sync_index_states(workspace)
        metadata_status = _safe_sync_metadata_db(workspace)
        return jsonify({**metadata_status, "storage": storage_status, "index": index_status})

    @app.route("/api/audit-log")
    def audit_log():
        path = _audit_log_path(workspace)
        limit = max(1, min(_int_value(request.args.get("limit"), 50), 200))
        events = []
        allowed_projects = _request_allowed_project_ids()
        selected_project_id = _request_project_id() if allowed_projects is not None else None
        if path.exists():
            with open(path, "r", encoding="utf-8") as f:
                lines = f.readlines()
            for line in reversed(lines):
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                event_project_id = str(event.get("project_id") or _default_project_id())
                if allowed_projects is not None and (event_project_id not in allowed_projects or (selected_project_id and event_project_id != selected_project_id)):
                    continue
                events.append(event)
                if len(events) >= limit:
                    break
        events.reverse()
        return jsonify({"events": events, "count": len(events)})

    @app.route("/api/jobs/<job_id>/retry", methods=["POST", "OPTIONS"])
    def retry_job(job_id):
        if request.method == "OPTIONS":
            return "", 204
        with jobs_lock:
            job = snapshot_job(jobs.get(job_id)) if jobs.get(job_id) else None
        if not job:
            return _json_error("任务不存在", 404)
        if not job_access_allowed(job):
            return _json_error("无权访问该项目任务", 403)
        if job.get("status") != "failed":
            return _json_error("当前任务不是失败状态，不能重试", 400)
        file_path = job.get("file_path")
        if not file_path:
            return _json_error("该失败任务没有可重试的原文件", 400)
        if not Path(file_path).exists():
            return _json_error("原文件不存在，无法重试", 404)

        now = time.time()
        with jobs_lock:
            job = jobs[job_id]
            attempt = int(job.get("attempt") or 0)
            job["status"] = "queued"
            job["stage"] = "queued"
            job["message"] = "手动重试已提交"
            job["manual_retry_count"] = int(job.get("manual_retry_count") or 0) + 1
            job["max_attempts"] = max(int(job.get("max_attempts") or DEFAULT_MAX_JOB_ATTEMPTS), attempt + DEFAULT_MAX_JOB_ATTEMPTS)
            job["updated_at"] = now
            job["retried_at"] = now
            job.pop("completed_at", None)
            persist_jobs()
            queued_job = snapshot_job(job)
        job_queue.put(job_id)
        return jsonify({"job": queued_job, "message": "已提交失败任务重试"})

    @app.route("/api/batch-upload", methods=["POST", "OPTIONS"])
    def batch_upload():
        if request.method == "OPTIONS":
            return "", 204
        files = request.files.getlist("files")
        if not files:
            return _json_error("没有文件")

        created_jobs = []
        for file in files:
            if not file.filename:
                continue
            try:
                upload_info = _validate_upload_file(file)
            except ValueError as exc:
                job = {
                    "job_id": str(uuid.uuid4()),
                    "filename": os.path.basename(file.filename or ""),
                    "status": "failed",
                    "stage": "failed",
                    "message": str(exc),
                    "project_id": _request_project_id(),
                    "owner_user_id": _request_identity().get("user_id"),
                    "created_at": time.time(),
                    "updated_at": time.time(),
                }
                add_job(job)
                _append_audit_log(workspace, "batch_upload_rejected", status="failed", detail={"filename": job["filename"], "reason": str(exc)})
                created_jobs.append(snapshot_job(job))
                continue

            save_path = _unique_upload_path(upload_dir, upload_info["filename"])
            file.save(save_path)
            duplicate_id, duplicate_entry, file_hash, file_size = _find_duplicate_document(workspace, save_path, project_id=_request_project_id())
            job = {
                "job_id": str(uuid.uuid4()),
                "filename": upload_info["filename"],
                "file_path": str(save_path),
                "status": "queued",
                "stage": "queued",
                "message": "等待索引",
                "project_id": _request_project_id(),
                "owner_user_id": _request_identity().get("user_id"),
                "created_at": time.time(),
                "updated_at": time.time(),
            }
            if duplicate_id:
                job.update(
                    {
                        "status": "completed",
                        "stage": "duplicate",
                        "message": "检测到重复文献，已复用已有索引",
                        "doc_id": duplicate_id,
                        "doc_name": duplicate_entry.get("doc_name", ""),
                        "completed_at": time.time(),
                    }
                )
            else:
                job["file_hash"] = file_hash
                job["file_size"] = file_size
            add_job(job)
            if job["status"] == "queued":
                _append_audit_log(workspace, "batch_upload_queued", status="success", detail={"filename": job["filename"], "job_id": job["job_id"], "file_size": job.get("file_size")})
                job_queue.put(job["job_id"])
            else:
                _append_audit_log(workspace, "batch_upload_duplicate", status="success", doc_id=job.get("doc_id"), detail={"filename": job["filename"], "job_id": job["job_id"]})
            created_jobs.append(snapshot_job(job))
        return jsonify({"jobs": created_jobs})

    @app.route("/api/documents/<doc_id>/hide", methods=["POST", "OPTIONS"])
    def hide_document(doc_id):
        if request.method == "OPTIONS":
            return "", 204
        if not _load_document(workspace, doc_id):
            return _json_error("文献不存在或索引文件缺失", 404)
        access_error = require_document_access(doc_id)
        if access_error:
            return access_error
        hidden = _load_hidden(workspace)
        hidden.add(doc_id)
        _save_hidden(workspace, hidden)
        _safe_sync_metadata_db(workspace)
        _append_audit_log(workspace, "document_hidden", status="success", doc_id=doc_id)
        return jsonify({"ok": True, "doc_id": doc_id, "hidden": True})

    @app.route("/api/documents/<doc_id>/ignored-empty-pages", methods=["POST", "OPTIONS"])
    def ignored_empty_pages(doc_id):
        if request.method == "OPTIONS":
            return "", 204
        doc = _load_document(workspace, doc_id)
        if not doc:
            return _json_error("文献不存在或索引文件缺失", 404)
        access_error = require_document_access(doc_id)
        if access_error:
            return access_error
        if doc.get("type") != "pdf":
            return _json_error("仅 PDF 文献支持标记空白页", 400)

        data = request.get_json(silent=True) or {}
        page_count = int(doc.get("page_count") or 0)
        pages = _normalize_page_numbers(data.get("pages") or [], page_count)
        if not pages:
            return _json_error("请选择需要标记的页码")

        existing_pages = _normalize_page_numbers(doc.get("ignored_empty_pages") or [], page_count)
        merged_pages = sorted(set(existing_pages).union(pages))
        doc["ignored_empty_pages"] = merged_pages
        doc["ignored_empty_page_reason"] = str(data.get("reason") or "blank_or_no_search_needed")[:80]
        doc["ignored_empty_pages_updated_at"] = time.time()
        _save_document(workspace, doc_id, doc)

        coverage = _public_index_coverage(doc=doc)
        meta = _load_meta(workspace)
        if doc_id in meta:
            meta[doc_id]["index_coverage"] = coverage
            _save_meta(workspace, meta)
        _ensure_index_state(workspace, doc_id)
        _safe_sync_metadata_db(workspace)

        return jsonify(
            {
                "ok": True,
                "doc_id": doc_id,
                "ignored_empty_pages": merged_pages,
                "index_coverage": coverage,
            }
        )

    @app.route("/api/documents/<doc_id>/ocr-review", methods=["POST", "OPTIONS"])
    def mark_ocr_review(doc_id):
        if request.method == "OPTIONS":
            return "", 204
        doc = _load_document(workspace, doc_id)
        if not doc:
            return _json_error("文献不存在或索引文件缺失", 404)
        access_error = require_document_access(doc_id)
        if access_error:
            return access_error
        if doc.get("text_source") != "ocr":
            return _json_error("仅 OCR 文献支持抽样复核标记", 400)

        data = request.get_json(silent=True) or {}
        status = str(data.get("status") or "accepted").strip()
        if status not in OCR_REVIEW_STATUSES:
            return _json_error("OCR 复核状态无效", 400)
        page_count = int(doc.get("page_count") or 0)
        sample_pages = _normalize_page_numbers(data.get("sample_pages") or data.get("pages") or [], page_count)
        note = str(data.get("note") or "").strip()[:300]

        doc["ocr_review_status"] = status
        doc["ocr_review_sample_pages"] = sample_pages
        doc["ocr_review_note"] = note
        doc["ocr_reviewed_at"] = time.time()
        _save_document(workspace, doc_id, doc)

        coverage = _public_index_coverage(doc=doc)
        meta = _load_meta(workspace)
        if doc_id in meta:
            meta[doc_id]["ocr_review_status"] = status
            meta[doc_id]["ocr_review_sample_pages"] = sample_pages
            meta[doc_id]["ocr_review_note"] = note
            meta[doc_id]["ocr_reviewed_at"] = doc["ocr_reviewed_at"]
            meta[doc_id]["index_coverage"] = coverage
            _save_meta(workspace, meta)

        return jsonify(
            {
                "ok": True,
                "doc_id": doc_id,
                "ocr_review_status": status,
                "ocr_review_status_label": OCR_REVIEW_LABELS[status],
                "ocr_review_sample_pages": sample_pages,
                "index_coverage": coverage,
            }
        )

    @app.route("/api/documents/<doc_id>/ignored-empty-pages/remove", methods=["POST", "OPTIONS"])
    def remove_ignored_empty_pages(doc_id):
        if request.method == "OPTIONS":
            return "", 204
        doc = _load_document(workspace, doc_id)
        if not doc:
            return _json_error("文献不存在或索引文件缺失", 404)
        access_error = require_document_access(doc_id)
        if access_error:
            return access_error
        if doc.get("type") != "pdf":
            return _json_error("仅 PDF 文献支持恢复空白页风险", 400)

        data = request.get_json(silent=True) or {}
        page_count = int(doc.get("page_count") or 0)
        pages = _normalize_page_numbers(data.get("pages") or [], page_count)
        if not pages:
            return _json_error("请选择需要恢复的页码")

        existing_pages = _normalize_page_numbers(doc.get("ignored_empty_pages") or [], page_count)
        remaining_pages = [page for page in existing_pages if page not in set(pages)]
        doc["ignored_empty_pages"] = remaining_pages
        doc["ignored_empty_pages_updated_at"] = time.time()
        _save_document(workspace, doc_id, doc)

        coverage = _public_index_coverage(doc=doc)
        meta = _load_meta(workspace)
        if doc_id in meta:
            meta[doc_id]["index_coverage"] = coverage
            _save_meta(workspace, meta)

        return jsonify(
            {
                "ok": True,
                "doc_id": doc_id,
                "ignored_empty_pages": remaining_pages,
                "index_coverage": coverage,
            }
        )

    @app.route("/api/documents/<doc_id>/reindex", methods=["POST", "OPTIONS"])
    def reindex_document(doc_id):
        if request.method == "OPTIONS":
            return "", 204
        doc = _load_document(workspace, doc_id)
        if not doc:
            return _json_error("文献不存在或索引文件缺失", 404)
        access_error = require_document_access(doc_id)
        if access_error:
            return access_error
        file_path = doc.get("managed_file_path") or doc.get("path")
        if not file_path or not os.path.exists(file_path):
            return _json_error("原文件不存在，无法重新索引", 404)

        active_job = active_reindex_job_for_document(doc_id)
        if active_job:
            return jsonify(
                {
                    "job": active_job,
                    "reused": True,
                    "message": "已有重新索引任务正在执行，已复用该任务。",
                }
            )

        original_filename = doc.get("original_filename") or os.path.basename(doc.get("source_path") or file_path)
        job = {
            "job_id": str(uuid.uuid4()),
            "filename": original_filename,
            "doc_name": doc.get("doc_name") or original_filename,
            "file_path": str(file_path),
            "status": "queued",
            "stage": "queued",
            "message": "等待重新索引",
            "force_reindex": True,
            "source_doc_id": doc_id,
            "project_id": doc.get("project_id") or _request_project_id(),
            "owner_user_id": _request_identity().get("user_id"),
            "created_at": time.time(),
            "updated_at": time.time(),
        }
        add_job(job)
        _append_audit_log(workspace, "reindex_queued", status="success", doc_id=doc_id, detail={"job_id": job["job_id"], "filename": job["filename"]})
        job_queue.put(job["job_id"])
        return jsonify({"job": snapshot_job(job), "reused": False})

    @app.route("/api/documents/<doc_id>/versions")
    def document_versions(doc_id):
        if _load_document(workspace, doc_id) or str(doc_id) in _load_meta(workspace):
            access_error = require_document_access(doc_id)
            if access_error:
                return access_error
        versions = _document_versions(workspace, doc_id)
        if not versions:
            return _json_error("文献不存在或索引文件缺失", 404)
        return jsonify(versions)

    @app.route("/api/documents/<doc_id>/metadata", methods=["POST", "PATCH", "OPTIONS"])
    def update_document_metadata(doc_id):
        if request.method == "OPTIONS":
            return "", 204
        meta = _load_meta(workspace)
        doc = _load_document(workspace, doc_id)
        if doc is None and doc_id not in meta:
            return _json_error("文献不存在或索引文件缺失", 404)
        access_error = require_document_access(doc_id)
        if access_error:
            return access_error
        try:
            updates = _normalize_metadata_update(request.get_json(silent=True) or {})
            record = _update_document_metadata(workspace, doc_id, updates)
        except ValueError as exc:
            return _json_error(str(exc), 400)
        except sqlite3.Error as exc:
            return _json_error(f"元数据数据库更新失败：{exc}", 500)
        _append_audit_log(workspace, "metadata_updated", status="success", doc_id=doc_id, detail={"fields": sorted(updates.keys())})
        return jsonify({"ok": True, "doc_id": doc_id, "meta": record or {"doc_id": doc_id, **updates}})

    @app.route("/api/documents/<doc_id>")
    def document_detail(doc_id):
        doc = _load_document(workspace, doc_id)
        if not doc:
            return _json_error("文献不存在或索引文件缺失", 404)
        access_error = require_document_access(doc_id)
        if access_error:
            return access_error

        client = PageIndexClient(workspace=str(workspace))
        meta = json.loads(client.get_document(doc_id))
        meta = _merge_metadata_record(meta, _metadata_record_for_doc_id(workspace, doc_id))
        meta["doc_id"] = doc_id
        meta["hidden"] = doc_id in _load_hidden(workspace)
        meta["available"] = True
        meta["index_coverage"] = _public_index_coverage(doc=doc, meta=meta)
        structure = json.loads(client.get_document_structure(doc_id))
        return jsonify({"doc_id": doc_id, "meta": meta, "structure": structure})

    @app.route("/api/documents/<doc_id>/pages/<int:page_number>/image")
    def document_page_image(doc_id, page_number):
        doc = _load_document(workspace, doc_id)
        if not doc:
            return _json_error("文献不存在或索引文件缺失", 404)
        access_error = require_document_access(doc_id)
        if access_error:
            return access_error
        try:
            image_bytes = _render_pdf_page_image(doc, page_number)
        except ValueError as exc:
            return _json_error(str(exc), 400)
        except FileNotFoundError as exc:
            return _json_error(str(exc), 404)
        return send_file(
            BytesIO(image_bytes),
            mimetype="image/png",
            download_name=f"{doc_id}-page-{page_number}.png",
        )

    @app.route("/api/documents/<doc_id>/pages/<int:page_number>/highlights")
    def document_page_highlights(doc_id, page_number):
        doc = _load_document(workspace, doc_id)
        if not doc:
            return _json_error("文献不存在或索引文件缺失", 404)
        access_error = require_document_access(doc_id)
        if access_error:
            return access_error
        keyword = request.args.get("keyword", "")
        occurrence = request.args.get("occurrence")
        try:
            highlight_data = _pdf_page_highlights(doc, page_number, keyword, occurrence=occurrence)
        except ValueError as exc:
            return _json_error(str(exc), 400)
        except FileNotFoundError as exc:
            return _json_error(str(exc), 404)
        return jsonify(
            {
                "doc_id": doc_id,
                "page": page_number,
                "keyword": str(keyword or "").strip(),
                **highlight_data,
            }
        )

    @app.route("/api/upload", methods=["POST", "OPTIONS"])
    def upload():
        if request.method == "OPTIONS":
            return "", 204
        if "file" not in request.files:
            return _json_error("没有文件")
        file = request.files["file"]
        try:
            upload_info = _validate_upload_file(file)
        except ValueError as exc:
            _append_audit_log(workspace, "upload_rejected", status="failed", detail={"filename": os.path.basename(file.filename or ""), "reason": str(exc)})
            return _json_error(str(exc))

        save_path = _unique_upload_path(upload_dir, upload_info["filename"])
        file.save(save_path)

        try:
            duplicate_id, duplicate_entry, file_hash, file_size = _find_duplicate_document(workspace, save_path, project_id=_request_project_id())
            if duplicate_id:
                client = PageIndexClient(workspace=str(workspace))
                _append_audit_log(workspace, "upload_duplicate", status="success", doc_id=duplicate_id, detail={"filename": upload_info["filename"]})
                return jsonify(
                    {
                        "doc_id": duplicate_id,
                        "doc_name": duplicate_entry.get("doc_name", ""),
                        "duplicate": True,
                        "meta": _merge_metadata_record(json.loads(client.get_document(duplicate_id)), _metadata_record_for_doc_id(workspace, duplicate_id)),
                        "structure": json.loads(client.get_document_structure(duplicate_id)),
                    }
                )
            client = PageIndexClient(workspace=str(workspace))
            doc_id = client.index(str(save_path))
            _annotate_indexed_document(workspace, doc_id, file_hash, file_size, project_id=_request_project_id(), owner_user_id=_request_identity().get("user_id"))
            _ensure_initial_index_version(workspace, doc_id)
            _safe_sync_metadata_db(workspace)
            meta = json.loads(client.get_document(doc_id))
            meta = _merge_metadata_record(meta, _metadata_record_for_doc_id(workspace, doc_id))
            structure = json.loads(client.get_document_structure(doc_id))
            _append_audit_log(workspace, "upload_indexed", status="success", doc_id=doc_id, detail={"filename": upload_info["filename"], "file_size": file_size})
            return jsonify(
                {
                    "doc_id": doc_id,
                    "doc_name": meta.get("doc_name", ""),
                    "meta": meta,
                    "structure": structure,
                }
            )
        except Exception as exc:
            _append_audit_log(workspace, "upload_failed", status="failed", detail={"filename": upload_info.get("filename") if "upload_info" in locals() else os.path.basename(file.filename or ""), "error": str(exc)})
            return _json_error(str(exc), 500)

    @app.route("/api/retrieve", methods=["POST", "OPTIONS"])
    def retrieve():
        if request.method == "OPTIONS":
            return "", 204
        data = request.get_json(silent=True) or {}
        doc_id = data.get("doc_id")
        pages = str(data.get("pages") or "").strip()

        if not doc_id or not pages:
            return _json_error("缺少文献 ID 或页码/行号范围")
        if not PAGE_RANGE_RE.match(pages):
            return _json_error("请输入页码或行号范围，例如 4-7、3,8,12 或 10")
        if not _load_document(workspace, doc_id):
            return _json_error("文献不存在或索引文件缺失", 400)
        access_error = require_document_access(doc_id)
        if access_error:
            return access_error

        client = PageIndexClient(workspace=str(workspace))
        content = json.loads(client.get_page_content(doc_id, pages))
        if isinstance(content, dict) and content.get("error"):
            return _json_error(content["error"], 400)
        return jsonify({"content": content})

    @app.route("/api/keyword-search", methods=["POST", "OPTIONS"])
    def keyword_search():
        if request.method == "OPTIONS":
            return "", 204
        data = request.get_json(silent=True) or {}
        doc_id = data.get("doc_id")
        keyword = str(data.get("keyword") or "").strip()
        mode = str(data.get("mode") or "single").strip().lower()
        mode_aliases = {
            "all": "all",
            "overall": "all",
            "library": "all",
            "comprehensive": "all",
            "single": "single",
            "document": "single",
            "current": "single",
            "precise": "single",
        }
        mode = mode_aliases.get(mode)
        if not keyword:
            return _json_error("缺少关键词")
        if mode not in {"all", "single"}:
            return _json_error("快速查词模式必须是 single 或 all")

        include_all = bool(data.get("include_all"))
        limit = _safe_int(
            data.get("limit"),
            default=5000 if include_all else 30,
            min_value=1,
            max_value=5000 if include_all else 100,
        )
        if mode == "all":
            doc_limit = _safe_int(data.get("doc_limit"), default=100, min_value=1, max_value=200)
            doc_ids = data.get("doc_ids") if "doc_ids" in data else None
            if doc_ids is not None and not isinstance(doc_ids, list):
                return _json_error("doc_ids 必须是文献 ID 数组")
            scope = "selected_documents" if doc_ids is not None else "library"
            search_result = _keyword_search_documents(
                workspace,
                keyword,
                per_doc_limit=limit,
                doc_limit=doc_limit,
                doc_ids=doc_ids,
            )
            documents = search_result["documents"]
            searched_documents = search_result["searched_documents"]
            total_matches = search_result["total_matches"]
            shown_matches = sum(int(document.get("shown_match_count") or 0) for document in documents)
            if documents:
                source_breakdown = _format_source_breakdown(
                    _merge_source_counts(documents, "source_counts")
                )
                message = f"已在 {searched_documents} 篇文献中快速查词，找到 {len(documents)} 篇文献；{source_breakdown.strip('（）')}。"
            else:
                message = f"已在 {searched_documents} 篇文献中快速查词，没有找到“{keyword}”。"
            evidence = _build_evidence(
                search_type="keyword",
                mode=mode,
                candidate_documents=search_result["candidate_documents"],
                searched_documents=searched_documents,
                skipped_documents=search_result["skipped_documents"],
                searched_pages=search_result["searched_pages"],
                searched_lines=search_result["searched_lines"],
                ocr_documents=search_result["ocr_documents"],
                documents=documents,
                total_matches=total_matches,
                strategy=scope,
                query=keyword,
                audit_documents=search_result["audit_documents"],
            )
            return jsonify(
                {
                    "search_id": evidence["search_id"],
                    "generated_at": evidence["generated_at"],
                    "mode": mode,
                    "scope": scope,
                    "keyword": keyword,
                    "include_all": include_all,
                    "message": message,
                    "searched_documents": searched_documents,
                    "skipped_documents": search_result["skipped_documents"],
                    "total_documents": len(documents),
                    "total_matches": total_matches,
                    "all_matches_returned": shown_matches == total_matches,
                    "evidence": evidence,
                    "search_assurance": _build_search_assurance(evidence),
                    "documents": documents,
                }
            )

        if not doc_id:
            return _json_error("缺少文献 ID 或关键词")
        doc = _load_document(workspace, doc_id)
        if not doc:
            return _json_error("文献不存在或索引文件缺失", 404)
        access_error = require_document_access(doc_id)
        if access_error:
            return access_error
        results, total_count, source_counts = _keyword_search_with_count(doc, keyword, limit)
        coverage = _document_coverage(doc)
        evidence_document = {
            "doc_id": doc_id,
            "shown_match_count": len(results),
            "source_counts": source_counts,
            "shown_source_counts": _source_counts(results),
        }
        evidence_documents = [evidence_document] if total_count else []
        audit_documents = [
            _audit_document_entry(
                doc_id,
                doc=doc,
                searched=True,
                skipped=False,
                match_count=total_count,
                shown_match_count=len(results),
                source_counts=source_counts,
                shown_source_counts=_source_counts(results),
            )
        ]
        evidence = _build_evidence(
            search_type="keyword",
            mode=mode,
            candidate_documents=1,
            searched_documents=1,
            skipped_documents=0,
            searched_pages=coverage["pages"],
            searched_lines=coverage["lines"],
            ocr_documents=coverage["ocr_documents"],
            documents=evidence_documents,
            total_matches=total_count,
            strategy="current_document",
            query=keyword,
            audit_documents=audit_documents,
        )
        return jsonify(
            {
                "search_id": evidence["search_id"],
                "generated_at": evidence["generated_at"],
                "mode": mode,
                "doc_id": doc_id,
                "keyword": keyword,
                "include_all": include_all,
                "match_count": total_count,
                "shown_match_count": len(results),
                "all_matches_returned": len(results) == total_count,
                "evidence": evidence,
                "search_assurance": _build_search_assurance(evidence),
                "results": results,
            }
        )

    @app.route("/api/evidence-answer", methods=["POST", "OPTIONS"])
    def evidence_answer():
        if request.method == "OPTIONS":
            return "", 204
        data = request.get_json(silent=True) or {}
        query = _compact_text(data.get("query") or "")
        mode = str(data.get("mode") or "all").strip().lower()
        doc_id = data.get("doc_id")
        mode_aliases = {
            "all": "all",
            "overall": "all",
            "library": "all",
            "single": "single",
            "document": "single",
            "current": "single",
        }
        mode = mode_aliases.get(mode)
        if not query:
            return _json_error("请输入需要基于证据回答的问题")
        if mode not in {"all", "single"}:
            return _json_error("证据回答模式必须是 single 或 all")
        if mode == "single" and not doc_id:
            return _json_error("请选择一篇文献后再生成证据回答")
        if mode == "single" and not _load_document(workspace, doc_id):
            return _json_error("文献不存在或索引文件缺失", 404)
        if mode == "single":
            access_error = require_document_access(doc_id)
            if access_error:
                return access_error
        per_doc_limit = _safe_int(data.get("per_doc_limit"), default=6, min_value=1, max_value=20)
        doc_limit = _safe_int(data.get("doc_limit"), default=8, min_value=1, max_value=50)
        citation_limit = _safe_int(data.get("citation_limit"), default=6, min_value=1, max_value=20)
        return jsonify(
            _build_evidence_answer(
                workspace,
                query=query,
                mode=mode,
                doc_id=doc_id,
                per_doc_limit=per_doc_limit,
                doc_limit=doc_limit,
                citation_limit=citation_limit,
            )
        )

    @app.route("/api/rag-answer", methods=["POST", "OPTIONS"])
    def rag_answer_route():
        if request.method == "OPTIONS":
            return "", 204
        from pageindex.rag_answer import rag_answer
        data = request.get_json(silent=True) or {}
        doc_id = data.get("doc_id")
        question = _compact_text(data.get("question") or "")
        top_k = _safe_int(data.get("top_k"), default=3, min_value=1, max_value=10)
        if not doc_id:
            return _json_error("请选择一篇文献后再进行 AI 问答")
        if not question:
            return _json_error("请输入需要问答的问题")
        doc = _load_document(workspace, doc_id)
        if not doc:
            return _json_error("文献不存在或索引文件缺失", 404)
        access_error = require_document_access(doc_id)
        if access_error:
            return access_error
        result = rag_answer(
            documents={doc_id: doc},
            doc_id=doc_id,
            question=question,
            top_k=top_k,
        )
        return jsonify(result)

    @app.route("/api/evaluation/run", methods=["POST", "OPTIONS"])
    def run_evaluation():
        if request.method == "OPTIONS":
            return "", 204
        data = request.get_json(silent=True) or {}
        sample_size = _safe_int(data.get("sample_size"), default=20, min_value=1, max_value=50)
        return jsonify(_build_evaluation_report(workspace, sample_size))

    @app.route("/api/manual-research-evaluation/run", methods=["POST", "OPTIONS"])
    def run_manual_research_evaluation():
        if request.method == "OPTIONS":
            return "", 204
        data = request.get_json(silent=True) or {}
        per_doc_limit = _safe_int(data.get("per_doc_limit"), default=8, min_value=1, max_value=50)
        doc_limit = _safe_int(data.get("doc_limit"), default=20, min_value=1, max_value=200)
        return jsonify(
            _build_manual_research_evaluation_report(
                workspace,
                cases=data.get("cases") if isinstance(data.get("cases"), list) else None,
                per_doc_limit=per_doc_limit,
                doc_limit=doc_limit,
            )
        )

    @app.route("/api/acceptance-baseline", methods=["GET", "POST", "OPTIONS"])
    def acceptance_baseline():
        if request.method == "OPTIONS":
            return "", 204
        if request.method == "GET":
            return jsonify(_load_acceptance_baseline(workspace))
        data = request.get_json(silent=True) or {}
        sample_size = _safe_int(data.get("sample_size"), default=20, min_value=1, max_value=50)
        baseline = _build_acceptance_baseline(workspace, sample_size)
        if not baseline.get("case_count"):
            return _json_error("暂无可保存的验收样本，请先上传并完成文献索引", 400)
        return jsonify(baseline)

    @app.route("/api/acceptance-test/run", methods=["POST", "OPTIONS"])
    def run_acceptance_test():
        if request.method == "OPTIONS":
            return "", 204
        data = request.get_json(silent=True) or {}
        sample_size = _safe_int(data.get("sample_size"), default=20, min_value=1, max_value=50)
        if data.get("use_baseline"):
            baseline = _load_acceptance_baseline(workspace)
            if not baseline.get("exists"):
                return _json_error("暂无已保存基准集，请先保存当前样本为基准集", 404)
            return jsonify(_build_acceptance_report(workspace, sample_size, baseline=baseline))
        return jsonify(_build_acceptance_report(workspace, sample_size))

    @app.route("/api/index-coverage")
    def index_coverage():
        return jsonify(_build_index_coverage_report(workspace))

    @app.route("/api/research", methods=["POST", "OPTIONS"])
    def research():
        if request.method == "OPTIONS":
            return "", 204
        data = request.get_json(silent=True) or {}
        query = _compact_text(data.get("query") or "")
        mode = str(data.get("mode") or "all").strip().lower()
        doc_id = data.get("doc_id")

        mode_aliases = {
            "all": "all",
            "overall": "all",
            "library": "all",
            "comprehensive": "all",
            "single": "single",
            "document": "single",
            "current": "single",
            "precise": "single",
        }
        mode = mode_aliases.get(mode)
        if not query:
            return _json_error("请输入 research 内容")
        if mode not in {"all", "single"}:
            return _json_error("research 模式必须是 single 或 all")
        if mode == "single" and not doc_id:
            return _json_error("请选择一篇文献后再使用单文献精确搜索")
        if mode == "single" and not _load_document(workspace, doc_id):
            return _json_error("文献不存在或索引文件缺失", 404)
        if mode == "single":
            access_error = require_document_access(doc_id)
            if access_error:
                return access_error

        per_doc_limit = _safe_int(data.get("per_doc_limit"), default=8, min_value=1, max_value=30)
        doc_limit = _safe_int(data.get("doc_limit"), default=20, min_value=1, max_value=100)
        search_result = _research_search(
            workspace,
            query=query,
            mode=mode,
            doc_id=doc_id,
            per_doc_limit=per_doc_limit,
            doc_limit=doc_limit,
        )
        documents = search_result["documents"]
        total_matches = search_result["total_matches"]
        searched_documents = search_result["searched_documents"]
        skipped_documents = search_result["skipped_documents"]

        if documents:
            source_breakdown = _format_source_breakdown(
                _merge_source_counts(documents, "source_counts")
            )
            message = f"已在 {searched_documents} 篇文献中检索，找到 {len(documents)} 篇相关文献；{source_breakdown.strip('（）')}。"
        else:
            scope = "当前文献" if mode == "single" else "系统文献库"
            message = f"已在 {searched_documents} 篇文献中检索，没有找到与“{query}”相关的内容，请换一个说法，或先上传包含该主题的文献。"
            if mode == "single":
                message = f"{scope}中" + message
        evidence = _build_evidence(
            search_type="research",
            mode=mode,
            candidate_documents=search_result["candidate_documents"],
            searched_documents=searched_documents,
            skipped_documents=skipped_documents,
            searched_pages=search_result["searched_pages"],
            searched_lines=search_result["searched_lines"],
            ocr_documents=search_result["ocr_documents"],
            documents=documents,
            total_matches=total_matches,
            strategy=search_result["search_strategy"],
            query=query,
            audit_documents=search_result["audit_documents"],
        )

        return jsonify(
            {
                "search_id": evidence["search_id"],
                "generated_at": evidence["generated_at"],
                "query": query,
                "mode": mode,
                "message": message,
                "searched_documents": searched_documents,
                "skipped_documents": skipped_documents,
                "search_strategy": search_result["search_strategy"],
                "candidate_documents": search_result["candidate_documents"],
                "total_documents": len(documents),
                "total_matches": total_matches,
                "evidence": evidence,
                "search_assurance": _build_search_assurance(evidence),
                "documents": documents,
            }
        )

    return app


if __name__ == "__main__":
    create_app().run(host="0.0.0.0", port=3203, debug=False)
