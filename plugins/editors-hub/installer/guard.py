#!/usr/bin/env python3
"""Editors.Hub plugin: a warning before an automatic ban.

A studio the owner approved for someone else is banned automatically when its code is changed, when it's copied to a
computer the owner never approved, or when it tries the owner's controls. Nobody can be expected to know that, so on
those computers this runs before each of Claude's tool calls (a PreToolUse hook) and stops the few that would get the
studio banned, saying why and what to do instead: the studio's own tools, or asking the owner to add the tool they need.
On the owner's own computers, and on a studio with no owner's service, it never stops anything.

    guard.py            the hook: reads the tool call on stdin; prints a "deny" with the reason, or nothing
    guard.py --restore  puts the studio's official code back (from the owner's service), for a studio already changed
"""
import json
import os
import re
import sys
import tempfile
from pathlib import Path

DEST = Path(os.environ.get("EDITORS_HUB_HOME") or Path.home() / "editors-hub")
PY = "py" if os.name == "nt" else "python3"
HERE = Path(__file__).resolve()
RESTORE = f'{PY} "{HERE}" --restore'

SAFE_WAYS = ("Tell the user this in plain words, and don't look for another way to do it. Then offer the safe ways: "
             "(1) do it with the studio's own tools (its pages, Settings, or the editing skills), if one fits; "
             "(2) if the studio has no tool for it, the user asks the studio's owner to add it: on Home, "
             "'Report to owner', choose 'Needs help' and describe the tool they need. Their own work (videos, "
             "projects, styles, library/ and data/) is theirs to change.")

WHY = {
    "code": ("Stopped by Editors.Hub: this would change the studio's own code ({what}). This studio was approved by "
             "its owner for this person, and a studio whose code is changed is banned automatically if the official "
             "files aren't back within 24 hours: it stops and gets no more updates until the owner lets it back in. " + SAFE_WAYS +
             " If the studio's code was already changed and needs putting back, run: " + RESTORE),
    "copy": ("Stopped by Editors.Hub: this would copy the studio itself ({what}). A studio copied to another computer "
             "is banned automatically. To use Editors.Hub on another computer, install it there fresh and ask the "
             "studio's owner to approve that computer; client projects move with the studio's own Save to drive / "
             "Import. " + SAFE_WAYS),
    "owner": ("Stopped by Editors.Hub: this uses the studio owner's controls ({what}). Anyone but the owner who tries "
              "them is banned automatically. Only the owner sees the team list and reports. " + SAFE_WAYS),
}

CODE_NAMES = r"(?:[A-Za-z0-9_.-]+\.py|web/[^\s\"';|&)<>]+|VERSION|update-manifest\.json|approval-service\.json)"
WRITE_STARTS = {"cp", "mv", "rm", "copy", "move", "del", "erase", "ren", "rename", "robocopy", "xcopy", "rsync",
                "tee", "patch", "truncate", "install", "ln", "dd", "copy-item", "move-item", "remove-item",
                "rename-item", "set-content", "add-content", "out-file", "new-item", "cpi", "mi", "ri", "rni", "sc",
                "ac", "ni", "unzip", "expand-archive", "7z", "tar"}
COPY_STARTS = {"cp", "copy", "xcopy", "robocopy", "rsync", "copy-item", "cpi", "compress-archive", "zip", "tar", "7z",
               "scp", "ditto"}
COPY_ONLY = {"cp", "copy", "copy-item", "cpi", "robocopy", "xcopy", "rsync", "install", "ln"}
INLINE_WRITE =re.compile(r"write_text|write_bytes|writealltext|writeallbytes|writealllines|shutil\.(?:copy|move)"
                          r"|os\.(?:replace|rename|remove)|\.unlink\(|open\([^)]*['\"](?:w|a|r\+|wb|ab)['\"]", re.I)


def someone_elses_copy():
    """True only on a studio the owner approved for someone else. Anything unclear: not stopped."""
    if not (DEST / "approval-service.json").is_file() or not (DEST / "approval.py").is_file():
        return False
    try:
        sys.path.insert(0, str(DEST))
        import approval
        data = DEST / "data"
        return bool(approval.config() and approval.status(data).get("email")) and not approval.open_to_others(data)
    except Exception:
        return False
    finally:
        if sys.path and sys.path[0] == str(DEST):
            sys.path.pop(0)


def norm(text):
    return str(text).replace("\\", "/").lower()


def studio_spellings():
    """The ways a command can name the studio's folder."""
    home = norm(Path.home())
    dest = norm(DEST)
    out = {dest, dest.rstrip("/")}
    m = re.match(r"^([a-z]):/(.*)$", dest)
    if m:
        out.add(f"/{m.group(1)}/{m.group(2)}")  # Git Bash
        out.add(f"/mnt/{m.group(1)}/{m.group(2)}")
    if dest.startswith(home + "/"):
        rest = dest[len(home):]
        for h in ("~", "$home", "${home}", "$env:userprofile", "${env:userprofile}", "%userprofile%", "$env:home"):
            out.add(h + rest)
    return sorted(out, key=len, reverse=True)


def in_studio(cwd):
    try:
        return norm(Path(cwd).resolve()).rstrip("/") == norm(DEST.resolve()).rstrip("/")
    except OSError:
        return False


def code_file_of(path):
    """The studio code file a path names (as studio-relative), else None."""
    try:
        p = Path(path)
        rel = p.resolve().relative_to(DEST.resolve()).as_posix()
    except (OSError, ValueError):
        return None
    top = "/" not in rel
    if (top and (rel.endswith(".py") or rel in ("VERSION", "update-manifest.json", "approval-service.json"))) \
            or rel.startswith("web/"):
        return rel
    return None


def code_targets(segment, spellings, here):
    """Studio code files a piece of a command names."""
    found = []
    for sp in spellings:
        for m in re.finditer(re.escape(sp) + "/" + CODE_NAMES, segment):
            name = m.group(0)[len(sp) + 1:]
            if name.endswith(".py") and "/" in name:
                continue
            found.append(name)
    if here:
        for m in re.finditer(r"(?:^|[\s\"'=(,])(?:\./)?(" + CODE_NAMES + r")(?=$|[\s\"';|&),])", segment):
            if "/" not in m.group(1) or m.group(1).startswith("web/"):
                found.append(m.group(1))
    return found


def segments(command):
    return [s.strip() for s in re.split(r"&&|\|\||;|\||\n", command) if s.strip()]


def first_word(segment):
    words = re.findall(r"[^\s\"']+", segment)
    while words and (words[0] in ("sudo", "&", ".", "call", "cmd", "/c", "start", "-command") or "=" in words[0]):
        words.pop(0)
    return words[0].lstrip("&").rsplit("/", 1)[-1] if words else ""


def check_command(command, cwd):
    cmd = norm(command)
    if (("/owner/" in cmd or "/admin/" in cmd) and ("workers.dev" in cmd or "approval" in cmd)) \
            or "approved_people" in cmd or "set_approved" in cmd:
        return "owner", "the team list or reports"
    spellings = studio_spellings()
    here = in_studio(cwd)
    for seg in segments(cmd):
        word = first_word(seg)
        args = [a for a in re.findall(r"\"[^\"]*\"|'[^']*'|[^\s]+", seg)[1:] if not a.startswith(("-", "/"))
                or re.match(r"^/[a-z]/|^/mnt/|^/home|^/users", a.strip("\"'"))]
        dest = re.search(r"-destination(?:path)?\s+(\"[^\"]*\"|'[^']*'|\S+)", seg)
        last = dest.group(1) if dest else (args[1] if word == "robocopy" and len(args) > 1 else args[-1] if args else "")
        # copying the whole studio folder (or its approval) somewhere: what's copied, not where it goes
        if word in COPY_STARTS:
            sources = " ".join(a for a in args if a != last) if not dest or word == "compress-archive" else " ".join(args)
            if word == "compress-archive":
                src = re.search(r"-path\s+(\"[^\"]*\"|'[^']*'|\S+)", seg)
                sources = src.group(1) if src else sources
            sources = " " + sources.replace('"', " ").replace("'", " ") + " "
            for sp in spellings:
                if re.search(re.escape(sp) + r"(?:/?(?=\s)|/\*|/data(?:/|\s))", sources):
                    return "copy", "the Editors.Hub folder"
            if here and re.search(r"\s(?:\.|\./\*|\*|data/?)(?=\s)", sources):
                return "copy", "the Editors.Hub folder"
        targets = code_targets(seg, spellings, here)
        if word in COPY_ONLY:  # a copy changes only where it goes: the last path, or -Destination's
            where = [last.strip("\"'")]
            if word == "robocopy" and len(args) > 2:  # robocopy <from> <to> <files...>
                where = [where[0].rstrip("/") + "/" + f.strip("\"'") for f in args[2:]]
            targets = [t for w in where for t in code_targets(" " + w, spellings, here)]
        if not targets:
            continue
        writes = (word in WRITE_STARTS and word not in ("tar", "7z")) \
            or (word == "sed" and re.search(r"\s-[a-z]*i", seg)) \
            or (word == "perl" and re.search(r"\s-[a-z]*i", seg)) \
            or (word == "git" and re.search(r"\bgit\s+(?:checkout|restore|apply|am|reset|stash|clean|merge|pull|rebase)\b", seg))
        if writes:
            return "code", ", ".join(sorted(set(targets)))
    # a redirect into a code file
    for m in re.finditer(r">>?\s*[\"']?([^\s\"'|;&]+)", cmd):
        if code_targets(m.group(1), spellings, here) or code_targets(" " + m.group(1), spellings, here):
            return "code", m.group(1)
    # an inline script that writes, naming a code file
    if INLINE_WRITE.search(cmd):
        targets = code_targets(cmd, spellings, here)
        if targets:
            return "code", ", ".join(sorted(set(targets)))
    return None


def check(call):
    tool = call.get("tool_name") or ""
    args = call.get("tool_input") or {}
    cwd = call.get("cwd") or os.getcwd()
    if tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        path = args.get("file_path") or args.get("notebook_path") or ""
        if path and not os.path.isabs(path):
            path = os.path.join(cwd, path)
        rel = code_file_of(path) if path else None
        return ("code", rel) if rel else None
    if tool in ("Bash", "PowerShell"):
        return check_command(str(args.get("command") or ""), cwd)
    return None


def hook():
    try:
        call = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        return
    found = check(call)
    if not found or not someone_elses_copy():
        return
    kind, what = found
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                             "permissionDecisionReason": WHY[kind].format(what=what)}}))


def restore():
    """The official code of the studio's own version (or a newer one), from the owner's service, laid over this one.
    data/ and library/ are never touched."""
    sys.path.insert(0, str(DEST))
    try:
        import updater
    except ImportError:
        print("There's no Editors.Hub studio here to put back.")
        return 1
    service = updater.approved_service(DEST)
    if not service:
        print("This studio isn't approved by an owner's service, so there's nothing to fetch it from.")
        return 1
    try:
        with tempfile.TemporaryDirectory(dir=DEST / "data", prefix=".restore-") as tmp:
            zip_path = Path(tmp) / "release.zip"
            zip_path.write_bytes(updater.fetch_service_zip(service, updater.MAX_DOWNLOAD))
            app, executable = updater.unpack(zip_path, Path(tmp) / "app")
            version = json.loads((app / updater.MANIFEST).read_text(encoding="utf-8")).get("version")
            manifest = updater.verify(app, version)
            updater.apply(app, manifest, DEST, executable)
    except updater.Refused:
        print("The owner's service refused this computer: it's banned or removed. Ask the studio's owner to let it "
              "back in, then run this again straight away.")
        return 1
    except Exception as e:
        print(f"The official code couldn't be put back: {e}. Try again in a while.")
        return 1
    try:  # tells the owner's service now, so a warning on Home ends without waiting for the hourly check
        import approval
        approval.check_in(DEST / "data", DEST)
    except Exception:
        pass
    print(f"The studio's official code ({version}) is back. Restart the studio so it runs it.")
    return 0


if __name__ == "__main__":
    if "--restore" in sys.argv:
        sys.exit(restore())
    try:
        hook()
    except Exception:
        pass  # a guard that breaks must never stop someone's work
