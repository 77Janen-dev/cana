"""Local browser UI and auth/setup server for the signed 2G Phone outbox."""
from __future__ import annotations

import base64
import errno
from email.parser import BytesParser
import hashlib
import hmac
import json
import mimetypes
import os
import re
import secrets
import socket
import sys
import threading
import time
from datetime import datetime, timedelta
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import twogphone as g
import twogphone_assets

STATIC_DIR = Path(twogphone_assets.__file__).parent / "static"
MAX_POST_BYTES = 4096
MAX_SETUP_POST_BYTES = 16384
MAX_AVATAR_BYTES = 512 * 1024
MAX_AVATAR_POST_BYTES = 800 * 1024
MAX_SOUND_BYTES = 1024 * 1024
MAX_SOUND_POST_BYTES = 1500 * 1024
MAX_MSG_CHARS = 2000
APP_VERSION = "0.1.0"
SESSION_COOKIE = "2gtalk_sid"
REMEMBER_MAX_AGE = 30 * 24 * 3600
SESSION_TTL_S = 24 * 3600
LOCKOUT_FAILS = 5
LOCKOUT_SECONDS = 300
SCRYPT_N = 131072
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32
SCRYPT_MAXMEM = 256 * 1024 * 1024
VALID_THEMES = ("system", "light", "dark")
VALID_FONT_SIZES = ("small", "medium", "large")
VALID_DEVICES = ("desktop", "tablet", "phone")
VALID_SOUNDS = (
    "tugitok_woman",
    "tugitok_baby",
    "tugitok_man",
    "tugitok_grandpa",
    "tugitok",
    "dingdong",
    "pager",
    "coin",
    "chime",
    "pop",
    "alarm",
    "silent",
)
_AUTH_LOCK = threading.Lock()


def _state_dir(cfg) -> Path:
    p = Path(cfg.get("_state") or g.CONFIG_PATH.parent)
    p.mkdir(parents=True, exist_ok=True)
    return p


def _config_path(cfg) -> Path:
    if cfg.get("_config_path"):
        return Path(cfg["_config_path"])
    return _state_dir(cfg) / "config.json"


def _auth_path(cfg) -> Path:
    return _state_dir(cfg) / "auth.json"


def _prefs_path(cfg) -> Path:
    return _state_dir(cfg) / "chat_prefs.json"


def _avatars_dir(cfg) -> Path:
    d = _state_dir(cfg) / "avatars"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _sounds_dir(cfg) -> Path:
    d = _state_dir(cfg) / "sounds"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _valid_sound_value(cfg, val: str) -> bool:
    if not isinstance(val, str):
        return False
    val = val.strip()
    if val in VALID_SOUNDS:
        return True
    if val.startswith("custom:"):
        fname = val[len("custom:"):]
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,120}", fname) or ".." in fname:
            return False
        return (_sounds_dir(cfg) / fname).is_file()
    return False


def _detect_sound_file(raw: bytes, filename: str) -> tuple[str | None, str | None, str | None]:
    """Validate .wav/.mp3/.ogg up to 1MB via extension + magic bytes. Returns (ext, error, warning)."""
    ext = Path(str(filename or "")).suffix.lower()
    if ext not in (".wav", ".mp3", ".ogg"):
        return None, "WAV, MP3, OGG 파일만 올릴 수 있습니다.", None
    if len(raw) == 0:
        return None, "빈 파일입니다.", None
    if len(raw) > MAX_SOUND_BYTES:
        return None, "알림음 파일 크기는 1MB 이하여야 합니다.", None
    warn = None
    if ext == ".wav":
        if not (len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WAVE"):
            return None, "올바른 WAV 파일이 아닙니다.", None
        try:
            import io, wave
            with wave.open(io.BytesIO(raw), "rb") as wf:
                rate = wf.getframerate() or 1
                dur = wf.getnframes() / rate
                if dur > 5.0:
                    warn = "5초가 넘습니다. 짧은 알림음(5초 이하)을 권장합니다."
        except Exception:
            return None, "WAV 헤더를 읽을 수 없습니다.", None
        return ".wav", None, warn
    if ext == ".ogg":
        if not raw.startswith(b"OggS"):
            return None, "올바른 OGG 파일이 아닙니다.", None
        return ".ogg", None, None
    if ext == ".mp3":
        is_id3 = raw.startswith(b"ID3")
        is_sync = len(raw) >= 2 and raw[0] == 0xFF and (raw[1] & 0xE0) == 0xE0
        if not (is_id3 or is_sync):
            return None, "올바른 MP3 파일이 아닙니다.", None
        return ".mp3", None, None
    return None, "지원하지 않는 오디오 형식입니다.", None


def _icon_catalog() -> dict:
    p = STATIC_DIR / "icons" / "index.json"
    return _read_json_file(p, {"brands": [], "mascots": []})


def _valid_avatar_value(cfg, val: str) -> bool:
    if not isinstance(val, str):
        return False
    val = val.strip()
    if val == "badge":
        return True
    cat = _icon_catalog()
    if val.startswith("brand:"):
        bid = val[len("brand:"):]
        return any(b.get("id") == bid for b in cat.get("brands", []))
    if val.startswith("mascot:"):
        mid = val[len("mascot:"):]
        return any(m.get("id") == mid for group in ("mascots", "symbols") for m in cat.get(group, []))
    if val.startswith("custom:"):
        fname = val[len("custom:"):]
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,120}", fname) or ".." in fname:
            return False
        return (_avatars_dir(cfg) / fname).is_file()
    return False


def _detect_avatar_image(raw: bytes, filename: str) -> tuple[str | None, str | None]:
    """Validate extension + magic bytes (PNG/JPG/WebP only; SVG explicitly rejected)."""
    ext = Path(str(filename or "")).suffix.lower()
    if ext == ".svg" or ext not in (".png", ".jpg", ".jpeg", ".webp"):
        return None, "PNG, JPG, WebP 이미지만 올릴 수 있습니다."
    if len(raw) == 0:
        return None, "빈 파일입니다."
    if len(raw) > MAX_AVATAR_BYTES:
        return None, "이미지 크기는 512KB 이하여야 합니다."
    if raw.startswith(b"\x89PNG\r\n\x1a\n") and ext == ".png":
        return ".png", None
    if raw.startswith(b"\xff\xd8\xff") and ext in (".jpg", ".jpeg"):
        return ".jpg", None
    if len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP" and ext == ".webp":
        return ".webp", None
    return None, "파일 형식(PNG/JPG/WebP)이 올바르지 않습니다."


def _atomic_write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _read_json_file(path: Path, default: dict) -> dict:
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
        return loaded if isinstance(loaded, dict) else dict(default)
    except (OSError, ValueError):
        return dict(default)


def default_prefs() -> dict:
    return {
        "setup_completed": False,
        "wizard_step": 1,
        "user_name": "사용자",
        "theme": "light",
        "font_size": "medium",
        "default_device": "desktop",
        "notifications": {
            "enabled": False,
            "sound": "tugitok",
            "urgent_sound": "alarm",
            "volume": 80,
            "dnd_enabled": False,
            "dnd_start": "23:00",
            "dnd_end": "07:00",
            "dnd_allow_urgent": True,
            "browser_notify": False,
            "overrides": {},
        },
        "attachments": {
            "max_mb": 25,
            "max_files": 5,
        },
        "avatars": {},
    }


def load_prefs(cfg) -> dict:
    base = default_prefs()
    raw = _read_json_file(_prefs_path(cfg), {})
    for key in ("setup_completed", "wizard_step", "user_name", "theme", "font_size", "default_device"):
        if key in raw:
            base[key] = raw[key]
    if isinstance(raw.get("notifications"), dict):
        base["notifications"].update(raw["notifications"])
    if isinstance(raw.get("attachments"), dict):
        base["attachments"].update(raw["attachments"])
    if isinstance(raw.get("avatars"), dict):
        base["avatars"] = {
            str(k): str(v) for k, v in raw["avatars"].items()
            if isinstance(k, str) and isinstance(v, str) and v.strip()
        }
    if base["theme"] not in VALID_THEMES:
        base["theme"] = "system"
    if base["font_size"] not in VALID_FONT_SIZES:
        base["font_size"] = "medium"
    if base["default_device"] not in VALID_DEVICES:
        base["default_device"] = "desktop"
    return base


def save_prefs(cfg, patch: dict) -> dict:
    cur = load_prefs(cfg)
    for key in ("setup_completed", "wizard_step", "user_name", "theme", "font_size", "default_device"):
        if key in patch:
            cur[key] = patch[key]
    if isinstance(patch.get("notifications"), dict):
        cur["notifications"].update(patch["notifications"])
    if isinstance(patch.get("attachments"), dict):
        cur["attachments"].update(patch["attachments"])
    if isinstance(patch.get("avatars"), dict):
        av = dict(cur.get("avatars") or {})
        for k, v in patch["avatars"].items():
            if not isinstance(k, str) or not k.strip():
                continue
            if v is None or v == "":
                av.pop(k, None)
            elif isinstance(v, str):
                av[k] = v.strip()
        cur["avatars"] = av
    if cur["theme"] not in VALID_THEMES:
        cur["theme"] = "system"
    if cur["font_size"] not in VALID_FONT_SIZES:
        cur["font_size"] = "medium"
    if cur["default_device"] not in VALID_DEVICES:
        cur["default_device"] = "desktop"
    _atomic_write_json(_prefs_path(cfg), cur)
    return cur


def _default_auth() -> dict:
    return {
        "version": 1,
        "kdf": "scrypt",
        "n": SCRYPT_N,
        "r": SCRYPT_R,
        "p": SCRYPT_P,
        "salt": "",
        "hash": "",
        "auth_enabled": True,
        "failed_attempts": 0,
        "locked_until": 0.0,
        "sessions": {},
    }


def load_auth(cfg) -> dict:
    base = _default_auth()
    raw = _read_json_file(_auth_path(cfg), {})
    base.update({k: v for k, v in raw.items() if k in base})
    if not isinstance(base.get("sessions"), dict):
        base["sessions"] = {}
    return base


def save_auth(cfg, data: dict) -> None:
    _atomic_write_json(_auth_path(cfg), data)


def _scrypt_hash(password: str, salt_hex: str | None = None,
                 n: int = SCRYPT_N, r: int = SCRYPT_R, p: int = SCRYPT_P) -> tuple[str, str]:
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=n,
        r=r,
        p=p,
        dklen=SCRYPT_DKLEN,
        maxmem=SCRYPT_MAXMEM,
    )
    return salt.hex(), digest.hex()


def has_password(auth: dict) -> bool:
    return bool(auth.get("salt") and auth.get("hash"))


def set_password(cfg, password: str, clear_sessions: bool = True) -> dict:
    if not isinstance(password, str) or not (4 <= len(password) <= 128):
        raise ValueError("비밀번호는 4~128자여야 합니다.")
    with _AUTH_LOCK:
        auth = load_auth(cfg)
        salt_hex, hash_hex = _scrypt_hash(password)
        auth.update({
            "kdf": "scrypt",
            "n": SCRYPT_N,
            "r": SCRYPT_R,
            "p": SCRYPT_P,
            "salt": salt_hex,
            "hash": hash_hex,
            "failed_attempts": 0,
            "locked_until": 0.0,
        })
        if clear_sessions:
            auth["sessions"] = {}
        save_auth(cfg, auth)
        return auth


def _verify_password_digest(auth: dict, password: str) -> bool:
    if not has_password(auth) or not isinstance(password, str):
        return False
    try:
        _, derived_hex = _scrypt_hash(
            password,
            auth["salt"],
            int(auth.get("n", SCRYPT_N)),
            int(auth.get("r", SCRYPT_R)),
            int(auth.get("p", SCRYPT_P)),
        )
        return hmac.compare_digest(derived_hex.encode("ascii"), str(auth["hash"]).encode("ascii"))
    except (ValueError, TypeError):
        return False


def _prune_sessions(auth: dict, now: float | None = None) -> bool:
    cur = time.time() if now is None else now
    sessions = auth.get("sessions", {})
    expired = [k for k, v in sessions.items() if not isinstance(v, dict) or float(v.get("expires_at", 0)) <= cur]
    for k in expired:
        del sessions[k]
    return bool(expired)


def attempt_login(cfg, password: str, remember: bool = False, label: str = "브라우저") -> tuple[bool, int, str, str | None]:
    now = time.time()
    with _AUTH_LOCK:
        auth = load_auth(cfg)
        _prune_sessions(auth, now)
        locked_until = float(auth.get("locked_until", 0.0) or 0.0)
        if locked_until > now:
            wait_s = max(1, int(locked_until - now))
            save_auth(cfg, auth)
            return False, 423, f"로그인 5회 실패로 잠겼습니다. {wait_s}초 뒤에 다시 시도해 주세요.", None

        if not has_password(auth):
            return False, 409, "비밀번호가 아직 설정되지 않았습니다.", None

        if not _verify_password_digest(auth, password):
            fails = int(auth.get("failed_attempts", 0) or 0) + 1
            auth["failed_attempts"] = fails
            if fails >= LOCKOUT_FAILS:
                auth["locked_until"] = now + LOCKOUT_SECONDS
                save_auth(cfg, auth)
                return False, 423, "비밀번호를 5회 연속 틀려 5분간 로그인을 잠급니다.", None
            left = LOCKOUT_FAILS - fails
            save_auth(cfg, auth)
            return False, 401, f"비밀번호가 일치하지 않습니다. (남은 시도 {left}회)", None

        raw_token = secrets.token_urlsafe(32)
        sid_hash = hashlib.sha256(raw_token.encode("ascii")).hexdigest()
        ttl = REMEMBER_MAX_AGE if remember else SESSION_TTL_S
        now_iso = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        auth["failed_attempts"] = 0
        auth["locked_until"] = 0.0
        auth["sessions"][sid_hash] = {
            "id": sid_hash[:12],
            "label": (label or "브라우저")[:80],
            "remember": bool(remember),
            "created_at": now_iso,
            "last_seen": now_iso,
            "expires_at": now + ttl,
        }
        save_auth(cfg, auth)
        return True, 200, "", raw_token


def check_session(cfg, raw_token: str) -> dict | None:
    if not raw_token:
        return None
    sid_hash = hashlib.sha256(raw_token.encode("ascii", errors="ignore")).hexdigest()
    now = time.time()
    with _AUTH_LOCK:
        auth = load_auth(cfg)
        dirty = _prune_sessions(auth, now)
        sess = auth["sessions"].get(sid_hash)
        if not sess:
            if dirty:
                save_auth(cfg, auth)
            return None
        sess["last_seen"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        save_auth(cfg, auth)
        return dict(sess, _hash=sid_hash)


def revoke_session(cfg, raw_token: str = "", session_id: str = "", all_others: bool = False) -> int:
    with _AUTH_LOCK:
        auth = load_auth(cfg)
        sessions = auth.get("sessions", {})
        cur_hash = hashlib.sha256(raw_token.encode("ascii", errors="ignore")).hexdigest() if raw_token else ""
        removed = 0
        if all_others:
            for k in list(sessions):
                if k != cur_hash:
                    del sessions[k]
                    removed += 1
        elif session_id:
            for k, v in list(sessions.items()):
                if v.get("id") == session_id:
                    del sessions[k]
                    removed += 1
        elif cur_hash and cur_hash in sessions:
            del sessions[cur_hash]
            removed = 1
        if removed:
            save_auth(cfg, auth)
        return removed


def is_setup_completed(cfg) -> bool:
    prefs_p = _prefs_path(cfg)
    if prefs_p.exists():
        return bool(load_prefs(cfg).get("setup_completed"))
    auth = load_auth(cfg)
    return has_password(auth) and bool(cfg.get("mailbox")) and bool(cfg.get("secret"))


def reset_password_cli(cfg) -> int:
    import getpass
    print("[2G톡] 비밀번호 재설정 (4~128자)")
    pw1 = getpass.getpass("새 비밀번호(또는 PIN): ")
    pw2 = getpass.getpass("새 비밀번호 확인: ")
    if pw1 != pw2:
        print("비밀번호가 서로 다릅니다.", file=sys.stderr)
        return 1
    try:
        set_password(cfg, pw1, clear_sessions=True)
    except ValueError as err:
        print(str(err), file=sys.stderr)
        return 1
    prefs = load_prefs(cfg)
    if not prefs.get("setup_completed") and cfg.get("mailbox"):
        save_prefs(cfg, {"setup_completed": True, "wizard_step": 6})
    print("비밀번호를 재설정했고 기존 로그인 세션을 모두 종료했습니다.")
    return 0


def _save_runtime_config(cfg, updates: dict) -> dict:
    cpath = _config_path(cfg)
    disk = _read_json_file(cpath, {})
    for key, val in updates.items():
        if val is None:
            continue
        disk[key] = val
        cfg[key] = val
    _atomic_write_json(cpath, disk)
    return disk


def participants(cfg):
    raw = cfg.get("agents")
    if raw is None:
        raw = list(dict.fromkeys([*cfg.get("aliases", {}).values(), *cfg.get("wake", {})])) or ["claude", "codex", "gemini"]
    if isinstance(raw, dict):
        raw = [dict(v, id=k) if isinstance(v, dict) else {"id": k, "name": v} for k, v in raw.items()]
    result = {}
    for value in raw:
        item = value if isinstance(value, dict) else {"id": value}
        key = g.norm(cfg, str(item.get("id") or item.get("name") or ""))
        if not key or key in ("group", "boss", "all", "user", "system") or any(c in key for c in "/\\:\0"):
            continue
        result[key] = {"id": key, "name": str(item.get("name") or key),
                       "title": str(item.get("title", "")), "engine": str(item.get("engine", ""))}
    return result


def agent_status(cfg):
    rows = []
    for key, item in participants(cfg).items():
        path = g.alarm_lock_path(cfg, key)
        try:
            seen = datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
        except OSError:
            seen = ""
        rows.append(dict(item, alive=g.is_alarm_armed(cfg, key) or g._is_busy(cfg, key),
                         last_seen=seen, status_note="최근 알람 또는 작업 활동 기준"))
    return rows


def room_id(sender, target):
    t = str(target or "").strip().lower()
    if t.startswith("room:"):
        return t
    if t == "all" or (sender == "system" and t == "user"):
        return "legacy:all"
    if "user" in (sender, t):
        return "boss-" + (t if sender == "user" else sender)
    return "pair:" + json.dumps(sorted((sender, t)), ensure_ascii=False, separators=(",", ":"))


def timestamp_ms(value):
    try:
        return int(datetime.fromisoformat(value).timestamp() * 1000)
    except (TypeError, ValueError, OSError, OverflowError):
        return 0


def _inspect_attachment(cfg, row: dict) -> dict:
    rel = str(row.get("file") or "").strip()
    if not rel:
        return {}
    fhash = str(row.get("fhash") or "").strip()
    fsize = row.get("fsize")
    if not fhash:
        return {"attach_status": "legacy", "attach_name": Path(rel).name}
    if cfg.get("secret") and not g.verified(cfg, row):
        return {"attach_status": "tampered", "attach_name": Path(rel).name, "attach_size": int(fsize or 0)}
    p = g.resolve_mailbox_attachment(cfg, rel)
    if p is None or not p.is_file():
        return {"attach_status": "syncing", "attach_name": Path(rel).name, "attach_size": int(fsize or 0)}
    allow_code = bool((load_prefs(cfg).get("attachments") or {}).get("allow_code", False))
    if g.is_blocked_attachment(p.name, allow_code=allow_code):
        return {"attach_status": "blocked", "attach_name": p.name, "attach_size": int(fsize or 0)}
    actual_hash, actual_size = g.sha256_file(p)
    if fsize is not None and actual_size != int(fsize):
        return {"attach_status": "syncing", "attach_name": p.name, "attach_size": int(fsize)}
    if actual_hash != fhash:
        return {"attach_status": "tampered", "attach_name": p.name, "attach_size": actual_size}
    sub_rel = rel[len("attachments/"):] if rel.startswith("attachments/") else p.name
    return {
        "attach_status": "ok",
        "attach_name": p.name,
        "attach_size": actual_size,
        "attach_url": "/api/attachments/" + sub_rel,
    }


def load_messages(cfg, days=2):
    days = min(90, max(1, days))
    people = participants(cfg)
    prefs = load_prefs(cfg)
    names = {key: value["name"] for key, value in people.items()}
    names["user"] = prefs.get("user_name") or "사용자"
    names["system"] = "2G톡"
    custom_rooms = g.load_rooms(cfg)
    valid_targets = set(names) | {"all"} | {f"room:{rid}" for rid in custom_rooms}
    rows = g.all_messages(dict(cfg, lookback_days=90)) if cfg.get("secret") else []
    cutoff = (datetime.now().date() - timedelta(days=days - 1)).isoformat()
    receipts = {}
    for row in rows:
        refs = row.get("ref")
        if row.get("kind") == "read" and isinstance(refs, list):
            for ref in refs:
                if isinstance(ref, str):
                    receipts.setdefault(ref, {})[row["from"]] = row["ts"]
    messages, rooms, older = [], {}, False
    has_legacy_all = False
    for row in rows:
        sender, target = row.get("from"), row.get("to")
        if row.get("kind") == "read" or sender not in names or target not in valid_targets:
            continue
        if sender == "user" and not g.verified_user(cfg, row):
            continue
        if row["ts"][:10] < cutoff:
            older = True
            continue
        if target == "all":
            has_legacy_all = True
            targets = [k for k in names if k not in (sender, "system")]
        elif str(target).startswith("room:"):
            rm = custom_rooms.get(str(target)[5:]) or {}
            rm_members = [m for m in rm.get("members", []) if m in names]
            if "user" not in rm_members:
                rm_members.append("user")
            targets = [k for k in rm_members if k != sender]
        else:
            targets = [target]
        reads = receipts.get(row["id"], {})
        rec = [{"to": "boss" if k == "user" else k, "to_label": names[k],
                "read": k in reads, "read_at": reads.get(k, "")} for k in targets]
        unread = sum(not r["read"] for r in rec)
        stamp = timestamp_ms(row["ts"])
        rid = room_id(sender, target)
        to_label = custom_rooms[target[5:]]["name"] if str(target).startswith("room:") and target[5:] in custom_rooms else names.get(target, "전체")
        msg = {"id": row["id"], "ts": row["ts"], "ts_ms": stamp,
               "updated_ms": max([stamp] + [timestamp_ms(v) for v in reads.values()]),
               "from": names[sender], "from_code": "boss" if sender == "user" else sender,
               "to": to_label, "to_code": "boss" if target == "user" else target,
               "room": rid, "msg": row.get("msg", ""), "file": row.get("file", ""),
               "kind": "baton" if row.get("kind") in g.URGENT_KINDS else "text",
               "boss": sender == "user", "via_mobile": (sender == "user" and g.verified_user_source(cfg, row) == "mobile"),
               "unread_count": unread, "total_targets": len(rec), "recipients": rec}
        if msg["file"]:
            msg.update(_inspect_attachment(cfg, row))
        messages.append(msg)
        meta = rooms.setdefault(rid, {"unread": 0, "pending_ai": 0})
        meta["unread"] += int("user" in targets and "user" not in reads)
        meta["pending_ai"] += sum(r["to"] != "boss" and not r["read"] for r in rec)
        meta.update(last_msg=msg["msg"][:120], last_ts=row["ts"], last_ts_ms=stamp,
                    last_from=msg["from"], last_from_code=msg["from_code"])
    data = dict(
        messages=messages,
        rooms=rooms,
        custom_rooms=list(custom_rooms.values()),
        has_legacy_all=has_legacy_all,
        days=days,
        has_more_days=older,
    )
    data["cursor"] = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()[:24]
    return data


def mark_boss_room_read(room, cfg):
    if not cfg.get("secret"):
        return 0
    with g.AgentLock(cfg, "user"):
        pending = [row for row in g.inbox(cfg, "user") if room_id(row["from"], row["to"]) == room]
        g.mark_read(cfg, "user", pending)
        return len(pending)


def _test_mailbox_writable(mailbox_raw: str) -> tuple[bool, str, str]:
    raw = str(mailbox_raw or "").strip()
    if not raw:
        return False, "", "보관함 폴더 경로를 입력해 주세요."
    try:
        p = Path(raw).expanduser().resolve()
        p.mkdir(parents=True, exist_ok=True)
        probe = p / f".2g_write_test_{secrets.token_hex(6)}.tmp"
        token = secrets.token_hex(12)
        probe.write_text(token, encoding="utf-8")
        read_back = probe.read_text(encoding="utf-8")
        probe.unlink()
        if read_back != token:
            return False, str(p), "쓰기 후 검증 값이 일치하지 않습니다."
        return True, str(p), "보관함 쓰기·읽기 시험 통과"
    except OSError as err:
        return False, raw, f"보관함에 쓸 수 없습니다: {err}"


def _default_avatar_for_agent(ag: dict) -> str:
    brand = g._default_brand_id(ag)
    return f"brand:{brand}" if brand else ""


def _apply_default_agent_avatars(cfg, cleaned: list[dict], patch: dict | None = None) -> dict:
    cur_avatars = dict((load_prefs(cfg).get("avatars") or {}))
    updates = {}
    for ag in cleaned:
        aid = ag.get("id")
        if aid and aid not in cur_avatars:
            av = _default_avatar_for_agent(ag)
            if av:
                updates[aid] = av
    if updates:
        if patch is not None:
            merged = dict(patch.get("avatars") or {})
            for k, v in updates.items():
                merged.setdefault(k, v)
            patch["avatars"] = merged
        else:
            save_prefs(cfg, {"avatars": updates})
    return updates


def _sanitize_agents(raw_agents) -> list[dict]:
    if not isinstance(raw_agents, list):
        raise ValueError("AI 목록 형식이 올바르지 않습니다.")
    cleaned = []
    seen = set()
    for item in raw_agents:
        if not isinstance(item, dict):
            continue
        aid = re.sub(r"[^a-z0-9_.-]+", "-", str(item.get("id") or "").strip().lower()).strip("-")
        name = str(item.get("name") or aid).strip()[:40]
        if not aid or aid in ("group", "boss", "all", "user", "system") or aid in seen:
            continue
        seen.add(aid)
        cleaned.append({
            "id": aid,
            "name": name or aid,
            "title": str(item.get("title") or "").strip()[:40],
            "engine": str(item.get("engine") or "").strip()[:40],
        })
    return cleaned


class TwoGTalkServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def __init__(self, address, cfg, static_dir=STATIC_DIR, boss_pin=None, auth_required=None):
        if address[0] != "127.0.0.1":
            raise ValueError("loopback address required")
        self.cfg = cfg
        self.static_dir = Path(static_dir).resolve()
        self.csrf_token = secrets.token_urlsafe(32)
        self.boss_pin = os.environ.get("TWOGTALK_BOSS_PIN", "") if boss_pin is None else boss_pin
        self.auth_required = True if auth_required is None else bool(auth_required)
        super().__init__(address, TwoGTalkHandler)


class TwoGTalkHandler(BaseHTTPRequestHandler):
    server: TwoGTalkServer

    def handle(self):
        try:
            super().handle()
        except (ConnectionResetError, BrokenPipeError):
            pass

    def log_message(self, fmt: str, *args) -> None:
        if os.environ.get("TWOGTALK_QUIET") == "1":
            return
        sys.stderr.write(f"[2G톡] {self.address_string()} - {fmt % args}\n")

    def _allowed_hosts(self) -> set[str]:
        p = self.server.server_port
        return {f"127.0.0.1:{p}", f"localhost:{p}"}

    def _allowed_origins(self) -> set[str]:
        p = self.server.server_port
        return {f"http://127.0.0.1:{p}", f"http://localhost:{p}"}

    def _check_host(self) -> bool:
        host_hdr = (self.headers.get("Host") or "").strip().lower()
        return host_hdr in self._allowed_hosts()

    def _is_https_request(self) -> bool:
        proto = (self.headers.get("X-Forwarded-Proto") or "").strip().lower()
        return proto == "https"

    def _is_true_local_request(self) -> bool:
        peer = self.client_address[0] if getattr(self, "client_address", None) else ""
        if peer not in ("127.0.0.1", "::1"):
            return False
        host_hdr = (self.headers.get("Host") or "").split(":", 1)[0].strip().lower()
        if host_hdr not in ("127.0.0.1", "localhost"):
            return False
        for hdr in ("X-Forwarded-For", "X-Forwarded-Proto", "X-Forwarded-Host", "Forwarded", "X-Real-IP"):
            if self.headers.get(hdr) is not None:
                return False
        return True

    def _is_remote_or_https(self) -> bool:
        return not self._is_true_local_request()

    def _auth_enforced(self) -> bool:
        if not self.server.auth_required:
            return False
        if self._is_remote_or_https():
            return True
        auth = load_auth(self.server.cfg)
        return bool(auth.get("auth_enabled", True))

    def _session_cookie_token(self) -> str:
        raw = self.headers.get("Cookie") or ""
        if not raw:
            return ""
        c = SimpleCookie()
        try:
            c.load(raw)
        except Exception:
            return ""
        morsel = c.get(SESSION_COOKIE)
        return morsel.value if morsel else ""

    def _current_session(self) -> dict | None:
        return check_session(self.server.cfg, self._session_cookie_token())

    def _session_cookie_header(self, token: str, remember: bool = False, clear: bool = False) -> str:
        parts = [f"{SESSION_COOKIE}={token}", "Path=/", "HttpOnly", "SameSite=Strict"]
        if clear:
            parts.append("Max-Age=0")
        elif remember:
            parts.append(f"Max-Age={REMEMBER_MAX_AGE}")
        if self._is_https_request():
            parts.append("Secure")
        return "; ".join(parts)

    def _check_post_security(self) -> tuple[bool, int, str]:
        if not self._check_host():
            return False, 403, "허용되지 않은 Host 헤더입니다."

        origin = self.headers.get("Origin")
        if origin is not None and origin.strip().lower() not in self._allowed_origins():
            return False, 403, "허용되지 않은 Origin 헤더입니다."

        sec_site = (self.headers.get("Sec-Fetch-Site") or "").strip().lower()
        if sec_site and sec_site not in ("same-origin", "none"):
            return False, 403, "교차 출처 요청이 차단되었습니다."

        tok = (self.headers.get("X-2G-Token") or "").strip()
        if not tok or not secrets.compare_digest(tok.encode(), self.server.csrf_token.encode()):
            return False, 403, "유효하지 않은 보안 토큰입니다."

        if self.server.boss_pin:
            pin_hdr = (self.headers.get("X-2G-Pin") or "").strip()
            if not pin_hdr or not secrets.compare_digest(pin_hdr.encode(), self.server.boss_pin.encode()):
                return False, 403, "사용자 본인 PIN 인증이 필요합니다."

        ctype = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
        route = urlparse(self.path).path
        allowed_ctypes = (
            ("application/json", "multipart/form-data")
            if route in ("/api/avatars/upload", "/api/sounds/upload", "/api/upload")
            else ("application/json",)
        )
        if ctype not in allowed_ctypes:
            return False, 403, "Content-Type은 application/json 이어야 합니다."

        return True, 200, ""

    def _send_bytes(
        self,
        status: int,
        body: bytes,
        content_type: str,
        extra_headers: dict[str, str] | list[tuple[str, str]] | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        if extra_headers:
            items = extra_headers.items() if isinstance(extra_headers, dict) else extra_headers
            for k, v in items:
                self.send_header(k, v)
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _send_json(self, status: int, data: object, extra_headers=None) -> None:
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        hdrs = [("Cache-Control", "no-store")]
        if extra_headers:
            hdrs.extend(extra_headers.items() if isinstance(extra_headers, dict) else extra_headers)
        self._send_bytes(status, raw, "application/json; charset=utf-8", hdrs)

    def _send_redirect(self, location: str) -> None:
        self._send_bytes(302, b"", "text/plain; charset=utf-8", [("Location", location), ("Cache-Control", "no-store")])

    def _read_json_body(self, limit: int = MAX_POST_BYTES) -> tuple[dict | None, int, str]:
        cl_raw = self.headers.get("Content-Length")
        if cl_raw is None:
            return None, 403, "Content-Length 헤더가 필요합니다."
        try:
            cl = int(cl_raw)
        except ValueError:
            return None, 403, "잘못된 Content-Length 입니다."
        if cl < 0:
            return None, 403, "잘못된 요청 크기입니다."
        if cl > limit:
            return None, 413, "요청 본문이 허용 크기를 초과했습니다."

        raw = self.rfile.read(min(cl, limit + 1))
        if len(raw) != cl:
            return None, 400, "요청 본문이 완전히 도착하지 않았습니다."
        if len(raw) > limit:
            return None, 413, "요청 본문이 허용 크기를 초과했습니다."
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return None, 400, "올바른 JSON 형식이 아닙니다."
        if not isinstance(parsed, dict):
            return None, 400, "JSON 객체가 필요합니다."
        return parsed, 200, ""

    def _serve_index(self) -> None:
        self._serve_html_with_csrf("index.html")

    def _serve_html_with_csrf(self, filename: str) -> None:
        index_path = self.server.static_dir / filename
        if not index_path.is_file():
            self._send_json(404, {"ok": False, "error": f"{filename} 파일을 찾을 수 없습니다."})
            return
        html = index_path.read_text(encoding="utf-8")
        meta_tag = f'<meta name="2g-token" content="{self.server.csrf_token}">'
        if "{{CSRF_TOKEN_META}}" in html:
            html = html.replace("{{CSRF_TOKEN_META}}", meta_tag, 1)
        elif '<meta name="2g-token"' in html:
            html = re.sub(r'<meta\s+name="2g-token"[^>]*>', meta_tag, html, count=1)
        elif "</head>" in html:
            html = html.replace("</head>", f"  {meta_tag}\n</head>", 1)
        else:
            html = meta_tag + "\n" + html

        self._send_bytes(
            200,
            html.encode("utf-8"),
            "text/html; charset=utf-8",
            {
                "Cache-Control": "no-store, max-age=0",
                "Content-Security-Policy": (
                    "default-src 'self'; "
                    "img-src 'self' data:; "
                    "style-src 'self' 'unsafe-inline'; "
                    "script-src 'self'; "
                    "connect-src 'self'; "
                    "frame-ancestors 'none'; "
                    "base-uri 'self'"
                ),
            },
        )

    def _serve_static(self, rel_path: str) -> None:
        decoded = unquote(rel_path or "")
        if "\x00" in decoded or "\\" in decoded:
            self._send_json(403, {"ok": False, "error": "허용되지 않은 경로입니다."})
            return
        clean_rel = decoded.lstrip("/")
        if clean_rel.startswith("static/"):
            clean_rel = clean_rel[len("static/"):]
        if not clean_rel or clean_rel == "index.html":
            self._serve_index()
            return
        if ".." in Path(clean_rel).parts:
            self._send_json(403, {"ok": False, "error": "허용되지 않은 경로입니다."})
            return
        try:
            target = (self.server.static_dir / clean_rel).resolve()
            target.relative_to(self.server.static_dir)
        except (OSError, ValueError):
            self._send_json(403, {"ok": False, "error": "허용되지 않은 경로입니다."})
            return

        if not target.is_file():
            self._send_json(404, {"ok": False, "error": "파일을 찾을 수 없습니다."})
            return

        ctype, _ = mimetypes.guess_type(str(target))
        if target.suffix.lower() == ".svg":
            ctype = "image/svg+xml"
        elif target.suffix.lower() == ".js":
            ctype = "application/javascript; charset=utf-8"
        elif target.suffix.lower() == ".css":
            ctype = "text/css; charset=utf-8"
        elif not ctype:
            ctype = "application/octet-stream"

        data = target.read_bytes()
        self._send_bytes(200, data, ctype, {"Cache-Control": "no-cache"})

    def _auth_status_payload(self) -> dict:
        prefs = load_prefs(self.server.cfg)
        auth = load_auth(self.server.cfg)
        setup_done = is_setup_completed(self.server.cfg)
        enforced = self._auth_enforced()
        sess = self._current_session() if enforced else {"id": "local"}
        now = time.time()
        locked_until = float(auth.get("locked_until", 0.0) or 0.0)
        return {
            "setup_completed": setup_done,
            "auth_required": self.server.auth_required,
            "auth_enabled": bool(auth.get("auth_enabled", True)),
            "auth_enforced": enforced,
            "remote_or_https": self._is_remote_or_https(),
            "authenticated": bool(sess) or (not enforced),
            "locked": locked_until > now,
            "retry_after": max(0, int(locked_until - now)) if locked_until > now else 0,
            "pin_required": bool(self.server.boss_pin),
            "user_name": prefs.get("user_name") or "사용자",
            "theme": prefs.get("theme", "system"),
            "font_size": prefs.get("font_size", "medium"),
            "default_device": prefs.get("default_device", "desktop"),
            "avatars": prefs.get("avatars", {}),
            "notifications": prefs.get("notifications", {}),
        }

    def _is_authenticated_for_api(self) -> bool:
        if not self._auth_enforced():
            return True
        return self._current_session() is not None

    def do_GET(self) -> None:
        if not self._check_host():
            self._send_json(403, {"ok": False, "error": "허용되지 않은 Host 헤더입니다."})
            return

        parsed = urlparse(self.path)
        route = parsed.path
        qs = parse_qs(parsed.query)

        if route in ("/", "/index.html"):
            if self.server.auth_required:
                suffix = f"?{parsed.query}" if parsed.query else ""
                if not is_setup_completed(self.server.cfg):
                    self._send_redirect("/setup" + suffix)
                    return
                if self._auth_enforced() and self._current_session() is None:
                    self._send_redirect("/login" + suffix)
                    return
            self._serve_index()
            return

        if route in ("/setup", "/login", "/settings"):
            self._serve_index()
            return

        if route == "/api/health":
            self._send_json(
                200,
                {
                    "ok": True,
                    "service": "2g-talk",
                    "distribution": "2g-phone",
                    "version": APP_VERSION,
                    "instance": instance_id(self.server.cfg),
                    "pin_required": bool(self.server.boss_pin),
                    "setup_completed": is_setup_completed(self.server.cfg),
                },
            )
            return

        if route == "/api/auth/status":
            self._send_json(200, self._auth_status_payload())
            return

        if route == "/api/setup/state":
            if is_setup_completed(self.server.cfg):
                if not self._is_authenticated_for_api():
                    self._send_json(401, {"ok": False, "error": "로그인이 필요합니다."})
                    return
            elif not self._is_true_local_request():
                self._send_json(403, {"ok": False, "error": "PC에서 첫 설정을 끝내 주세요."})
                return
            prefs = load_prefs(self.server.cfg)
            auth = load_auth(self.server.cfg)
            self._send_json(200, {
                "setup_completed": is_setup_completed(self.server.cfg),
                "wizard_step": int(prefs.get("wizard_step", 1) or 1),
                "user_name": prefs.get("user_name") or "사용자",
                "mailbox": str(self.server.cfg.get("mailbox") or ""),
                "secret_set": bool(self.server.cfg.get("secret")),
                "password_set": has_password(auth),
                "agents": list(participants(self.server.cfg).values()),
                "notifications": prefs.get("notifications"),
                "theme": prefs.get("theme", "system"),
            })
            return

        if route == "/sounds-test":
            self._serve_static("/sounds_test.html")
            return

        if route == "/mobile-setup":
            if not self._is_true_local_request():
                self._send_json(403, {"ok": False, "error": "핸드폰 연결 안내 화면은 PC(127.0.0.1)에서만 열 수 있습니다."})
                return
            if not self._is_authenticated_for_api():
                self._send_redirect("/login")
                return
            self._serve_html_with_csrf("mobile_setup.html")
            return

        if route in ("/sw.js", "/manifest.webmanifest", "/favicon.ico", "/favicon.svg"):
            self._serve_static(route)
            return

        if (route.startswith("/static/") or route in ("/app.js", "/style.css", "/tokens.css", "/theme-init.js", "/offline.html")
                or route.startswith("/avatars/")):
            self._serve_static(route)
            return

        if route.startswith("/api/"):
            if not self._is_authenticated_for_api():
                self._send_json(401, {"ok": False, "error": "로그인이 필요합니다."})
                return

            if route == "/api/messages":
                days_raw = (qs.get("days") or ["2"])[0]
                since_raw = (qs.get("since") or [""])[0].strip()
                try:
                    days = int(days_raw)
                except ValueError:
                    days = 2

                snap = load_messages(self.server.cfg, days=days)
                etag = f'"{snap["cursor"]}"'
                inm = (self.headers.get("If-None-Match") or "").strip()
                if inm and inm == etag:
                    self._send_bytes(304, b"", "text/plain; charset=utf-8", {"ETag": etag, "Cache-Control": "no-store"})
                    return

                if since_raw:
                    if since_raw == snap["cursor"]:
                        snap["messages"] = []
                        snap["unchanged"] = True
                    elif since_raw.isdigit() and int(since_raw) > 0:
                        since_ms = int(since_raw)
                        snap["messages"] = [m for m in snap["messages"] if m.get("updated_ms", 0) >= since_ms]

                self._send_json(200, snap, {"ETag": etag})
                return

            if route == "/api/agents":
                self._send_json(200, agent_status(self.server.cfg))
                return

            if route == "/api/rooms":
                self._send_json(200, {"rooms": list(g.load_rooms(self.server.cfg).values())})
                return

            if route == "/api/mobile/setup-info":
                if not self._is_true_local_request():
                    self._send_json(403, {"ok": False, "error": "PC(127.0.0.1)에서만 접근할 수 있습니다."})
                    return
                cpath = _config_path(self.server.cfg)
                if cpath.is_file():
                    self.server.cfg.update(g.load_config(cpath))
                ok_drive, resolved_mb = g.is_drive_mailbox(self.server.cfg.get("mailbox", ""))
                if not ok_drive:
                    self._send_json(400, {"ok": False, "error": f"로컬 보관함({resolved_mb})은 핸드폰(GAS)에서 접속할 수 없습니다. 구글 드라이브 폴더로 설정한 뒤 다시 시도해 주세요."})
                    return
                g.ensure_mobile_keys(self.server.cfg)
                bdir = g.state_path(self.server.cfg, "mobile_bundle")
                rebuild = qs.get("rebuild") == ["1"] or not (bdir / "Index.html").is_file() or not (bdir / "Code.gs").is_file()
                if rebuild:
                    info = g.build_mobile_bundle(self.server.cfg)
                else:
                    info = {
                        "bundle_dir": str(bdir),
                        "sizes": {
                            fn: (bdir / fn).stat().st_size
                            for fn in ("Code.gs", "Index.html", "appsscript.json")
                            if (bdir / fn).is_file()
                        },
                    }
                files_map = {
                    fn: (bdir / fn).read_text(encoding="utf-8")
                    for fn in ("Code.gs", "Index.html", "appsscript.json")
                    if (bdir / fn).is_file()
                }
                self._send_json(200, {
                    "ok": True,
                    "mailbox": resolved_mb,
                    "bundle_dir": info["bundle_dir"],
                    "sizes": info["sizes"],
                    "files": files_map,
                    "mobile_web_app_url": str(self.server.cfg.get("mobile_web_app_url") or ""),
                    "secret_set": bool(self.server.cfg.get("secret")),
                    "mobile_key_set": bool(self.server.cfg.get("mobile_user_key")),
                })
                return

            if route == "/api/auth/sessions":
                cur_sess = self._current_session()
                cur_id = cur_sess.get("id") if cur_sess else ""
                auth = load_auth(self.server.cfg)
                _prune_sessions(auth)
                rows = [
                    {
                        "id": v.get("id", ""),
                        "label": v.get("label", "브라우저"),
                        "remember": bool(v.get("remember")),
                        "created_at": v.get("created_at", ""),
                        "last_seen": v.get("last_seen", ""),
                        "current": v.get("id") == cur_id,
                    }
                    for v in auth.get("sessions", {}).values()
                ]
                self._send_json(200, {"sessions": rows})
                return

            if route.startswith("/api/avatars/"):
                fname = unquote(route[len("/api/avatars/"):])
                if (
                    not re.fullmatch(r"[A-Za-z0-9_.-]{1,120}", fname)
                    or ".." in fname
                    or "/" in fname
                    or "\\" in fname
                ):
                    self._send_json(403, {"ok": False, "error": "허용되지 않은 파일명입니다."})
                    return
                av_dir = _avatars_dir(self.server.cfg).resolve()
                try:
                    target = (av_dir / fname).resolve()
                    target.relative_to(av_dir)
                except (OSError, ValueError):
                    self._send_json(403, {"ok": False, "error": "허용되지 않은 경로입니다."})
                    return
                if not target.is_file():
                    self._send_json(404, {"ok": False, "error": "아바타를 찾을 수 없습니다."})
                    return
                ext = target.suffix.lower()
                ctype = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}.get(ext, "application/octet-stream")
                self._send_bytes(200, target.read_bytes(), ctype, {
                    "Cache-Control": "private, max-age=3600",
                    "X-Content-Type-Options": "nosniff",
                })
                return

            if route == "/api/sounds":
                cat = _read_json_file(STATIC_DIR / "sounds" / "index.json", {"sounds": []})
                custom = []
                sdir = _sounds_dir(self.server.cfg)
                for p in sorted(sdir.iterdir()):
                    if p.is_file() and p.suffix.lower() in (".wav", ".mp3", ".ogg"):
                        custom.append({
                            "id": f"custom:{p.name}",
                            "name": p.name,
                            "file": f"/api/sounds/{p.name}",
                            "size_bytes": p.stat().st_size,
                        })
                self._send_json(200, {"sounds": cat.get("sounds", []), "custom": custom})
                return

            if route.startswith("/api/sounds/"):
                fname = unquote(route[len("/api/sounds/"):])
                if (
                    not re.fullmatch(r"[A-Za-z0-9_.-]{1,120}", fname)
                    or ".." in fname
                    or "/" in fname
                    or "\\" in fname
                ):
                    self._send_json(403, {"ok": False, "error": "허용되지 않은 파일명입니다."})
                    return
                s_dir = _sounds_dir(self.server.cfg).resolve()
                try:
                    target = (s_dir / fname).resolve()
                    target.relative_to(s_dir)
                except (OSError, ValueError):
                    self._send_json(403, {"ok": False, "error": "허용되지 않은 경로입니다."})
                    return
                if not target.is_file():
                    self._send_json(404, {"ok": False, "error": "알림음을 찾을 수 없습니다."})
                    return
                ext = target.suffix.lower()
                ctype = {".wav": "audio/wav", ".mp3": "audio/mpeg", ".ogg": "audio/ogg"}.get(ext, "application/octet-stream")
                self._send_bytes(200, target.read_bytes(), ctype, {
                    "Cache-Control": "private, max-age=3600",
                    "X-Content-Type-Options": "nosniff",
                })
                return

            if route.startswith("/api/attachments/"):
                rel_raw = unquote(route[len("/api/attachments/"):])
                target = g.resolve_mailbox_attachment(self.server.cfg, "attachments/" + rel_raw)
                if target is None:
                    self._send_json(403, {"ok": False, "error": "허용되지 않은 첨부 경로입니다."})
                    return
                if not target.is_file():
                    self._send_json(404, {"ok": False, "error": "첨부 파일을 찾을 수 없습니다."})
                    return
                allow_code = bool((load_prefs(self.server.cfg).get("attachments") or {}).get("allow_code", False))
                if g.is_blocked_attachment(target.name, allow_code=allow_code):
                    self._send_json(403, {"ok": False, "error": "허용되지 않는 첨부 파일 형식입니다."})
                    return
                ext = target.suffix.lower()
                inline_ok = (qs.get("inline") == ["1"]) and ext in (".png", ".jpg", ".jpeg", ".webp", ".gif")
                if inline_ok:
                    ctype = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                             ".webp": "image/webp", ".gif": "image/gif"}[ext]
                    disp = "inline"
                else:
                    ctype = "application/octet-stream"
                    safe_ascii = re.sub(r"[^A-Za-z0-9_.-]", "_", target.name)
                    from urllib.parse import quote
                    disp = f"attachment; filename=\"{safe_ascii}\"; filename*=UTF-8''{quote(target.name)}"
                self._send_bytes(200, target.read_bytes(), ctype, {
                    "Content-Disposition": disp,
                    "X-Content-Type-Options": "nosniff",
                    "Cache-Control": "private, max-age=300",
                })
                return

            if route == "/api/settings":
                prefs = load_prefs(self.server.cfg)
                auth = load_auth(self.server.cfg)
                mb = str(self.server.cfg.get("mailbox") or "")
                mb_ok = bool(mb and Path(mb).exists())
                self._send_json(200, {
                    "version": APP_VERSION,
                    "user_name": prefs.get("user_name") or "사용자",
                    "machine": self.server.cfg.get("machine", ""),
                    "mailbox": mb,
                    "mailbox_connected": mb_ok,
                    "secret_set": bool(self.server.cfg.get("secret")),
                    "mobile_web_app_url": str(self.server.cfg.get("mobile_web_app_url") or ""),
                    "agents": list(participants(self.server.cfg).values()),
                    "notifications": prefs.get("notifications"),
                    "attachments": prefs.get("attachments"),
                    "avatars": prefs.get("avatars", {}),
                    "display": {
                        "theme": prefs.get("theme", "system"),
                        "font_size": prefs.get("font_size", "medium"),
                        "default_device": prefs.get("default_device", "desktop"),
                    },
                    "security": {
                        "auth_enabled": bool(auth.get("auth_enabled", True)),
                        "remote_or_https": self._is_remote_or_https(),
                        "password_set": has_password(auth),
                    },
                })
                return

            self._send_json(404, {"ok": False, "error": "존재하지 않는 API 경로입니다."})
            return

        self._send_json(404, {"ok": False, "error": "존재하지 않는 경로입니다."})

    def do_POST(self) -> None:
        ok, code, reason = self._check_post_security()
        if not ok:
            self._send_json(code, {"ok": False, "error": reason})
            return

        parsed = urlparse(self.path)
        route = parsed.path
        if route == "/api/avatars/upload":
            if not self._is_authenticated_for_api():
                self._send_json(401, {"ok": False, "error": "로그인이 필요합니다."})
                return
            self._handle_avatar_upload()
            return

        if route == "/api/sounds/upload":
            if not self._is_authenticated_for_api():
                self._send_json(401, {"ok": False, "error": "로그인이 필요합니다."})
                return
            self._handle_sound_upload()
            return

        if route == "/api/upload":
            if not self._is_authenticated_for_api():
                self._send_json(401, {"ok": False, "error": "로그인이 필요합니다."})
                return
            self._handle_attachment_upload()
            return

        limit = MAX_SETUP_POST_BYTES if route in ("/api/setup/save", "/api/setup/complete", "/api/settings") else MAX_POST_BYTES
        body, b_code, b_err = self._read_json_body(limit=limit)
        if body is None:
            self._send_json(b_code, {"ok": False, "error": b_err})
            return

        if route == "/api/auth/login":
            pw = body.get("password")
            if not isinstance(pw, str) or not pw:
                self._send_json(400, {"ok": False, "error": "비밀번호를 입력해 주세요."})
                return
            remember = bool(body.get("remember", False))
            ua = (self.headers.get("User-Agent") or "브라우저").split(" ")[0][:40]
            success, status, err_msg, raw_tok = attempt_login(self.server.cfg, pw, remember=remember, label=ua)
            if not success or not raw_tok:
                self._send_json(status, {"ok": False, "error": err_msg})
                return
            cookie = self._session_cookie_header(raw_tok, remember=remember)
            self._send_json(200, {"ok": True}, [("Set-Cookie", cookie)])
            return

        if route == "/api/auth/logout":
            revoke_session(self.server.cfg, raw_token=self._session_cookie_token())
            cookie = self._session_cookie_header("", clear=True)
            self._send_json(200, {"ok": True}, [("Set-Cookie", cookie)])
            return

        if route.startswith("/api/setup/"):
            if is_setup_completed(self.server.cfg):
                if not self._is_authenticated_for_api():
                    self._send_json(401, {"ok": False, "error": "로그인이 필요합니다."})
                    return
            elif not self._is_true_local_request():
                self._send_json(403, {"ok": False, "error": "PC에서 첫 설정을 끝내 주세요."})
                return
            self._handle_setup_post(route, body)
            return

        if not self._is_authenticated_for_api():
            self._send_json(401, {"ok": False, "error": "로그인이 필요합니다."})
            return

        if route == "/api/prefs/theme":
            theme = str(body.get("theme") or "system").strip()
            if theme not in VALID_THEMES:
                self._send_json(400, {"ok": False, "error": "지원하지 않는 테마입니다."})
                return
            prefs = save_prefs(self.server.cfg, {"theme": theme})
            self._send_json(200, {"ok": True, "theme": prefs["theme"]})
            return

        if route == "/api/prefs/avatar":
            agent_id = str(body.get("agent") or "").strip().lower()
            avatar_val = str(body.get("avatar") or "badge").strip()
            if not re.fullmatch(r"[a-z0-9_-]{1,32}", agent_id) or (
                agent_id != "boss" and agent_id not in participants(self.server.cfg)
            ):
                self._send_json(400, {"ok": False, "error": "올바른 대화 상대를 지정해 주세요."})
                return
            if not _valid_avatar_value(self.server.cfg, avatar_val):
                self._send_json(400, {"ok": False, "error": "지원하지 않는 아이콘입니다."})
                return
            prefs = save_prefs(self.server.cfg, {"avatars": {agent_id: avatar_val}})
            self._send_json(200, {"ok": True, "agent": agent_id, "avatar": avatar_val, "avatars": prefs.get("avatars", {})})
            return

        if route == "/api/rooms/create":
            people = participants(self.server.cfg)
            if len(people) < 2:
                self._send_json(400, {"ok": False, "error": "AI를 2명 이상 등록하면 단톡방을 만들 수 있어요."})
                return
            name = str(body.get("name") or "").strip()[:40]
            raw_members = body.get("members")
            if not isinstance(raw_members, list):
                self._send_json(400, {"ok": False, "error": "참여할 AI를 선택해 주세요."})
                return
            members = []
            for m in raw_members:
                mid = g.norm(self.server.cfg, str(m))
                if mid not in people:
                    self._send_json(400, {"ok": False, "error": f"등록되지 않은 AI입니다: {m}"})
                    return
                if mid not in members:
                    members.append(mid)
            if len(members) < 2:
                self._send_json(400, {"ok": False, "error": "AI를 2명 이상 선택해 주세요."})
                return
            rid = "r_" + secrets.token_hex(4)
            try:
                room = g.save_custom_room(self.server.cfg, rid, name, members, is_new=True)
            except ValueError as err:
                self._send_json(400, {"ok": False, "error": str(err)})
                return
            self._send_json(200, {"ok": True, "room": room, "rooms": list(g.load_rooms(self.server.cfg).values())})
            return

        if route == "/api/rooms/update":
            rid = str(body.get("rid") or "").strip().lower()
            cur_rooms = g.load_rooms(self.server.cfg)
            if rid not in cur_rooms:
                self._send_json(404, {"ok": False, "error": "단톡방을 찾을 수 없습니다."})
                return
            people = participants(self.server.cfg)
            cur_rm = cur_rooms[rid]
            name = str(body.get("name") if "name" in body else cur_rm["name"]).strip()[:40]
            raw_members = body.get("members") if "members" in body else cur_rm["members"]
            if not isinstance(raw_members, list):
                self._send_json(400, {"ok": False, "error": "멤버 형식이 올바르지 않습니다."})
                return
            members = []
            for m in raw_members:
                mid = g.norm(self.server.cfg, str(m))
                if mid not in people:
                    self._send_json(400, {"ok": False, "error": f"등록되지 않은 AI입니다: {m}"})
                    return
                if mid not in members:
                    members.append(mid)
            try:
                room = g.save_custom_room(self.server.cfg, rid, name, members, is_new=False)
            except ValueError as err:
                self._send_json(400, {"ok": False, "error": str(err)})
                return
            self._send_json(200, {"ok": True, "room": room, "rooms": list(g.load_rooms(self.server.cfg).values())})
            return

        if route == "/api/rooms/delete":
            rid = str(body.get("rid") or "").strip().lower()
            deleted = g.delete_custom_room(self.server.cfg, rid)
            if not deleted:
                self._send_json(404, {"ok": False, "error": "단톡방을 찾을 수 없습니다."})
                return
            self._send_json(200, {"ok": True, "rooms": list(g.load_rooms(self.server.cfg).values())})
            return

        if route == "/api/send":
            to_val = str(body.get("to") or "").strip().lower()
            people = participants(self.server.cfg)
            valid_custom = to_val.startswith("room:") and to_val[5:] in g.load_rooms(self.server.cfg)
            if not valid_custom and to_val not in people:
                self._send_json(403, {"ok": False, "error": "허용되지 않은 수신자입니다."})
                return

            msg_raw = body.get("msg")
            if not isinstance(msg_raw, str):
                self._send_json(403, {"ok": False, "error": "메시지 문자열이 필요합니다."})
                return
            msg_clean = msg_raw.replace("\r\n", "\n").strip()
            if not (1 <= len(msg_clean) <= MAX_MSG_CHARS):
                self._send_json(403, {"ok": False, "error": "메시지는 1~2000자여야 합니다."})
                return

            urgent = bool(body.get("urgent", False))
            if not self.server.cfg.get("secret"):
                self._send_json(409, {"ok": False, "error": "PC 설정에 공용 서명 키(secret)를 지정해 주세요."})
                return
            target = to_val
            try:
                with g.AgentLock(self.server.cfg, "user"):
                    entry = g.send_user(self.server.cfg, target, msg_clean, "urgent" if urgent else "text")
            except (OSError, ValueError, TimeoutError):
                self._send_json(503, {"ok": False, "error": "로컬 서명 키와 보관함 연결을 확인하고 다시 시도해 주세요."})
                return
            self._send_json(200, {"ok": True, "sent": 1, "id": entry["id"]})
            return

        if route == "/api/read":
            room_val = str(body.get("room") or "").strip()
            count = mark_boss_room_read(room_val, cfg=self.server.cfg)
            self._send_json(200, {"ok": True, "read_count": count})
            return

        if route == "/api/auth/password":
            cur_pw = body.get("current_password")
            new_pw = body.get("new_password")
            auth = load_auth(self.server.cfg)
            if has_password(auth) and not _verify_password_digest(auth, str(cur_pw or "")):
                self._send_json(403, {"ok": False, "error": "현재 비밀번호가 일치하지 않습니다."})
                return
            try:
                set_password(self.server.cfg, str(new_pw or ""), clear_sessions=True)
            except ValueError as err:
                self._send_json(400, {"ok": False, "error": str(err)})
                return
            ok_login, _, _, new_tok = attempt_login(self.server.cfg, str(new_pw), remember=False, label="비밀번호 변경")
            headers = [("Set-Cookie", self._session_cookie_header(new_tok))] if ok_login and new_tok else None
            self._send_json(200, {"ok": True}, headers)
            return

        if route == "/api/auth/sessions/revoke":
            sid = str(body.get("session_id") or "").strip()
            all_others = bool(body.get("all_others", False))
            removed = revoke_session(self.server.cfg, raw_token=self._session_cookie_token(),
                                     session_id=sid, all_others=all_others)
            self._send_json(200, {"ok": True, "removed": removed})
            return

        if route == "/api/mobile/copy-secret":
            if not self._is_true_local_request():
                self._send_json(403, {"ok": False, "error": "PC(127.0.0.1)에서만 복사할 수 있습니다."})
                return
            cpath = _config_path(self.server.cfg)
            if cpath.is_file():
                self.server.cfg.update(g.load_config(cpath))
            g.ensure_mobile_keys(self.server.cfg)
            kind = str(body.get("kind") or "").strip()
            if kind == "secret":
                val = str(self.server.cfg.get("secret") or "")
            elif kind == "mobile_user_key":
                val = str(self.server.cfg.get("mobile_user_key") or "")
            else:
                self._send_json(400, {"ok": False, "error": "유효하지 않은 키 종류입니다."})
                return
            self._send_json(200, {"ok": True, "value": val})
            return

        if route == "/api/mobile/pair-qr":
            if not self._is_true_local_request():
                self._send_json(403, {"ok": False, "error": "PC(127.0.0.1)에서만 폰 연결 QR을 만들 수 있습니다."})
                return
            cpath = _config_path(self.server.cfg)
            if cpath.is_file():
                self.server.cfg.update(g.load_config(cpath))
            cfg = self.server.cfg
            ok_drive, resolved_mb = g.is_drive_mailbox(cfg.get("mailbox", ""))
            if not ok_drive:
                self._send_json(400, {"ok": False, "error": f"로컬 보관함({resolved_mb})은 핸드폰에서 접속할 수 없습니다. 구글 드라이브 폴더로 설정한 뒤 다시 시도해 주세요."})
                return
            try:
                g.ensure_mobile_keys(cfg)
                bundle = g.build_mobile_bundle(cfg)
                deployed = bool(cfg.get("mobile_web_app_url")) and cfg.get("mobile_deployed_sha") == g.mobile_bundle_sha(bundle["bundle_dir"])
                if not deployed and g.deploy_mobile(cfg, False) != 0:
                    self._send_json(500, {"ok": False, "error": "구글 웹앱 배포에 실패했습니다. 터미널에서 `twogphone.py mobile deploy`를 실행해 안내를 확인해 주세요(처음 한 번 `clasp login` 필요)."})
                    return
                code = g.create_mobile_pair(cfg)  # deploy_mobile already saved the URL into cfg
            except (OSError, ValueError) as err:
                self._send_json(500, {"ok": False, "error": f"폰 연결 QR을 만들지 못했습니다: {err}"})
                return
            url = str(cfg.get("mobile_web_app_url") or "")
            self._send_json(200, {"ok": True, "qr_url": f"{url}?pair={code}", "expires_sec": g.MOBILE_PAIR_TTL_SEC})
            return

        if route == "/api/mobile/rotate":
            if not self._is_true_local_request():
                self._send_json(403, {"ok": False, "error": "PC(127.0.0.1)에서만 재발급할 수 있습니다."})
                return
            g.rotate_mobile_key(self.server.cfg)
            self._send_json(200, {"ok": True})
            return

        if route == "/api/settings":
            self._handle_settings_post(body)
            return

        self._send_json(404, {"ok": False, "error": "존재하지 않는 API 경로입니다."})

    def _handle_setup_post(self, route: str, body: dict) -> None:
        if route == "/api/setup/test-mailbox":
            ok_mb, resolved, msg = _test_mailbox_writable(body.get("mailbox", ""))
            self._send_json(200 if ok_mb else 400, {"ok": ok_mb, "mailbox": resolved, "message": msg})
            return

        if route in ("/api/setup/save", "/api/setup/complete"):
            if is_setup_completed(self.server.cfg):
                for protected_key in ("password", "secret", "mailbox"):
                    if protected_key in body:
                        self._send_json(403, {
                            "ok": False,
                            "error": "설정 완료 후에는 비밀번호·서명 키·보관함을 마법사 API로 변경할 수 없습니다.",
                        })
                        return
            patch: dict = {}
            if "wizard_step" in body:
                try:
                    patch["wizard_step"] = max(1, min(6, int(body["wizard_step"])))
                except (TypeError, ValueError):
                    pass
            if isinstance(body.get("user_name"), str) and body["user_name"].strip():
                patch["user_name"] = body["user_name"].strip()[:40]
            if isinstance(body.get("theme"), str) and body["theme"] in VALID_THEMES:
                patch["theme"] = body["theme"]
            if isinstance(body.get("notifications"), dict):
                patch["notifications"] = body["notifications"]

            if isinstance(body.get("password"), str) and body["password"]:
                try:
                    set_password(self.server.cfg, body["password"], clear_sessions=False)
                except ValueError as err:
                    self._send_json(400, {"ok": False, "error": str(err)})
                    return

            cfg_updates: dict = {}
            if isinstance(body.get("mailbox"), str) and body["mailbox"].strip():
                ok_mb, resolved, msg = _test_mailbox_writable(body["mailbox"])
                if not ok_mb:
                    self._send_json(400, {"ok": False, "error": msg})
                    return
                cfg_updates["mailbox"] = resolved
            if isinstance(body.get("secret"), str) and body["secret"].strip():
                cfg_updates["secret"] = body["secret"].strip()
            elif not self.server.cfg.get("secret"):
                cfg_updates["secret"] = secrets.token_hex(16)
            if "agents" in body:
                try:
                    cleaned = _sanitize_agents(body["agents"])
                    if not cleaned:
                        self._send_json(400, {"ok": False, "error": "대화할 AI를 최소 1명 이상 추가해 주세요."})
                        return
                    cfg_updates["agents"] = cleaned
                    _apply_default_agent_avatars(self.server.cfg, cleaned, patch)
                except ValueError as err:
                    self._send_json(400, {"ok": False, "error": str(err)})
                    return
            if cfg_updates:
                _save_runtime_config(self.server.cfg, cfg_updates)

            if route == "/api/setup/complete":
                auth = load_auth(self.server.cfg)
                if not has_password(auth):
                    self._send_json(400, {"ok": False, "error": "로그인 비밀번호(또는 PIN)를 먼저 만들어 주세요."})
                    return
                if not self.server.cfg.get("mailbox"):
                    self._send_json(400, {"ok": False, "error": "보관함 폴더를 지정하고 쓰기 시험을 완료해 주세요."})
                    return
                patch["setup_completed"] = True
                patch["wizard_step"] = 6
                save_prefs(self.server.cfg, patch)
                raw_token = secrets.token_urlsafe(32)
                sid_hash = hashlib.sha256(raw_token.encode("ascii")).hexdigest()
                now = time.time()
                now_iso = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                with _AUTH_LOCK:
                    auth = load_auth(self.server.cfg)
                    auth["sessions"][sid_hash] = {
                        "id": sid_hash[:12],
                        "label": "초기 설정 완료",
                        "remember": False,
                        "created_at": now_iso,
                        "last_seen": now_iso,
                        "expires_at": now + SESSION_TTL_S,
                    }
                    save_auth(self.server.cfg, auth)
                cookie = self._session_cookie_header(raw_token, remember=False)
                self._send_json(200, {"ok": True, "setup_completed": True}, [("Set-Cookie", cookie)])
                return

            save_prefs(self.server.cfg, patch)
            self._send_json(200, {"ok": True})
            return

        self._send_json(404, {"ok": False, "error": "알 수 없는 마법사 요청입니다."})

    def _handle_settings_post(self, body: dict) -> None:
        tab = str(body.get("tab") or "").strip()
        if tab == "profile":
            name = str(body.get("user_name") or "").strip()[:40]
            if not name:
                self._send_json(400, {"ok": False, "error": "표시 이름을 입력해 주세요."})
                return
            patch = {"user_name": name}
            if "avatar" in body:
                if not _valid_avatar_value(self.server.cfg, body["avatar"]):
                    self._send_json(400, {"ok": False, "error": "사용할 수 없는 프로필 아이콘입니다."})
                    return
                patch["avatars"] = {"boss": body["avatar"]}
            prefs = save_prefs(self.server.cfg, patch)
            self._send_json(200, {"ok": True, "user_name": name, "avatars": prefs["avatars"]})
            return

        if tab == "agents":
            try:
                cleaned = _sanitize_agents(body.get("agents"))
            except ValueError as err:
                self._send_json(400, {"ok": False, "error": str(err)})
                return
            if not cleaned:
                self._send_json(400, {"ok": False, "error": "AI를 최소 1명 이상 남겨 주세요."})
                return
            avatars = body.get("avatars", {})
            ids = {ag["id"] for ag in cleaned}
            if not isinstance(avatars, dict) or any(
                key not in ids or not _valid_avatar_value(self.server.cfg, val)
                for key, val in avatars.items()
            ):
                self._send_json(400, {"ok": False, "error": "AI와 아이콘 선택을 확인해 주세요."})
                return
            patch = {"avatars": avatars}
            _apply_default_agent_avatars(self.server.cfg, cleaned, patch)
            _save_runtime_config(self.server.cfg, {"agents": cleaned})
            prefs = save_prefs(self.server.cfg, patch)
            self._send_json(200, {"ok": True, "agents": cleaned, "avatars": prefs["avatars"]})
            return

        if tab == "notifications":
            n = body.get("notifications")
            if not isinstance(n, dict):
                self._send_json(400, {"ok": False, "error": "알림 설정 형식이 올바르지 않습니다."})
                return
            sound = str(n.get("sound") or "tugitok").strip()
            urgent_sound = str(n.get("urgent_sound") or "alarm").strip()
            if not _valid_sound_value(self.server.cfg, sound):
                sound = "tugitok"
            if not _valid_sound_value(self.server.cfg, urgent_sound):
                urgent_sound = "alarm"
            try:
                vol = max(0, min(100, int(n.get("volume", 80))))
            except (TypeError, ValueError):
                vol = 80
            raw_ov = n.get("overrides")
            overrides = {}
            if isinstance(raw_ov, dict):
                for k, v in raw_ov.items():
                    ks = str(k).strip()
                    vs = str(v).strip()
                    if ks and len(ks) <= 64 and _valid_sound_value(self.server.cfg, vs):
                        overrides[ks] = vs
            prefs = save_prefs(self.server.cfg, {
                "notifications": {
                    "enabled": bool(n.get("enabled", False)),
                    "sound": sound,
                    "urgent_sound": urgent_sound,
                    "volume": vol,
                    "dnd_enabled": bool(n.get("dnd_enabled", False)),
                    "dnd_start": str(n.get("dnd_start") or "23:00")[:5],
                    "dnd_end": str(n.get("dnd_end") or "07:00")[:5],
                    "dnd_allow_urgent": bool(n.get("dnd_allow_urgent", True)),
                    "browser_notify": bool(n.get("browser_notify", False)),
                    "overrides": overrides,
                }
            })
            self._send_json(200, {"ok": True, "notifications": prefs["notifications"]})
            return

        if tab == "attachments":
            a = body.get("attachments")
            if not isinstance(a, dict):
                self._send_json(400, {"ok": False, "error": "첨부 설정 형식이 올바르지 않습니다."})
                return
            try:
                max_mb = max(1, min(100, int(a.get("max_mb", 25))))
                max_files = max(1, min(5, int(a.get("max_files", 5))))
            except (TypeError, ValueError):
                self._send_json(400, {"ok": False, "error": "숫자 값이 올바르지 않습니다."})
                return
            prefs = save_prefs(self.server.cfg, {"attachments": {"max_mb": max_mb, "max_files": max_files}})
            self._send_json(200, {"ok": True, "attachments": prefs["attachments"]})
            return

        if tab == "mailbox":
            ok_mb, resolved, msg = _test_mailbox_writable(body.get("mailbox", ""))
            if not ok_mb:
                self._send_json(400, {"ok": False, "error": msg})
                return
            _save_runtime_config(self.server.cfg, {"mailbox": resolved})
            self._send_json(200, {"ok": True, "mailbox": resolved, "message": msg})
            return

        if tab == "display":
            d = body.get("display")
            if not isinstance(d, dict):
                self._send_json(400, {"ok": False, "error": "화면 설정 형식이 올바르지 않습니다."})
                return
            prefs = save_prefs(self.server.cfg, {
                "theme": d.get("theme", "system"),
                "font_size": d.get("font_size", "medium"),
                "default_device": d.get("default_device", "desktop"),
            })
            self._send_json(200, {
                "ok": True,
                "display": {
                    "theme": prefs["theme"],
                    "font_size": prefs["font_size"],
                    "default_device": prefs["default_device"],
                },
            })
            return

        if tab == "security":
            enabled = bool(body.get("auth_enabled", True))
            if not enabled and self._is_remote_or_https():
                self._send_json(403, {"ok": False, "error": "원격 또는 HTTPS 접속에서는 로그인을 끌 수 없습니다."})
                return
            with _AUTH_LOCK:
                auth = load_auth(self.server.cfg)
                auth["auth_enabled"] = enabled
                save_auth(self.server.cfg, auth)
            self._send_json(200, {"ok": True, "auth_enabled": enabled})
            return

        self._send_json(400, {"ok": False, "error": "지원하지 않는 설정 탭입니다."})

    def _handle_avatar_upload(self) -> None:
        try:
            raw_len = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            self._send_json(400, {"ok": False, "error": "Content-Length가 올바르지 않습니다."})
            return
        if raw_len <= 0:
            self._send_json(400, {"ok": False, "error": "업로드 본문이 비어 있습니다."})
            return
        if raw_len > MAX_AVATAR_POST_BYTES:
            self._send_json(413, {"ok": False, "error": "이미지 크기는 512KB 이하여야 합니다."})
            return

        payload = self.rfile.read(raw_len)
        ctype = (self.headers.get("Content-Type") or "").strip()
        agent_id = ""
        filename = ""
        img_bytes = b""

        if ctype.lower().startswith("multipart/form-data"):
            raw_msg = (
                f"Content-Type: {ctype}\r\nMIME-Version: 1.0\r\n\r\n".encode("utf-8")
                + payload
            )
            msg = BytesParser().parsebytes(raw_msg)
            if not msg.is_multipart():
                self._send_json(400, {"ok": False, "error": "멀티파트 형식이 올바르지 않습니다."})
                return
            for part in msg.get_payload():
                disp = part.get("Content-Disposition") or ""
                name_m = re.search(r'name="([^"]+)"', disp)
                field = name_m.group(1) if name_m else ""
                if field == "agent":
                    agent_id = (part.get_payload(decode=True) or b"").decode("utf-8", errors="replace").strip().lower()
                elif field == "file":
                    fn_m = re.search(r'filename="([^"]*)"', disp)
                    filename = fn_m.group(1) if fn_m else ""
                    img_bytes = part.get_payload(decode=True) or b""
        else:
            try:
                body = json.loads(payload.decode("utf-8"))
            except Exception:
                self._send_json(400, {"ok": False, "error": "JSON 형식이 올바르지 않습니다."})
                return
            if not isinstance(body, dict):
                self._send_json(400, {"ok": False, "error": "요청 형식이 올바르지 않습니다."})
                return
            agent_id = str(body.get("agent") or "").strip().lower()
            filename = str(body.get("filename") or "").strip()
            b64 = str(body.get("data_base64") or "").strip()
            if "," in b64 and b64.lower().startswith("data:"):
                b64 = b64.split(",", 1)[1]
            try:
                img_bytes = base64.b64decode(b64, validate=True)
            except Exception:
                self._send_json(400, {"ok": False, "error": "이미지 데이터가 올바르지 않습니다."})
                return

        if not re.fullmatch(r"[a-z0-9_-]{1,32}", agent_id) or (
            agent_id != "boss" and agent_id not in participants(self.server.cfg)
        ):
            self._send_json(400, {"ok": False, "error": "올바른 대화 상대를 지정해 주세요."})
            return

        norm_ext, err = _detect_avatar_image(img_bytes, filename)
        if err or not norm_ext:
            self._send_json(400, {"ok": False, "error": err or "지원하지 않는 이미지입니다."})
            return

        saved_name = f"{agent_id}_{secrets.token_hex(8)}{norm_ext}"
        av_dir = _avatars_dir(self.server.cfg)
        target = av_dir / saved_name
        target.write_bytes(img_bytes)

        avatar_val = f"custom:{saved_name}"
        prefs = save_prefs(self.server.cfg, {"avatars": {agent_id: avatar_val}})
        self._send_json(200, {
            "ok": True,
            "agent": agent_id,
            "avatar": avatar_val,
            "url": f"/api/avatars/{saved_name}",
            "avatars": prefs.get("avatars", {}),
        })
        return

    def _handle_sound_upload(self) -> None:
        try:
            raw_len = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            self._send_json(400, {"ok": False, "error": "Content-Length가 올바르지 않습니다."})
            return
        if raw_len <= 0:
            self._send_json(400, {"ok": False, "error": "업로드 본문이 비어 있습니다."})
            return
        if raw_len > MAX_SOUND_POST_BYTES:
            self._send_json(413, {"ok": False, "error": "알림음 파일 크기는 1MB 이하여야 합니다."})
            return

        payload = self.rfile.read(raw_len)
        ctype = (self.headers.get("Content-Type") or "").strip()
        filename = ""
        snd_bytes = b""

        if ctype.lower().startswith("multipart/form-data"):
            raw_msg = (
                f"Content-Type: {ctype}\r\nMIME-Version: 1.0\r\n\r\n".encode("utf-8")
                + payload
            )
            msg = BytesParser().parsebytes(raw_msg)
            if not msg.is_multipart():
                self._send_json(400, {"ok": False, "error": "멀티파트 형식이 올바르지 않습니다."})
                return
            for part in msg.get_payload():
                disp = part.get("Content-Disposition") or ""
                name_m = re.search(r'name="([^"]+)"', disp)
                field = name_m.group(1) if name_m else ""
                if field == "file":
                    fn_m = re.search(r'filename="([^"]*)"', disp)
                    filename = fn_m.group(1) if fn_m else ""
                    snd_bytes = part.get_payload(decode=True) or b""
        else:
            try:
                body = json.loads(payload.decode("utf-8"))
            except Exception:
                self._send_json(400, {"ok": False, "error": "JSON 형식이 올바르지 않습니다."})
                return
            if not isinstance(body, dict):
                self._send_json(400, {"ok": False, "error": "요청 형식이 올바르지 않습니다."})
                return
            filename = str(body.get("filename") or "").strip()
            b64 = str(body.get("data_base64") or "").strip()
            if "," in b64 and b64.lower().startswith("data:"):
                b64 = b64.split(",", 1)[1]
            try:
                snd_bytes = base64.b64decode(b64, validate=True)
            except Exception:
                self._send_json(400, {"ok": False, "error": "오디오 데이터가 올바르지 않습니다."})
                return

        norm_ext, err, warn = _detect_sound_file(snd_bytes, filename)
        if err or not norm_ext:
            self._send_json(400, {"ok": False, "error": err or "지원하지 않는 알림음입니다."})
            return

        saved_name = f"snd_{secrets.token_hex(8)}{norm_ext}"
        s_dir = _sounds_dir(self.server.cfg)
        (s_dir / saved_name).write_bytes(snd_bytes)

        self._send_json(200, {
            "ok": True,
            "id": f"custom:{saved_name}",
            "name": saved_name,
            "url": f"/api/sounds/{saved_name}",
            "warning": warn or "",
        })
        return

    def _handle_attachment_upload(self) -> None:
        prefs = load_prefs(self.server.cfg)
        att_cfg = prefs.get("attachments") or {}
        max_mb = max(1, min(100, int(att_cfg.get("max_mb", 25))))
        max_files = max(1, min(10, int(att_cfg.get("max_files", 5))))
        max_file_bytes = max_mb * 1024 * 1024
        max_post_bytes = int(max_file_bytes * max_files * 1.4) + 65536

        try:
            raw_len = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            self._send_json(400, {"ok": False, "error": "Content-Length가 올바르지 않습니다."})
            return
        if raw_len <= 0:
            self._send_json(400, {"ok": False, "error": "업로드 본문이 비어 있습니다."})
            return
        if raw_len > max_post_bytes:
            self._send_json(413, {"ok": False, "error": f"첨부 파일 크기가 제한({max_mb}MB)을 넘었습니다."})
            return

        payload = self.rfile.read(raw_len)
        ctype = (self.headers.get("Content-Type") or "").strip()
        to_val = ""
        msg_raw = ""
        kind = "text"
        files_in: list[tuple[str, bytes]] = []

        if ctype.lower().startswith("multipart/form-data"):
            raw_msg = f"Content-Type: {ctype}\r\nMIME-Version: 1.0\r\n\r\n".encode("utf-8") + payload
            msg = BytesParser().parsebytes(raw_msg)
            if not msg.is_multipart():
                self._send_json(400, {"ok": False, "error": "멀티파트 형식이 올바르지 않습니다."})
                return
            for part in msg.get_payload():
                disp = part.get("Content-Disposition") or ""
                name_m = re.search(r'name="([^"]+)"', disp)
                field = name_m.group(1) if name_m else ""
                fn_m = re.search(r'filename="([^"]*)"', disp)
                if fn_m:
                    files_in.append((fn_m.group(1), part.get_payload(decode=True) or b""))
                elif field == "to":
                    to_val = (part.get_payload(decode=True) or b"").decode("utf-8", errors="replace").strip().lower()
                elif field == "msg":
                    msg_raw = (part.get_payload(decode=True) or b"").decode("utf-8", errors="replace")
                elif field == "kind":
                    kind = (part.get_payload(decode=True) or b"").decode("utf-8", errors="replace").strip().lower()
        else:
            try:
                body = json.loads(payload.decode("utf-8"))
            except Exception:
                self._send_json(400, {"ok": False, "error": "JSON 형식이 올바르지 않습니다."})
                return
            if not isinstance(body, dict):
                self._send_json(400, {"ok": False, "error": "요청 형식이 올바르지 않습니다."})
                return
            to_val = str(body.get("to") or "").strip().lower()
            msg_raw = str(body.get("msg") or "")
            kind = str(body.get("kind") or "text").strip().lower()
            raw_files = body.get("files")
            if isinstance(raw_files, list):
                for item in raw_files:
                    if not isinstance(item, dict):
                        continue
                    fname = str(item.get("name") or "").strip()
                    b64 = str(item.get("data_base64") or "").strip()
                    if "," in b64 and b64.lower().startswith("data:"):
                        b64 = b64.split(",", 1)[1]
                    try:
                        fbytes = base64.b64decode(b64, validate=True)
                    except Exception:
                        self._send_json(400, {"ok": False, "error": "첨부 파일 인코딩이 올바르지 않습니다."})
                        return
                    files_in.append((fname, fbytes))

        people = participants(self.server.cfg)
        valid_custom = to_val.startswith("room:") and to_val[5:] in g.load_rooms(self.server.cfg)
        if not valid_custom and to_val not in people:
            self._send_json(403, {"ok": False, "error": "허용되지 않은 수신자입니다."})
            return
        if not files_in:
            self._send_json(400, {"ok": False, "error": "첨부할 파일을 선택해 주세요."})
            return
        if len(files_in) > max_files:
            self._send_json(400, {"ok": False, "error": f"한 번에 최대 {max_files}개까지 첨부할 수 있습니다."})
            return

        allow_code = bool(att_cfg.get("allow_code", False))
        sanitized_files: list[tuple[str, bytes]] = []
        for fname, fbytes in files_in:
            safe_name = g.sanitize_attachment_filename(fname)
            if g.is_blocked_attachment(safe_name, allow_code=allow_code):
                self._send_json(400, {"ok": False, "error": f"보안상 허용되지 않는 파일 형식입니다: {safe_name}"})
                return
            if len(fbytes) > max_file_bytes:
                self._send_json(413, {"ok": False, "error": f"파일당 최대 {max_mb}MB까지 첨부할 수 있습니다: {safe_name}"})
                return
            sanitized_files.append((safe_name, fbytes))

        target = to_val
        msg_clean = msg_raw.replace("\r\n", "\n").strip()
        if len(msg_clean) > MAX_MSG_CHARS:
            self._send_json(403, {"ok": False, "error": "메시지는 2000자 이하여야 합니다."})
            return

        sent_rows = []
        day = datetime.now().strftime("%Y%m%d")
        norm_kind = "baton" if kind in g.URGENT_KINDS else "text"
        for idx, (safe_name, fbytes) in enumerate(sanitized_files):
            msg_id = g._new_id(self.server.cfg)
            rel = f"attachments/{day}/{msg_id}/{safe_name}"
            dst = g.resolve_mailbox_attachment(self.server.cfg, rel)
            if dst is None:
                self._send_json(400, {"ok": False, "error": "유효하지 않은 첨부 경로입니다."})
                return
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(fbytes)
            fhash = hashlib.sha256(fbytes).hexdigest()
            text_for_row = (msg_clean if idx == 0 and msg_clean else f"[첨부] {safe_name}")
            row = {
                "id": msg_id,
                "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "from": "user",
                "to": target,
                "msg": text_for_row,
                "file": rel,
                "fhash": fhash,
                "fsize": len(fbytes),
                "kind": norm_kind,
            }
            key = g._user_key(self.server.cfg, create=True)
            row["user_sig"] = hmac.new(key, g._canon(row), hashlib.sha256).hexdigest()
            g._append(self.server.cfg, "user", row)
            sent_rows.append(row)

        if target != "all":
            _ = sent_rows[-1]["ts"]
        self._send_json(200, {"ok": True, "count": len(sent_rows), "messages": sent_rows})
        return


def instance_id(cfg):
    return hashlib.sha256(str(Path(cfg["_state"]).resolve()).encode()).hexdigest()[:16]


def _probe_existing_chat_server(cfg, port: int) -> tuple[bool, str]:
    if not port or int(port) <= 0:
        return False, "invalid port"
    from http.client import HTTPConnection
    conn = HTTPConnection("127.0.0.1", int(port), timeout=1)
    try:
        conn.request("GET", "/api/health")
        response = conn.getresponse()
        if response.status != 200:
            return False, f"HTTP {response.status}"
        health = json.loads(response.read(1024))
        if health.get("distribution") != "2g-phone" or health.get("instance") != instance_id(cfg):
            return False, "different local service"
        return True, ""
    except (OSError, ValueError, AttributeError) as err:
        return False, str(err)
    finally:
        try:
            conn.close()
        except Exception:
            pass


def start_in_watch(cfg):
    port = int(cfg.get("chat_port", 8796))
    try:
        server = TwoGTalkServer(("127.0.0.1", port), cfg)
    except OSError as exc:
        if exc.errno != errno.EADDRINUSE and getattr(exc, "winerror", 0) not in (10013, 10048):
            raise
        same_ok, reason = _probe_existing_chat_server(cfg, port)
        if not same_ok:
            print(f"[2G Talk] Chat port already occupied; choose chat_port in config.json ({reason}).", file=sys.stderr)
        return None
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def _find_app_browser() -> str | None:
    """Edge or Chrome executable that supports --app=<url>, or None."""
    import shutil
    cands: list[Path] = []
    if os.name == "nt":
        for env in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
            base = os.environ.get(env)
            if base:
                cands.append(Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe")
                cands.append(Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe")
    for name in ("msedge", "microsoft-edge", "google-chrome", "chrome", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            cands.append(Path(found))
    for cand in cands:
        try:
            if cand.is_file():
                return str(cand)
        except OSError:
            continue
    return None


def open_chat_url(url: str, app: bool = False) -> str:
    """Open the chat page. app=True tries an Edge/Chrome app window first,
    then falls back to the default browser. Returns "app", "browser" or "none"."""
    import subprocess
    import webbrowser
    if app:
        exe = _find_app_browser()
        if exe:
            try:
                subprocess.Popen(
                    [exe, f"--app={url}"],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    close_fds=True,
                )
                return "app"
            except OSError:
                pass
    try:
        return "browser" if webbrowser.open(url) else "none"
    except Exception:
        return "none"


def _ensure_std_streams() -> None:
    # pythonw (desktop shortcut) starts with sys.stdout/sys.stderr = None; request logging would crash
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))


def _notify_user(message: str, app: bool = False) -> None:
    try:
        print(message, file=sys.stderr)
    except Exception:
        pass
    if app and os.name == "nt":
        # no console behind a desktop shortcut, so show the guidance in a message box
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, message, "CANA", 0x30)
        except Exception:
            pass


def run(cfg, port, open_browser, initial_path="/", app_window=False):
    if app_window:
        _ensure_std_streams()
    should_open = bool(open_browser or app_window)
    clean_path = initial_path if str(initial_path or "").startswith("/") else "/"
    try:
        server = TwoGTalkServer(("127.0.0.1", port), cfg)
    except OSError as exc:
        if exc.errno != errno.EADDRINUSE and getattr(exc, "winerror", 0) not in (10013, 10048):
            raise
        same_ok, reason = _probe_existing_chat_server(cfg, port)
        if same_ok:
            # reuse the chat server that is already running for this config
            url = f"http://127.0.0.1:{int(port)}{clean_path}"
            print(url, flush=True)
            if should_open:
                open_chat_url(url, app=app_window)
            return 0
        _notify_user(
            f"[2G Talk] Port {port} is already occupied ({reason}); pass --port <N> or set chat_port in config.json.",
            app=app_window,
        )
        return 1
    with server:
        url = f"http://127.0.0.1:{server.server_port}{clean_path}"
        print(url, flush=True)
        if should_open:
            open_chat_url(url, app=app_window)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0
