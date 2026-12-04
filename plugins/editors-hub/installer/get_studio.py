#!/usr/bin/env python3
"""Puts Editors.Hub on a new computer, once the studio's owner lets it in. The studio itself isn't in this plugin: it comes
from the owner's service, and only to a computer the owner approved.

    get_studio.py ask --email you@example.com --name yourname
        asks the owner for a code (it's emailed to the owner only, never to you)
    get_studio.py install --email you@example.com --code 123456
        the code the owner gave you: approves this computer, then downloads and installs the studio in ~/editors-hub
    get_studio.py update
        a studio already here gets the newest version from the owner's service now

The owner's own computers go through the same steps: the code goes to the owner's email.
"""
import argparse
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import approval  # noqa: E402  (this folder's copy, with the owner's service in approval-service.json)
import updater  # noqa: E402

DEST = Path(os.environ.get("EDITORS_HUB_HOME") or Path.home() / "editors-hub")
PY = "py" if os.name == "nt" else "python3"


def service_of(root):
    """(address, pass) for a computer the owner approved, else None."""
    record = approval._read(root / "data")
    cfg = approval.config()
    if cfg and record.get("token") and not record.get("removed"):
        return cfg["url"].rstrip("/"), record["token"]
    return None


def install(email, code):
    (DEST / "data").mkdir(parents=True, exist_ok=True)
    approval.verify_code(DEST / "data", email, code)  # the pass, kept in this computer's data/ (an update never touches it)
    service = service_of(DEST)
    if not service:
        raise approval.ApprovalError("This computer's approval couldn't be saved. Try the code again.")
    result = updater.update(DEST, force=True, service=service)
    if not (DEST / "studio.py").exists():
        raise approval.ApprovalError(f"This computer is approved, but the studio couldn't be downloaded ({result}). Run `{PY} get_studio.py update` in a while.")
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("ask")
    a.add_argument("--email", required=True)
    a.add_argument("--name", required=True)
    i = sub.add_parser("install")
    i.add_argument("--email", required=True)
    i.add_argument("--code", required=True)
    sub.add_parser("update")
    args = p.parse_args(argv)
    try:
        if args.cmd == "ask":
            approval.request_code(args.email.strip(), args.name.strip())
            print("Asked. The studio's owner got a code by email: ask them for it, then run "
                  f"`{PY} get_studio.py install --email {args.email.strip()} --code <the code>`.")
        elif args.cmd == "install":
            if (DEST / "studio.py").exists() and service_of(DEST):
                print(f"Editors.Hub is already installed and approved in {DEST}.")
                return 0
            result = install(args.email.strip(), args.code.strip())
            print(f"Editors.Hub is installed in {DEST} ({result}). Start it with `{PY} \"{DEST.as_posix()}/studio.py\" open`.")
        else:
            service = service_of(DEST)
            if not service:
                print("This computer isn't approved by the studio's owner yet: use `ask`, then `install`.")
                return 1
            print(updater.update(DEST, force=True, service=service))
    except (approval.ApprovalError, updater.UpdateError, OSError) as e:
        print(f"error: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
