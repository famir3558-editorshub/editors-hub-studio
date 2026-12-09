#!/usr/bin/env python3
"""Puts Editors.Hub on a new computer, once the studio's owner lets it in. The studio itself isn't in this plugin: it comes
from the owner's service, and only to a computer the owner approved.

    get_studio.py page
        opens the sign-up page for this computer (prints its address, for the Claude app's built-in browser): the person
        types their email and a username, the code goes to the owner, they type the code in, and the studio installs
        and opens on its own "Set up your studio" page
    get_studio.py ask --email you@example.com --name yourname
        asks the owner for a code (it's emailed to the owner only, never to you)
    get_studio.py install --email you@example.com --code 123456
        the code the owner gave you: approves this computer, then downloads and installs the studio in ~/editors-hub
    get_studio.py update
        a studio already here gets the newest version from the owner's service now

The owner's own computers go through the same steps: the code goes to the owner's email.
"""
import argparse
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import approval  # noqa: E402  (this folder's copy, with the owner's service in approval-service.json)
import updater  # noqa: E402

DEST = Path(os.environ.get("EDITORS_HUB_HOME") or Path.home() / "editors-hub")
PY = "py" if os.name == "nt" else "python3"
PAGE_PORT = 48099  # beside Home's 48100
RESEND_GAP = 30  # seconds before another code can be asked for
PAGE_LIFE = 3 * 3600  # an unused sign-up page closes by itself after this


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
    return download()


def download():
    service = service_of(DEST)
    if not service:
        raise approval.ApprovalError("This computer's approval couldn't be saved. Try the code again.")
    result = updater.update(DEST, force=True, service=service)
    if not (DEST / "studio.py").exists():
        raise approval.ApprovalError(f"This computer is approved, but the studio couldn't be downloaded ({result}). Try again in a while.")
    return result


def open_studio():
    """Starts the new studio and returns its Home address. It carries this computer's own sign-in, so it goes only to
    the page, which opens it: it's never printed or saved."""
    r = subprocess.run([sys.executable, str(DEST / "studio.py"), "open"], cwd=str(DEST), capture_output=True, text=True,
                       timeout=90, stdin=subprocess.DEVNULL)
    lines = [line.strip() for line in (r.stdout or "").splitlines() if line.strip().startswith("http://127.0.0.1:")]
    return lines[-1] if lines else ""


# ---------------------------------------------------------------- the sign-up page

PAGE = r"""<!doctype html>
<html lang="en" data-theme="dark">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Join Editors.Hub</title>
<style>
@font-face{font-family:Manrope;src:url(/font.woff2) format("woff2");font-weight:200 800;font-display:swap}
:root{--bg:#060607;--card:linear-gradient(180deg,#121214,#0b0b0c);--line:rgba(255,255,255,.1);--text:#f4f4f5;--muted:#a1a1a6;
  --faint:#6b6b70;--field:#0e0e10;--fieldline:rgba(255,255,255,.12);--btn:#f4f4f5;--btntext:#0b0b0c;--err:#ff8a80;--errbg:rgba(255,80,80,.08);
  --ok:#7ee2a8;--shadow:0 30px 80px rgba(0,0,0,.55);--tile:linear-gradient(180deg,#232326,#111113)}
:root[data-theme=light]{--bg:#f4f4f5;--card:#fff;--line:rgba(0,0,0,.08);--text:#0b0b0c;--muted:#6b6b70;--faint:#9a9aa0;--field:#fff;
  --fieldline:rgba(0,0,0,.12);--btn:#0b0b0c;--btntext:#fff;--err:#c62828;--errbg:rgba(198,40,40,.06);--ok:#1b8a4b;
  --shadow:0 1px 2px rgba(0,0,0,.04),0 30px 70px -30px rgba(0,0,0,.18)}
*{box-sizing:border-box}
html,body{margin:0;min-height:100%;background:var(--bg);color:var(--text);font-family:Manrope,system-ui,-apple-system,"Segoe UI",sans-serif;-webkit-font-smoothing:antialiased}
main{min-height:100vh;display:grid;place-items:center;padding:24px 16px}
.card{width:100%;max-width:440px;background:var(--card);border:1px solid var(--line);border-radius:20px;box-shadow:var(--shadow);padding:28px;display:grid;gap:18px}
.top{display:flex;align-items:center;justify-content:space-between}
.logo{display:flex;align-items:center;gap:10px;font-weight:700;letter-spacing:-.02em;font-size:16px}
.mark{width:32px;height:32px;border-radius:9px;background:var(--tile);border:1px solid rgba(255,255,255,.1);display:grid;place-items:center}
.mark svg{width:72%;height:72%}
.logo .dot{color:var(--faint)} .logo .hub{color:var(--muted)}
.theme{background:none;border:1px solid var(--line);color:var(--muted);border-radius:999px;width:34px;height:34px;cursor:pointer;display:grid;place-items:center}
.theme svg{width:16px;height:16px}
h1{margin:0;font-size:24px;font-weight:600;letter-spacing:-.025em}
p{margin:0;line-height:1.5}
.muted{color:var(--muted);font-size:14.5px}
form,#workStep{display:grid;gap:14px}
label{display:grid;gap:7px;font-size:13px;font-weight:600;color:var(--muted)}
input{font:inherit;font-size:15px;color:var(--text);background:var(--field);border:1px solid var(--fieldline);border-radius:12px;padding:12px 14px;outline:none;width:100%}
input:focus{border-color:var(--muted)}
input.code{font-size:26px;letter-spacing:.45em;text-align:center;font-weight:600;padding:12px 8px 12px calc(8px + .45em)}
.btn{font:inherit;font-weight:600;font-size:15px;border:0;border-radius:12px;padding:13px 16px;cursor:pointer;background:var(--btn);color:var(--btntext);width:100%}
.btn:disabled{opacity:.5;cursor:default}
.links{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap}
.link{background:none;border:0;padding:0;font:inherit;font-size:13.5px;color:var(--muted);cursor:pointer;text-decoration:underline;text-underline-offset:3px}
.link:disabled{text-decoration:none;cursor:default;color:var(--faint)}
.error{color:var(--err);background:var(--errbg);border-radius:12px;padding:10px 12px;font-size:14px}
.error:empty{display:none}
.steps{list-style:none;margin:0;padding:0;display:grid;gap:12px}
.steps li{display:flex;align-items:center;gap:10px;color:var(--faint);font-size:15px}
.steps li .i{width:20px;height:20px;border-radius:50%;border:2px solid var(--line);flex:none}
.steps li.now{color:var(--text)} .steps li.now .i{border-color:var(--muted);border-top-color:transparent;animation:spin .8s linear infinite}
.steps li.done{color:var(--muted)} .steps li.done .i{border-color:var(--ok);background:var(--ok)}
@keyframes spin{to{transform:rotate(360deg)}}
[hidden]{display:none!important}
</style>
<script>try{var t=localStorage.getItem("eh-signup-theme")||(matchMedia("(prefers-color-scheme: light)").matches?"light":"dark");document.documentElement.dataset.theme=t}catch(e){}</script>
</head>
<body>
<main>
  <section class="card">
    <div class="top">
      <div class="logo"><span class="mark"><svg viewBox="0 0 24 24"><rect x="3.5" y="7.5" width="12" height="12" rx="3" stroke="#f4f4f5" fill="none" stroke-width="1.8"/><rect x="8.5" y="4.5" width="12" height="12" rx="3" fill="#f4f4f5" opacity=".9"/></svg></span><span>Editors<span class="dot">.</span><span class="hub">Hub</span></span></div>
      <button class="theme" id="theme" type="button" title="Dark or light" aria-label="Switch dark or light"></button>
    </div>

    <div id="askStep" hidden>
      <form id="askForm" novalidate>
        <h1>Join Editors.Hub</h1>
        <p class="muted">Type your email and pick a username. The studio's owner gets your code &ndash; ask them for it.</p>
        <label>Email<input id="email" type="email" autocomplete="email" placeholder="you@email.com" required></label>
        <label>Username<input id="username" autocomplete="username" autocapitalize="none" spellcheck="false" placeholder="e.g. sam" required></label>
        <button class="btn" id="askBtn">Send code</button>
        <div class="links"><button class="link" type="button" id="haveCode">I already have a code</button></div>
      </form>
    </div>

    <div id="codeStep" hidden>
      <form id="codeForm" novalidate>
        <h1>Type your code</h1>
        <p class="muted" id="codeLead">The studio's owner got your code. Ask them for it, then type it here.</p>
        <label id="emailAgainBox" hidden>Email<input id="emailAgain" type="email" autocomplete="email" placeholder="you@email.com"></label>
        <label>Code from the owner<input id="code" class="code" inputmode="numeric" autocomplete="one-time-code" maxlength="6" placeholder="000000"></label>
        <button class="btn" id="codeBtn">Install Editors.Hub</button>
        <div class="links"><button class="link" type="button" id="resend">Send a new code</button><button class="link" type="button" id="back">Use a different email</button></div>
      </form>
    </div>

    <div id="workStep" hidden>
      <h1 id="workTitle">Installing Editors.Hub</h1>
      <p class="muted" id="workLead">This takes a minute or two. Keep this page open.</p>
      <ul class="steps"><li data-s="code"><span class="i"></span>Checking your code</li><li data-s="download"><span class="i"></span>Downloading the studio</li><li data-s="start"><span class="i"></span>Starting your studio</li></ul>
    </div>

    <div class="error" id="err" role="alert"></div>
  </section>
</main>
<script>
const $ = id => document.getElementById(id);
const SUN = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>';
const MOON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg>';
function paintTheme() { $("theme").innerHTML = document.documentElement.dataset.theme === "light" ? MOON : SUN; }
$("theme").onclick = () => { const t = document.documentElement.dataset.theme === "light" ? "dark" : "light";
  document.documentElement.dataset.theme = t; try { localStorage.setItem("eh-signup-theme", t); } catch (e) {} paintTheme(); };
paintTheme();

const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;
let email = "", waitUntil = 0, timer = 0, polling = 0;
function show(step) { for (const s of ["askStep", "codeStep", "workStep"]) $(s).hidden = s !== step; }
function err(text) { $("err").textContent = text || ""; }
async function post(path, body) {
  let r;
  try { r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json", "X-Editors-Hub": "1" }, body: JSON.stringify(body) }); }
  catch (e) { throw new Error("This page lost its connection. Ask Claude to open the Editors.Hub sign-up page again."); }
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || "That didn't work. Try again.");
  return j;
}
function tick() {
  clearTimeout(timer);
  const left = Math.ceil((waitUntil - Date.now()) / 1000);
  $("resend").disabled = left > 0;
  $("resend").textContent = left > 0 ? `Send a new code in ${left} s` : "Send a new code";
  if (left > 0) timer = setTimeout(tick, 500);
}
function codeStep(lead, needEmail) {
  $("codeLead").textContent = lead;
  $("emailAgainBox").hidden = !needEmail;
  $("code").value = ""; show("codeStep"); tick();
  (needEmail ? $("emailAgain") : $("code")).focus();
}
async function ask(e) {
  e && e.preventDefault(); err("");
  const em = $("email").value.trim(), name = $("username").value.trim();
  if (!EMAIL.test(em)) return err("Type your email, like you@email.com.");
  if (!/^[A-Za-z0-9._-]{3,24}$/.test(name)) return err("Usernames are 3-24 letters or numbers (dots, dashes and underscores are fine too).");
  $("askBtn").disabled = true; $("askBtn").textContent = "Sending...";
  try {
    const j = await post("/api/ask", { email: em, username: name });
    email = em; waitUntil = Date.now() + (j.wait || 30) * 1000;
    codeStep(`The studio's owner got a code for ${em}. Ask them for it, then type it here.`, false);
  } catch (x) { err(x.message); }
  finally { $("askBtn").disabled = false; $("askBtn").textContent = "Send code"; }
}
async function resend() {
  err("");
  if (!email || !$("username").value.trim()) {
    $("email").value = email; show("askStep"); $("username").focus();
    return err("Type your email and username to get a new code.");
  }
  try {
    const j = await post("/api/ask", { email, username: $("username").value.trim() });
    waitUntil = Date.now() + (j.wait || 30) * 1000; tick();
    $("codeLead").textContent = `A new code went to the studio's owner for ${email}. Ask them for it: older codes don't work any more.`;
  } catch (x) { err(x.message); }
}
async function install(e) {
  e && e.preventDefault(); err("");
  if (!$("emailAgainBox").hidden) {
    const em = $("emailAgain").value.trim();
    if (!EMAIL.test(em)) return err("Type the email you asked with.");
    email = em;
  }
  const code = $("code").value.replace(/\s+/g, "");
  if (!/^\d{6}$/.test(code)) return err("The code is 6 numbers. Ask the studio's owner for it.");
  $("codeBtn").disabled = true;
  try { await post("/api/install", { email, code }); $("code").value = ""; working(); }
  catch (x) { err(x.message); }
  finally { $("codeBtn").disabled = false; }
}
function paintSteps(step) {
  const order = ["code", "download", "start", "done"], at = order.indexOf(step);
  document.querySelectorAll(".steps li").forEach(li => { const i = order.indexOf(li.dataset.s);
    li.className = i < at ? "done" : i === at ? "now" : ""; });
}
function working() { show("workStep"); $("workTitle").textContent = "Installing Editors.Hub"; poll(); }
async function poll() {
  clearTimeout(polling);
  let s;
  try { s = await (await fetch("/api/state", { cache: "no-store" })).json(); }
  catch (e) { polling = setTimeout(poll, 1500); return; }
  const job = s.job || {};
  if (job.state === "working") { paintSteps(job.step); polling = setTimeout(poll, 800); return; }
  if (job.state === "error") {
    email = job.email || email;
    codeStep(job.step === "code" ? `Ask the studio's owner for the code for ${email}, then type it here.`
      : "Your computer is approved. Type the code again and press Install to finish the download.", false);
    err(job.error); return;
  }
  if (job.state === "done") {
    paintSteps("done");
    $("workTitle").textContent = "Editors.Hub is installed";
    if (job.url) { $("workLead").textContent = "Opening your studio..."; setTimeout(() => location.replace(job.url), 900); }
    else $("workLead").textContent = 'It\'s installed. Ask Claude to "open Editors.Hub" to start it.';
  }
}
$("askForm").onsubmit = ask;
$("codeForm").onsubmit = install;
$("resend").onclick = resend;
$("back").onclick = () => { err(""); show("askStep"); $("email").focus(); };
$("haveCode").onclick = () => { err(""); const em = $("email").value.trim(); email = em;
  codeStep("Type the email you asked with and the code the studio's owner gave you.", true); $("emailAgain").value = em; };
$("code").addEventListener("input", () => { $("code").value = $("code").value.replace(/\D/g, "").slice(0, 6); });

(async () => {  // a reload keeps its place
  let s = {};
  try { s = await (await fetch("/api/state", { cache: "no-store" })).json(); } catch (e) {}
  const job = s.job || {};
  if (job.state === "working" || job.state === "done") return working();
  if (s.email) { email = s.email; $("email").value = s.email; $("username").value = s.username || "";
    waitUntil = Date.now() + (s.wait || 0) * 1000;
    codeStep(`The studio's owner got a code for ${s.email}. Ask them for it, then type it here.`, false);
    if (job.state === "error") err(job.error);
    return; }
  show("askStep"); $("email").focus();
})();
</script>
</body>
</html>
"""


class SignupPage:
    """The sign-up page's own little server, on 127.0.0.1 only. What the person types stays in memory (the code only
    until it's checked, and nothing on disk), and one install runs at a time."""

    def __init__(self, port):
        self.port = port
        self.lock = threading.Lock()
        self.email = ""
        self.username = ""
        self.asked_at = 0.0
        self.job = {"state": "idle"}
        self.last_seen = time.time()
        self.finished_at = 0.0

    def state(self):
        with self.lock:
            wait = max(0, int(RESEND_GAP - (time.time() - self.asked_at) + 0.999)) if self.asked_at else 0
            return {"email": self.email, "username": self.username, "wait": wait, "job": dict(self.job)}

    def ask(self, email, username):
        email, username = str(email or "").strip(), str(username or "").strip()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            raise approval.ApprovalError("Type your email, like you@email.com.")
        if not re.fullmatch(r"[A-Za-z0-9._-]{3,24}", username):
            raise approval.ApprovalError("Usernames are 3-24 letters or numbers (dots, dashes and underscores are fine too).")
        with self.lock:
            if self.job.get("state") in ("working", "done"):
                raise approval.ApprovalError("The studio is installing. Wait for it to finish.")
            left = RESEND_GAP - (time.time() - self.asked_at) if self.asked_at and email == self.email else 0
            if left > 0:
                raise approval.ApprovalError(f"A code was just sent. Wait {int(left + 0.999)} seconds to ask again.")
        approval.request_code(email, username)  # the code goes to the owner's email only
        with self.lock:
            self.email, self.username, self.asked_at = email, username, time.time()
            self.job = {"state": "idle"}
        return {"ok": True, "wait": RESEND_GAP}

    def install(self, email, code):
        email = str(email or "").strip() or self.email
        code = re.sub(r"\s+", "", str(code or ""))
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            raise approval.ApprovalError("Type the email you asked with.")
        if not re.fullmatch(r"\d{6}", code):
            raise approval.ApprovalError("The code is 6 numbers. Ask the studio's owner for it.")
        with self.lock:
            if self.job.get("state") in ("working", "done"):
                return {"ok": True}
            self.email = email
            self.job = {"state": "working", "step": "code", "email": email}
        threading.Thread(target=self._install, args=(email, code), daemon=True).start()
        return {"ok": True}

    def _step(self, step):
        with self.lock:
            self.job["step"] = step

    def _install(self, email, code):
        step = "code"
        try:
            if not service_of(DEST):  # a computer approved on an earlier try only needs the download
                (DEST / "data").mkdir(parents=True, exist_ok=True)
                approval.verify_code(DEST / "data", email, code)
            code = None
            step = "download"
            self._step(step)
            download()
            step = "start"
            self._step(step)
            try:
                url = open_studio()
            except (OSError, subprocess.SubprocessError):
                url = ""
            with self.lock:
                self.job = {"state": "done", "step": "done", "email": email, "url": url}
                self.finished_at = time.time()
        except (approval.ApprovalError, updater.UpdateError, OSError) as e:
            message = str(e) or "That didn't work. Try again."
            if step == "download" and "approved" not in message:
                message = f"This computer is approved, but the studio couldn't be downloaded ({message}). Try again."
            with self.lock:
                self.job = {"state": "error", "step": step, "email": email, "error": message}
        except Exception:  # never leave the page spinning
            with self.lock:
                self.job = {"state": "error", "step": step, "email": email,
                            "error": "Something went wrong while installing. Try again."}

    def handler(page):
        class Handler(BaseHTTPRequestHandler):
            server_version = "EditorsHubSignup"

            def log_message(self, *args):  # nothing typed here is ever logged
                pass

            def _host_ok(self):
                return self.headers.get("Host", "") in (f"127.0.0.1:{page.port}", f"localhost:{page.port}")

            def _send(self, status, body, ctype="application/json; charset=utf-8"):
                data = body if isinstance(body, bytes) else (body if isinstance(body, str) else json.dumps(body)).encode()
                self.send_response(status)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("X-Frame-Options", "DENY")
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                if not self._host_ok():
                    return self._send(403, {"error": "Open this page at its own address."})
                page.last_seen = time.time()
                path = self.path.split("?", 1)[0]
                if path == "/":
                    return self._send(200, PAGE, "text/html; charset=utf-8")
                if path == "/ping":
                    return self._send(200, {"editors_hub_signup": True})
                if path == "/api/state":
                    return self._send(200, page.state())
                if path == "/font.woff2" and (HERE / "manrope.woff2").exists():
                    return self._send(200, (HERE / "manrope.woff2").read_bytes(), "font/woff2")
                return self._send(404, {"error": "Not here."})

            def do_POST(self):
                # only this page can ask: another site open in the browser can't send this header to it
                if not self._host_ok() or self.headers.get("X-Editors-Hub") != "1" \
                        or not self.headers.get("Content-Type", "").startswith("application/json"):
                    return self._send(403, {"error": "Open this page at its own address."})
                page.last_seen = time.time()
                try:
                    length = min(int(self.headers.get("Content-Length") or 0), 10000)
                    body = json.loads(self.rfile.read(length) or b"{}")
                    if not isinstance(body, dict):
                        raise ValueError
                except ValueError:
                    return self._send(400, {"error": "That didn't work. Try again."})
                try:
                    if self.path == "/api/ask":
                        return self._send(200, page.ask(body.get("email"), body.get("username")))
                    if self.path == "/api/install":
                        return self._send(200, page.install(body.get("email"), body.get("code")))
                except approval.ApprovalError as e:
                    return self._send(400, {"error": str(e)})
                return self._send(404, {"error": "Not here."})
        return Handler

    def serve(self):
        server = ThreadingHTTPServer(("127.0.0.1", self.port), self.handler())
        server.daemon_threads = True

        def watch():  # closes a while after the studio opened, or when nobody has used the page for hours
            while True:
                time.sleep(5)
                with self.lock:
                    done = self.finished_at and time.time() - self.finished_at > 120
                    working = self.job.get("state") == "working"
                if done or (not working and time.time() - self.last_seen > PAGE_LIFE):
                    server.shutdown()
                    return
        threading.Thread(target=watch, daemon=True).start()
        server.serve_forever()
        server.server_close()


def page_running(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/ping", timeout=1) as r:
            return bool(json.loads(r.read() or b"{}").get("editors_hub_signup"))
    except Exception:
        return False


def free_port():
    for port in (PAGE_PORT, 0):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return s.getsockname()[1]
            except OSError:
                continue
    raise OSError("No free port for the sign-up page.")


def open_page():
    """Starts the sign-up page in the background (or finds the one already running) and returns its address."""
    if page_running(PAGE_PORT):
        return f"http://127.0.0.1:{PAGE_PORT}/"
    port = free_port()
    kwargs = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "cwd": str(HERE)}
    if os.name == "nt":
        kwargs["creationflags"] = 0x00000008 | 0x00000200 | 0x08000000  # detached, own group, no window
    else:
        kwargs["start_new_session"] = True
    subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "page", "--serve", "--port", str(port)], **kwargs)
    for _ in range(100):
        if page_running(port):
            return f"http://127.0.0.1:{port}/"
        time.sleep(0.1)
    raise OSError("The sign-up page didn't start.")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    pg = sub.add_parser("page")
    pg.add_argument("--serve", action="store_true", help=argparse.SUPPRESS)
    pg.add_argument("--port", type=int, default=0, help=argparse.SUPPRESS)
    a = sub.add_parser("ask")
    a.add_argument("--email", required=True)
    a.add_argument("--name", required=True)
    i = sub.add_parser("install")
    i.add_argument("--email", required=True)
    i.add_argument("--code", required=True)
    sub.add_parser("update")
    args = p.parse_args(argv)
    try:
        if args.cmd == "page":
            if args.serve:
                SignupPage(args.port or PAGE_PORT).serve()
                return 0
            if (DEST / "studio.py").exists() and service_of(DEST):
                print(f"Editors.Hub is already installed and approved in {DEST}. Start it with `{PY} \"{DEST.as_posix()}/studio.py\" open`.")
                return 0
            if not approval.config():
                print("error: this installer has no approval service set up.")
                return 1
            print(f"Sign-up page: {open_page()}")
            print("Open it in the Claude app's built-in browser. The person types their email and a username there; the code "
                  "goes to the studio's owner, and once they type it in, the studio installs and opens its setup page.")
        elif args.cmd == "ask":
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
