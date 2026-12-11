---
name: editors-hub-setup
description: Installs, opens and updates Editors.Hub, the owner's own video studio (Home, review pages, sign-in, setup) on this computer. Use when the user has just installed the editors-hub plugin, says "set up Editors.Hub", "install my studio", "open Editors.Hub", "open Home", "update Editors.Hub", or when a session-start note says Editors.Hub was installed or updated. For editing videos in the studio, use the editors-hub skill.
---

# Editors.Hub setup

The studio lives in `~/editors-hub` (Windows: `C:\Users\<you>\editors-hub`) and updates itself from the studio
owner's service, never touching that computer's accounts, settings, videos or keys.

1. Make sure the app is in place:
   `python3 "${CLAUDE_PLUGIN_ROOT}/installer/check.py" --install` (Windows: `py` instead of `python3`).
   If it says Editors.Hub isn't on this computer yet, this plugin is only the installer: the studio comes from its
   owner, to computers they let in.
   - Open the sign-up page: `python3 "${CLAUDE_PLUGIN_ROOT}/installer/get_studio.py" page`. It prints the page's
     address: open it in the Claude app's built-in browser beside the chat (never the system browser), and tell the
     user in one line: "Type your email and a username on the page and press Send code. The studio's owner gets the
     code: ask them for it, then type it on the same page." Don't ask for the email or the code in the chat.
   - The page does the rest: the code goes only to the owner, a wrong or old code is explained there, a new code can
     be asked for after 30 seconds, and the right code installs the studio, starts it and opens its own "Set up your
     studio" page in the same tab. When the user says it's done, carry on from step 3.
   - Only if the built-in browser can't open the page, do it in the chat instead: ask the user for their email and a
     username, run `python3 "${CLAUDE_PLUGIN_ROOT}/installer/get_studio.py" ask --email <email> --name <username>`
     (the code goes to the studio's owner by email, never to the person asking: tell the user to get it from the
     owner), then with the code the user gives you,
     `python3 "${CLAUDE_PLUGIN_ROOT}/installer/get_studio.py" install --email <email> --code <code>`. A wrong or old
     code: say so, and ask the user to get a new one from the owner.
   - Never guess, look up or make up a code: only the owner hands them out.
2. Start Home and get its address (after the sign-up page, Home is already open): `python3 ~/editors-hub/studio.py open`. Open that address in the Claude app's
   built-in browser beside the chat, never the system browser.
3. A studio approved for someone other than the studio's owner opens already signed in as them, with no second code.
   Every later sign-in code goes to the studio's owner too (the page says "Your code was sent to the studio owner"):
   never ask that person for a Gmail app password, never run `studio.py codes` for them, and never give them a code.
   Only on the owner's own computers: the first sign-in asks once for the owner's Gmail app password (Google Account >
   Security > App passwords, one called "Editors.Hub") and then emails the code; if they skip that,
   `python3 ~/editors-hub/studio.py codes` shows it. Give a code only to the owner.
4. The setup page then installs what edits need, in order (folder, Apple's tools, Homebrew, FFmpeg/Node/yt-dlp/uv,
   HyperFrames, Python tools, models, skills, API keys). Steps marked as needing the user: say plainly what to do
   (Homebrew asks for the Mac password in a Terminal window it opens; keys are pasted on the page, never in the chat).
   `python3 ~/editors-hub/studio.py setup --check` shows the same list in text.
5. When it says Ready, editing work goes through the `editors-hub` skill.

## On a studio approved for someone else: what gets it banned

The owner's service bans such a studio automatically when its code is changed (the `.py` files at the top of
`~/editors-hub`, `web/`, `VERSION`, `update-manifest.json`), when the studio is copied to another computer, or when it
tries the owner's controls (the team list, reports). The plugin's guard stops those steps before they run and says why.
When it does, tell the user in plain words and don't look for another way round it. Offer the safe ways instead: the
studio's own tools (its pages, Settings, the editing skills), or, when there's no tool for it, asking the studio's owner
to add one (Home > "Report to owner" > "Needs help", describing the tool). Their videos, projects, styles, `library/`
and `data/` are theirs to change. A studio whose code was already changed gets its official code back with
`python3 "${CLAUDE_PLUGIN_ROOT}/installer/guard.py" --restore` (Windows: `py`); then restart it.
