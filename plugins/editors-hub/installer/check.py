#!/usr/bin/env python3
"""Editors.Hub is its own app now. When a Claude session starts, this says so once a day. On a computer that has the studio,
the studio itself says how far its app is and gets it ready; installing it needs the person's yes. Inside the Editors.Hub app
it's silent."""
import os
import sys
import time
from pathlib import Path

STUDIO = Path(os.environ.get("EDITORS_HUB_HOME") or Path.home() / "editors-hub")


def owners_own():
    """The studio of Editors.Hub's owner goes on as it was."""
    if not (STUDIO / "studio.py").is_file():
        return False
    sys.path.insert(0, str(STUDIO))
    try:
        import approval
        return approval.open_to_others(STUDIO / "data")
    except Exception:
        return False
    finally:
        sys.path.remove(str(STUDIO))


def from_the_studio():
    """The studio's own words for it, when one is here that has them."""
    sys.path.insert(0, str(STUDIO))
    try:
        import ownapp
        return ownapp.for_claude(STUDIO)
    except Exception:
        return ""
    finally:
        sys.path.remove(str(STUDIO))


def main():
    loud = "--say" in sys.argv
    if os.environ.get("CLAUDE_CODE_ENTRYPOINT") == "sdk-cli" or owners_own():
        return
    studio = from_the_studio() if (STUDIO / "ownapp.py").is_file() else ""
    said = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / ".editors-hub-app-said"
    try:
        if not loud and time.time() - said.stat().st_mtime < 24 * 3600:
            return
    except OSError:
        pass
    print(studio or "Editors.Hub is its own app now, for Windows and Mac, and open to people with an invitation. It isn't used from here any more. "
          "Whoever invited you has the app for you. " + ("Your clients, styles and videos on this computer stay and show up in the app. " if (STUDIO / "studio.py").is_file() else "")
          + "This plugin can be removed.")
    try:
        said.touch()
    except OSError:
        pass


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass  # a session start must never fail over this
