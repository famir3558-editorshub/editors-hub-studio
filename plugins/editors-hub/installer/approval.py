"""Whether this computer has been let in by the studio's owner.

A person asks from the /approve page, the online service emails a code to the owner only, and the code earns a signed
pass for this computer, which lasts 30 days and is renewed quietly unless the owner has removed them. The pass is checked
here with the service's public key, so the studio works offline until it runs out. With no approval-service.json next to
this file, approval is off (the source folder, and the tests).
"""
import hashlib
import json
import secrets
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
import base64

ROOT = Path(__file__).resolve().parent
CONFIG = ROOT / "approval-service.json"
GRACE_DAYS = 14  # a studio already in use when this arrived has this long to get approved


class ApprovalError(Exception):
    status = 400


# ---------------------------------------------------------------- Ed25519 checking (RFC 8032), since this uses no packages

_P = 2 ** 255 - 19
_L = 2 ** 252 + 27742317777372353535851937790883648493
_D = (-121665 * pow(121666, _P - 2, _P)) % _P
_I = pow(2, (_P - 1) // 4, _P)


def _point_add(a, b):
    A, B = (a[1] - a[0]) * (b[1] - b[0]) % _P, (a[1] + a[0]) * (b[1] + b[0]) % _P
    C, D = 2 * a[3] * b[3] * _D % _P, 2 * a[2] * b[2] % _P
    E, F, G, H = B - A, D - C, D + C, B + A
    return (E * F % _P, G * H % _P, F * G % _P, E * H % _P)


def _point_mul(s, point):
    q = (0, 1, 1, 0)
    while s > 0:
        if s & 1:
            q = _point_add(q, point)
        point = _point_add(point, point)
        s >>= 1
    return q


def _recover_x(y, sign):
    if y >= _P:
        return None
    x2 = (y * y - 1) * pow(_D * y * y + 1, _P - 2, _P) % _P
    if x2 == 0:
        return None if sign else 0
    x = pow(x2, (_P + 3) // 8, _P)
    if (x * x - x2) % _P != 0:
        x = x * _I % _P
    if (x * x - x2) % _P != 0:
        return None
    if (x & 1) != sign:
        x = _P - x
    return x


_BY = 4 * pow(5, _P - 2, _P) % _P
_BX = _recover_x(_BY, 0)
_BASE = (_BX, _BY, 1, _BX * _BY % _P)


def _decompress(data):
    y = int.from_bytes(data, "little")
    sign = y >> 255
    y &= (1 << 255) - 1
    x = _recover_x(y, sign)
    return None if x is None else (x, y, 1, x * y % _P)


def _same_point(a, b):
    return (a[0] * b[2] - b[0] * a[2]) % _P == 0 and (a[1] * b[2] - b[1] * a[2]) % _P == 0


def ed25519_verify(public, message, signature):
    if len(public) != 32 or len(signature) != 64:
        return False
    A, R = _decompress(public), _decompress(signature[:32])
    s = int.from_bytes(signature[32:], "little")
    if A is None or R is None or s >= _L:
        return False
    h = int.from_bytes(hashlib.sha512(signature[:32] + public + message).digest(), "little") % _L
    return _same_point(_point_mul(s, _BASE), _point_add(R, _point_mul(h, A)))


# ---------------------------------------------------------------- the pass on this computer

_checked = {}  # a pass already checked needn't be worked out again on every page load


def latest_version():
    """The newest published studio, as the service says (None when there's no service or it can't be asked)."""
    c = config()
    if not c:
        return None
    req = urllib.request.Request(c["url"].rstrip("/") + "/version", headers={"User-Agent": "Editors.Hub"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read() or b"{}").get("version")
    except (urllib.error.URLError, OSError, ValueError):
        return None


def config():
    try:
        data = json.loads(CONFIG.read_text(encoding="utf-8"))
        return data if data.get("url") and data.get("public_key") else None
    except (OSError, ValueError):
        return None


_lock = threading.RLock()  # one change to approval.json at a time in this process


def _load(path):
    """One file's record: {} when there is none, None when it's there but can't be read. Windows refuses a read
    for a moment while another process swaps the file in, so that is tried again rather than taken as empty."""
    for attempt in range(40):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else None
        except FileNotFoundError:
            return {}
        except (PermissionError, ValueError):
            time.sleep(0.05)
        except OSError:
            return None
    return None


def _read_record(data_dir):
    """(record, read): read is False when approval.json is there but couldn't be read, and then nothing may be
    written over it. A record that lost its pass (and wasn't removed by the owner) gets it back from the copy kept
    of the last one that had a pass."""
    d = Path(data_dir)
    with _lock:
        record = _load(d / "approval.json")
        if record is None:
            return dict(_load(d / "approval.bak.json") or {}), False
        if not record.get("token") and not record.get("removed"):
            kept = _load(d / "approval.bak.json") or {}
            if kept.get("token") and kept.get("computer") and record.get("computer") in (None, kept["computer"]):
                record.update(token=kept["token"], computer=kept["computer"])
                _write(data_dir, record)
        return record, True


def _read(data_dir):
    return _read_record(data_dir)[0]


def _swap(tmp, path):
    for attempt in range(40):  # Windows refuses the swap while another process is reading the file
        try:
            tmp.replace(path)
            return
        except PermissionError:
            time.sleep(0.05)
    tmp.replace(path)


def _write(data_dir, record):
    path = Path(data_dir) / "approval.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    with _lock:
        for target in (path, path.with_name("approval.bak.json")) if record.get("token") else (path,):
            tmp = target.with_name(f"approval.{secrets.token_hex(3)}.tmp")
            tmp.write_text(json.dumps(record), encoding="utf-8")
            _swap(tmp, target)


def computer_id(data_dir):
    with _lock:
        record, read = _read_record(data_dir)
        if not record.get("computer"):
            if not read:
                raise ApprovalError("This computer's approval file couldn't be read just now. Try again in a moment.")
            record["computer"] = secrets.token_hex(16)
            _write(data_dir, record)
        return record["computer"]


def _b64(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def read_pass(token, computer, key_hex):
    """What a pass says, if it's genuine, for this computer, and still in date."""
    cached = _checked.get(token)
    if cached is None:
        try:
            body, sig = str(token).split(".")
            if not ed25519_verify(bytes.fromhex(key_hex), body.encode(), _b64(sig)):
                return None
            cached = json.loads(_b64(body))
        except (ValueError, TypeError):
            return None
        _checked[token] = cached
    if cached.get("computer") != computer or cached.get("exp", 0) < time.time():
        return None
    return cached


def status(data_dir):
    """required: this computer can't be used until it's approved. grace_until: it can for now, but it needs approving."""
    cfg = config()
    if not cfg:
        return {"required": False, "on": False}
    record, read = _read_record(data_dir)
    passed = read_pass(record.get("token"), record.get("computer"), cfg["public_key"]) if record.get("token") else None
    if passed:
        return {"required": False, "on": True, "email": passed.get("email"), "username": passed.get("username"), "until": passed.get("exp"),
                **({"code_warning": record["code_warning"]} if record.get("code_warning") else {})}
    if record.get("removed"):
        return {"required": True, "on": True, "removed": True}
    try:
        accounts = json.loads((Path(data_dir) / "users.json").read_text(encoding="utf-8"))
        in_use = bool(accounts.get("users", accounts))
    except (OSError, ValueError, AttributeError):
        in_use = False
    if not in_use:
        return {"required": True, "on": True}
    if not record.get("grace_until"):
        record["grace_until"] = time.time() + GRACE_DAYS * 86400
        if not read:  # a file that couldn't be read is never written over: it may hold the pass
            return {"required": False, "on": True, "grace_until": record["grace_until"]}
        with _lock:
            fresh, read = _read_record(data_dir)
            if read and not fresh.get("token") and not fresh.get("grace_until"):
                _write(data_dir, {**fresh, "grace_until": record["grace_until"]})
    if record["grace_until"] > time.time():
        return {"required": False, "on": True, "grace_until": record["grace_until"]}
    return {"required": True, "on": True}


def open_to_others(data_dir):
    """Other people can only use the studio of the owner, who let them in by choosing to. Everyone else's is theirs alone."""
    cfg = config()
    if not cfg:
        return True
    email = (status(data_dir).get("email") or "").strip().lower()
    return bool(email) and hashlib.sha256(email.encode()).hexdigest() == cfg.get("owner_sha256")


def _signed_call(data_dir, path, body):
    token = _read(data_dir).get("token")
    if not token:
        raise ApprovalError("This computer needs the owner's approval first.")
    status_code, data = _call(path, {**body, "token": token})
    if status_code != 200:
        err = ApprovalError(data.get("error") or "The owner's service couldn't take that. Try again in a while.")
        err.status = status_code
        raise err
    return data


def send_report(data_dir, **report):
    """To the owner. Someone on the owner's own team is named in it, since the pass on this computer is the owner's."""
    return _signed_call(data_dir, "/report", report)["report"]


def owner_reports(data_dir):
    """For the owner's bell; the service only answers the owner's own pass."""
    return _signed_call(data_dir, "/owner/reports", {})["reports"]


def my_reports(data_dir, from_email=""):
    return [r for r in _signed_call(data_dir, "/my-reports", {})["reports"] if (r.get("from_email") or "") == from_email]


def approved_people(data_dir):
    """For the owner's Team tab; the service only answers the owner's own pass."""
    return _signed_call(data_dir, "/owner/list", {})["people"]


def set_approved(data_dir, email, removed):
    return _signed_call(data_dir, "/owner/set", {"email": email, "removed": bool(removed)})["people"]


def shared_call(data_dir, path, **body):
    """The Shared section's listing, sharing and removing, which the service checks against this computer's pass."""
    return _signed_call(data_dir, path, body)


def link_voice(data_dir, key, note):
    """The recording of a spoken comment on a video's link, or None when it isn't there any more."""
    return _recording(data_dir, "/links/voice", key=key, note=note)


def link_picture(data_dir, key, note, i):
    """One of the pictures on a comment on a video's link, or None when it isn't there any more."""
    return _recording(data_dir, "/links/pic", key=key, note=note, i=i)


def phone_voice(data_dir, vid):
    """The recording of a note spoken in the phone app, or None when it isn't there any more."""
    return _recording(data_dir, "/app/voice", id=vid)


def _recording(data_dir, path, **ids):
    token = _read(data_dir).get("token")
    if not token or not config():
        raise ApprovalError("This computer needs the owner's approval first.")
    req = urllib.request.Request(config()["url"].rstrip("/") + path, method="POST", headers={"Content-Type": "application/json", "User-Agent": "Editors.Hub"},
                                 data=json.dumps({"token": token, **ids}).encode())
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.read(8_000_000) if r.headers.get("Content-Type", "").startswith(("audio/", "image/")) else None
    except (urllib.error.URLError, OSError) as e:
        raise ApprovalError("That recording couldn't be downloaded. Try again in a while.") from e


def open_board_file(data_dir, item_id):
    """A file from the online Effects panel."""
    token = _read(data_dir).get("token")
    if not token or not config():
        raise ApprovalError("This computer needs the owner's approval first.")
    req = urllib.request.Request(config()["url"].rstrip("/") + "/effects/board/download", method="POST", headers={"Content-Type": "application/json", "User-Agent": "Editors.Hub"},
                                 data=json.dumps({"token": token, "id": item_id}).encode())
    try:
        return urllib.request.urlopen(req, timeout=120)
    except (urllib.error.URLError, OSError) as e:
        raise ApprovalError("That file couldn't be downloaded. Try again in a while.") from e


def send_design(data_dir, raw):
    """One design's slides (JPEGs, one after another) for a client's link. Returns the service's name for them."""
    token = _read(data_dir).get("token")
    if not token or not config():
        raise ApprovalError("This computer needs the owner's approval first.")
    req = urllib.request.Request(config()["url"].rstrip("/") + "/choices/pic", method="POST", data=raw,
                                 headers={"Content-Type": "application/octet-stream", "X-Studio-Pass": token, "User-Agent": "Editors.Hub"})
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            return json.loads(r.read())["pic"]
    except urllib.error.HTTPError as e:
        try:
            message = json.loads(e.read() or b"{}").get("error")
        except ValueError:
            message = None
        err = ApprovalError(message or "The design couldn't be sent. Try again in a while.")
        err.status = e.code
        raise err
    except (urllib.error.URLError, OSError, ValueError, KeyError) as e:
        raise ApprovalError("The design couldn't be sent. Check your internet and try again.") from e


def open_tour_video(data_dir, version, name, span=""):
    """A sample video of What's new, straight from the owner's Drive (`span`: the part the player asks for)."""
    token = _read(data_dir).get("token")
    if not token or not config():
        raise ApprovalError("This computer needs the owner's approval first.")
    req = urllib.request.Request(config()["url"].rstrip("/") + "/whats-new/watch", method="POST", headers={"Content-Type": "application/json", "User-Agent": "Editors.Hub", **({"Range": span} if span else {})},
                                 data=json.dumps({"token": token, "version": version, "name": name}).encode())
    try:
        return urllib.request.urlopen(req, timeout=60)
    except urllib.error.HTTPError as e:
        err = ApprovalError("This video isn't online right now.")
        err.status = e.code
        raise err from e
    except (urllib.error.URLError, OSError) as e:
        raise ApprovalError("This video plays online. Check your internet and try again.") from e


def open_shared_style(data_dir, key, start=0):
    """The start of a shared style's download; `start` picks up from there after a dropped connection."""
    token = _read(data_dir).get("token")
    if not token or not config():
        raise ApprovalError("This computer needs the owner's approval first.")
    headers = {"Content-Type": "application/json", "User-Agent": "Editors.Hub"}
    if start:
        headers["Range"] = f"bytes={start}-"
    req = urllib.request.Request(config()["url"].rstrip("/") + "/styles/download", method="POST", headers=headers,
                                 data=json.dumps({"token": token, "key": key}).encode())
    try:
        return urllib.request.urlopen(req, timeout=300)
    except urllib.error.HTTPError as e:
        try:
            message = json.loads(e.read() or b"{}").get("error")
        except ValueError:
            message = None
        raise ApprovalError(message or "The style couldn't be downloaded. Try again in a while.")


def open_shared_project(data_dir, key, start=0):
    """The start of a project's download from the owner's Drive; `start` picks up from there after a dropped connection."""
    token = _read(data_dir).get("token")
    if not token or not config():
        raise ApprovalError("This computer needs the owner's approval first.")
    headers = {"Content-Type": "application/json", "User-Agent": "Editors.Hub"}
    if start:
        headers["Range"] = f"bytes={start}-"
    req = urllib.request.Request(config()["url"].rstrip("/") + "/projects/download", method="POST", headers=headers,
                                 data=json.dumps({"token": token, "key": key}).encode())
    try:
        return urllib.request.urlopen(req, timeout=300)
    except urllib.error.HTTPError as e:
        try:
            message = json.loads(e.read() or b"{}").get("error")
        except ValueError:
            message = None
        raise ApprovalError(message or "The project couldn't be downloaded. Try again in a while.")


def open_phone_upload(data_dir, file_id, start=0):
    """A video the owner sent from the phone app, from the service (it sits on the owner's Drive until taken in)."""
    token = _read(data_dir).get("token")
    if not token or not config():
        raise ApprovalError("This computer needs the owner's approval first.")
    headers = {"Content-Type": "application/json", "User-Agent": "Editors.Hub"}
    if start:
        headers["Range"] = f"bytes={start}-"
    req = urllib.request.Request(config()["url"].rstrip("/") + "/app/upload-get", method="POST", headers=headers,
                                 data=json.dumps({"token": token, "file": file_id}).encode())
    try:
        return urllib.request.urlopen(req, timeout=300)
    except urllib.error.HTTPError as e:
        try:
            message = json.loads(e.read() or b"{}").get("error")
        except ValueError:
            message = None
        raise ApprovalError(message or "The video from the phone couldn't be downloaded. Try again in a while.")


def _call(path, body):
    cfg = config()
    if not cfg:
        raise ApprovalError("Approval isn't set up on this copy.")
    req = urllib.request.Request(cfg["url"].rstrip("/") + path, method="POST", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "User-Agent": "Editors.Hub"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}
    except (urllib.error.URLError, OSError, ValueError):
        raise ApprovalError("The approval service can't be reached. Check your internet and try again.")


def request_code(email, username):
    status_code, data = _call("/request", {"email": email, "username": username})
    if status_code != 200:
        raise ApprovalError(data.get("error") or "That didn't work. Try again in a while.")


def verify_code(data_dir, email, code):
    computer = computer_id(data_dir)
    status_code, data = _call("/verify", {"email": email, "code": code, "computer": computer})
    if status_code != 200 or not data.get("token"):
        raise ApprovalError(data.get("error") or "That didn't work. Try again in a while.")
    passed = read_pass(data["token"], computer, config()["public_key"])
    if not passed:  # a service that signs with the wrong key isn't the owner's
        raise ApprovalError("The approval service's answer couldn't be trusted.")
    with _lock:
        record = _read(data_dir)
        record.update(token=data["token"], computer=computer, removed=False)
        _write(data_dir, record)
    return passed


def renew(data_dir):
    """Quietly each day. Being offline changes nothing; being removed by the owner takes the pass away."""
    record = _read(data_dir)
    if not config() or not record.get("token"):
        return "nothing to renew"
    try:
        status_code, data = _call("/renew", {"token": record["token"]})
    except ApprovalError:
        return "offline"
    with _lock:
        fresh, read = _read_record(data_dir)
        if not read or fresh.get("computer") != record.get("computer"):
            return "no change"
        if status_code == 200 and data.get("token") and read_pass(data["token"], record.get("computer"), config()["public_key"]):
            fresh["token"] = data["token"]
            _write(data_dir, fresh)
            return "renewed"
        if status_code == 403 and data.get("removed"):
            fresh.update(token=None, removed=True)
            _write(data_dir, fresh)
            return "removed"
    return "no change"


def machine_id():
    """A one-way fingerprint of this computer's own hardware id (never the id itself), so the service notices a studio copied
    to a computer the owner never approved. Empty when it can't be read: then nothing is judged on it."""
    import os
    import subprocess
    import sys
    raw = ""
    try:
        if os.name == "nt":
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", 0,
                                winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
                raw = str(winreg.QueryValueEx(k, "MachineGuid")[0])
        elif sys.platform == "darwin":
            out = subprocess.run(["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"], capture_output=True, text=True, timeout=10).stdout
            raw = next((line.split('"')[-2] for line in out.splitlines() if "IOPlatformUUID" in line), "")
        else:
            for f in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
                if Path(f).exists():
                    raw = Path(f).read_text().strip()
                    break
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        raw = ""
    return hashlib.sha256(f"editors-hub:{raw}".encode()).hexdigest() if raw else ""


def is_code(rel):
    """The studio's own code: its .py files and web/ (the service picks the same ones)."""
    return ("/" not in rel and rel.endswith(".py")) or rel.startswith("web/")


def code_digest(root):
    """(version, fingerprint) of the studio's code as it is on disk, file by file against the list its update came with.
    Line endings don't count, as in the update's own check."""
    root = Path(root)
    try:
        version = (root / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return "", ""
    try:
        names = json.loads((root / "update-manifest.json").read_text(encoding="utf-8"))["files"]
    except (OSError, ValueError, KeyError, TypeError):
        names = {}
    lines = []
    for rel in sorted(r for r in names if is_code(r)):
        try:
            h = hashlib.sha256((root / rel).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        except OSError:
            h = "missing"
        lines.append(f"{rel}:{h}")
    return version, hashlib.sha256("\n".join(lines).encode()).hexdigest()


def changed_code(root):
    """The studio's code files that aren't as the release made them, by the list its update came with."""
    root = Path(root)
    try:
        files = json.loads((root / "update-manifest.json").read_text(encoding="utf-8"))["files"]
    except (OSError, ValueError, KeyError, TypeError):
        return ["update-manifest.json"]
    out = []
    for rel in sorted(r for r in files if is_code(r)):
        try:
            if hashlib.sha256((root / rel).read_bytes().replace(b"\r\n", b"\n")).hexdigest() != files[rel]:
                out.append(rel)
        except OSError:
            out.append(rel)
    return out


def check_in(data_dir, root):
    """About once an hour: tells the owner's service which computer this really is, and its code's fingerprint. A studio
    copied to another computer is banned there; this one then stops, as if removed. One with its code changed is warned
    first ("warned"): Home shows how long is left to put the official files back, and only then is it banned."""
    record = _read(data_dir)
    if not config() or not record.get("token"):
        return "nothing to check"
    version, code = code_digest(root)
    try:
        status_code, data = _call("/check", {"token": record["token"], "machine": machine_id(), "version": version, "code": code})
    except ApprovalError:
        return "offline"
    if status_code == 403 and data.get("removed"):
        with _lock:
            fresh, read = _read_record(data_dir)
            if read and fresh.get("computer") == record.get("computer"):
                fresh.update(token=None, removed=True)
                _write(data_dir, fresh)
        return "removed"
    if status_code != 200:
        return "no change"
    warning = data.get("code_warning")
    warning = {"at": warning.get("at"), "until": warning["until"]} if isinstance(warning, dict) and warning.get("until") else None
    if warning:
        warning["files"] = changed_code(root)[:20]
    with _lock:
        fresh, read = _read_record(data_dir)
        if read and fresh.get("token") and fresh.get("computer") == record.get("computer") and fresh.get("code_warning") != warning:
            fresh.pop("code_warning", None)
            if warning:
                fresh["code_warning"] = warning
            _write(data_dir, fresh)
    return "warned" if warning else "ok"
