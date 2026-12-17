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
.btn,.theme{transition:transform .25s cubic-bezier(.3,1.5,.5,1),opacity .2s}.btn:not(:disabled):hover{transform:translateY(-1px)}.btn:not(:disabled):active,.theme:active{transform:scale(.97)}
body{overflow-x:hidden}
html.round::view-transition-group(root){animation:none}html.round::view-transition-old(root){animation:none;mix-blend-mode:normal}
html.round::view-transition-new(root){mix-blend-mode:normal;animation:round .75s cubic-bezier(.5,0,.2,1) both}
@keyframes round{from{clip-path:circle(0 at var(--rx) var(--ry))}to{clip-path:circle(150vmax at var(--rx) var(--ry))}}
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
        <h1 id="codeTitle">Type your code</h1>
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
// The sign-in and sign-up pages: the code box (numbers drop in, each half fills, the halves join while the code is checked, shake
// apart when it's wrong, fold into a green tick when it's right) and the card, which swings when the step changes and leans to the pointer.
// The real input stays on top, see-through: typing, pasting and filling in from a message work as always.
(function () {
  "use strict";
  const calm = matchMedia("(prefers-reduced-motion: reduce)"), wait = (ms) => new Promise((r) => setTimeout(r, calm.matches ? Math.min(ms, 250) : ms));
  const SPRING = "cubic-bezier(.3,1.5,.5,1)", OUT = "cubic-bezier(.16,.84,.28,1)";
  const CSS = `:host{display:block;position:relative;height:60px;transition:height .45s ${OUT};--ink:#f4f4f5;--on:#0b0b0c;--bed:rgba(255,255,255,.075);--knob:#2c2c30;--text:#f4f4f5;--dot:rgba(255,255,255,.28);--ok:#35c46f;--no:#ff6b60}
:host([light]){--ink:#0b0b0c;--on:#fff;--bed:#ececee;--knob:#fff;--text:#0b0b0c;--dot:rgba(0,0,0,.25);--ok:#1ba04c;--no:#c62828}
.row{position:absolute;inset:0;transition:transform .5s ${OUT}}
.pill{position:absolute;top:5px;width:calc(50% - 13px);height:50px;border-radius:99px;background:var(--bed);overflow:hidden;display:flex;transition:left .42s ${SPRING},right .42s ${SPRING},width .45s cubic-bezier(.5,0,.2,1),height .45s cubic-bezier(.5,0,.2,1),top .45s cubic-bezier(.5,0,.2,1),transform .5s cubic-bezier(.4,0,.2,1.15),box-shadow .3s}
.a{right:calc(50% + 13px);transform-origin:calc(100% - 25px) 50%}.b{left:calc(50% + 13px);transform-origin:25px 50%}
.ink{position:absolute;inset:0;border-radius:99px;background:var(--ink);clip-path:circle(0 at 85% 50%);transition:clip-path .42s cubic-bezier(.5,0,.2,1)}
.full .ink{clip-path:circle(150% at 85% 50%)}.full{box-shadow:0 8px 22px -8px rgba(0,0,0,.45)}
.go{position:absolute;inset:0;border-radius:99px;background:var(--ok);transform:scaleX(0);transform-origin:0 50%}
.d{flex:1;position:relative;display:grid;place-items:center;font:600 24px/1 Manrope,system-ui,sans-serif;font-variant-numeric:tabular-nums;color:var(--text);transition:color .25s,opacity .2s}
.d::before{content:"";position:absolute;width:5px;height:5px;border-radius:50%;background:var(--dot);transition:opacity .15s}
.has::before{opacity:0}.full .d{color:var(--on)}.d em{font-style:normal;position:relative}
.knob{position:absolute;top:3px;left:0;z-index:1;width:34px;height:44px;margin-left:-17px;opacity:0;display:grid;place-items:center;transition:left .28s ${SPRING},opacity .15s;pointer-events:none}
.knob i{width:34px;height:34px;border-radius:50%;background:var(--knob);box-shadow:0 2px 8px rgba(0,0,0,.28);display:grid;place-items:center}
.knob i::after{content:"";width:2px;height:15px;border-radius:2px;background:var(--text);animation:blink 1.1s steps(1) infinite}
:host([focus]) .knob.on{opacity:1}
.link{position:absolute;left:50%;top:30px;width:0;height:0;display:grid;place-items:center;font:700 22px/1 Manrope,system-ui,sans-serif;color:var(--text)}
.link s{position:absolute;text-decoration:none;width:11px;height:3px;border-radius:3px;background:var(--dot);transition:all .3s ${SPRING}}
:host([half]) .link s{background:var(--text)}
:host([s=check]) .a{right:calc(50% - 8px)}:host([s=check]) .b{left:calc(50% - 8px)}.d{transition:color .25s,opacity .2s,transform .4s}:host([s=check]) .a .d{transform:translateX(-7px)}:host([s=check]) .b .d{transform:translateX(7px)}
:host([s=check]) .link s{width:6px;height:6px;background:var(--on)}
:host([s=check]) .a{animation:wa .62s ease-in-out infinite alternate}:host([s=check]) .b{animation:wb .62s ease-in-out infinite alternate}
:host([s=check]) .ink::after{content:"";position:absolute;inset:0;background:linear-gradient(100deg,transparent 30%,rgba(140,140,150,.55) 50%,transparent 70%);transform:translateX(-100%);animation:sheen 1.1s .15s ease-in-out infinite}
:host([s=check]) .b .ink::after{animation-delay:.4s}
:host([s=wrong]) .a{right:calc(50% + 20px)}:host([s=wrong]) .b{left:calc(50% + 20px)}
:host([s=wrong]) .pill{width:calc(50% - 22px)}
:host([s=wrong]) .link s{width:4px;height:17px;background:var(--no);transform:translateY(-4px)}
:host([s=wrong]) .link::after{content:"";width:4px;height:4px;border-radius:50%;background:var(--no);transform:translateY(10px)}
:host([s=ok]){height:116px}
:host([s=ok]) .row{transform:translate(-16px,0)}
:host([s=ok]) .pill{height:15px;top:86px;box-shadow:none;transition:width .32s cubic-bezier(.5,0,.2,1),height .32s cubic-bezier(.5,0,.2,1),top .4s cubic-bezier(.5,0,.2,1),left .3s,right .3s,transform .42s .12s cubic-bezier(.4,0,.2,1.2)}
:host([s=ok]) .a{width:50px;right:calc(50% - 7.5px);transform-origin:calc(100% - 7.5px) 50%;transform:rotate(45deg)}
:host([s=ok]) .b{width:104px;left:calc(50% - 7.5px);transform-origin:7.5px 50%;transform:rotate(-52deg)}
:host([s=ok]) .d{opacity:0}:host([s=ok]) .link{opacity:0}
:host([s=ok]) .a .go{animation:draw .16s .42s ease-in both}:host([s=ok]) .b .go{animation:draw .3s .58s cubic-bezier(.2,.7,.3,1) both}
.ring{position:absolute;left:50%;top:58px;width:120px;height:120px;margin:-60px;border-radius:50%;border:2px solid var(--ok);opacity:0;pointer-events:none}
:host([s=ok]) .ring{animation:ring .8s .74s ${OUT} both}:host([s=ok]) .ring+.ring{animation-delay:.86s}
@keyframes blink{50%{opacity:0}}
@keyframes wa{from{transform:rotate(-2.6deg)}to{transform:rotate(2.6deg)}}@keyframes wb{from{transform:rotate(2.6deg)}to{transform:rotate(-2.6deg)}}
@keyframes sheen{to{transform:translateX(100%)}}@keyframes draw{to{transform:scaleX(1)}}
@keyframes ring{0%{opacity:0;transform:scale(.35)}25%{opacity:.7}100%{opacity:0;transform:scale(1.25)}}
@media (prefers-reduced-motion:reduce){*,:host{animation-duration:.01s!important;animation-delay:0s!important;animation-iteration-count:1!important;transition-duration:.01s!important}}`;

  window.ehCode = function (input) {
    const box = document.createElement("div"), host = document.createElement("div"), root = host.attachShadow({ mode: "open" });
    box.style.cssText = "position:relative;width:100%"; host.setAttribute("aria-hidden", "true");
    root.innerHTML = `<style>${CSS}</style><div class="row">${["a", "b"].map((k) => `<div class="pill ${k}"><i class="ink"></i><i class="knob"><i></i></i><span class="d"></span><span class="d"></span><span class="d"></span><i class="go"></i></div>`).join("")}<b class="link"><s></s></b></div><i class="ring"></i><i class="ring"></i>`;
    input.before(box); box.append(host, input);
    input.style.cssText += ";position:absolute!important;inset:0!important;width:100%!important;height:60px!important;margin:0!important;opacity:0!important;cursor:text;z-index:1";
    input.placeholder = "";
    const own = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value"), pills = [...root.querySelectorAll(".pill")], slots = [...root.querySelectorAll(".d")], knobs = [...root.querySelectorAll(".knob")];
    const H = document.documentElement, light = () => host.toggleAttribute("light", H.classList.contains("pv-light") || H.dataset.theme === "light");
    light(); new MutationObserver(light).observe(H, { attributes: true, attributeFilter: ["class", "data-theme"] });
    let shown = "", state = "idle", since = 0;
    const move = (e, k, o) => calm.matches ? null : e.animate(k, o);
    const set = (s) => { state = s; if (s === "idle") host.removeAttribute("s"); else host.setAttribute("s", s); };
    function draw() {
      const now = own.get.call(input).replace(/\D/g, "").slice(0, 6);
      slots.forEach((s, i) => {
        if (now[i] === shown[i]) return;
        const old = s.firstChild;
        if (old) { s.classList.remove("has"); const r = calm.matches ? null : old.animate([{ transform: "none", opacity: 1 }, { transform: `translateY(30px) rotate(${i % 2 ? 24 : -24}deg)`, opacity: 0 }], { duration: 260, easing: "cubic-bezier(.5,0,.9,.5)", fill: "both", delay: now ? 0 : (5 - i) * 45 }); old.style.position = "absolute"; if (r) r.onfinish = () => old.remove(); else old.remove(); }
        if (now[i]) { const e = document.createElement("em"); e.textContent = now[i]; s.append(e); s.classList.add("has");
          move(e, [{ transform: "translateY(-30px) scale(1.15)", opacity: 0, filter: "blur(3px)" }, { transform: "translateY(0) scale(1)", opacity: 1, filter: "blur(0)" }], { duration: 340, easing: SPRING, delay: now.length - shown.length > 1 ? i * 45 : 0, fill: "backwards" }); }
      });
      pills.forEach((p, i) => { const full = now.length >= (i + 1) * 3, was = p.classList.contains("full");
        p.classList.toggle("full", full);
        if (full && !was) move(p, [{ transform: "none" }, { transform: `rotate(${i ? 4 : -4}deg) scale(1.035)` }, { transform: `rotate(${i ? -1.6 : 1.6}deg)` }, { transform: "none" }], { duration: 520, delay: 60, easing: "ease-out" });
        const at = now.length - i * 3; knobs[i].classList.toggle("on", state === "idle" && at >= 0 && at < 3); knobs[i].style.left = `${(Math.max(0, Math.min(2, at)) + 0.5) * 33.333}%`; });
      host.toggleAttribute("half", now.length >= 3);
      shown = now;
    }
    Object.defineProperty(input, "value", { configurable: true, get() { return own.get.call(this); }, set(v) { own.set.call(this, v); draw(); } });  // the page clears and fills it too
    input.addEventListener("input", draw);
    const focus = () => { host.toggleAttribute("focus", document.activeElement === input); const n = input.value.length; if (document.activeElement === input) try { input.setSelectionRange(n, n); } catch (e) { /* number fields */ } };
    for (const k of ["focus", "blur", "click"]) input.addEventListener(k, focus);
    focus(); draw();
    const long = () => wait(Math.max(0, 950 - (performance.now() - since)));
    return {
      get state() { return state; },
      check() { if (state === "check") return; since = performance.now(); set("check"); input.readOnly = true; draw(); },
      async wrong(tell) {  // tell(): what the page says at that moment
        if (state === "check") await long();
        set("wrong"); tell?.(); navigator.vibrate?.(40);
        move(root.querySelector(".row"), [0, -9, 8, -6, 4, -2, 0].map((x) => ({ transform: `translateX(${x}px)` })), { duration: 420, easing: "ease-out" });
        await wait(160); pills.forEach((p) => p.classList.remove("full"));
        await wait(820); input.readOnly = false; input.value = "";
        await wait(260); set("idle"); draw(); input.focus(); focus();
      },
      async right(tell) { if (state === "check") await long(); set("ok"); setTimeout(() => tell?.(), 600); await wait(1900); },
      reset() { set("idle"); input.readOnly = false; input.value = ""; },
    };
  };

  // ---- the card
  const card = document.querySelector(".auth .card, main > .card");
  if (!card || !card.animate) return;
  const STEPS = "#askStep,#codeStep,#workStep,#startForm,#codeForm";
  let tall = 0, ready = false;
  const on = () => !calm.matches && !document.hidden;
  function swing(from, ms) { if (on()) card.animate([{ transform: `perspective(1200px) ${from}`, opacity: 0.15 }, { opacity: 1, offset: 0.45 }, { transform: "perspective(1200px) rotateX(0deg) rotateY(0deg) translateY(0px) scale(1)", opacity: 1 }], { duration: ms, easing: "cubic-bezier(.2,.9,.25,1.08)" }); }
  function parts(list) { if (on()) list.filter((e) => e.offsetParent).slice(0, 9).forEach((e, i) => e.animate([{ opacity: 0, transform: "translateY(20px)" }, { opacity: 1, transform: "none" }], { duration: 460, delay: 110 + i * 55, easing: OUT, fill: "backwards" })); }
  const grow = () => { const now = card.offsetHeight; if (on() && tall && Math.abs(now - tall) > 4) { card.style.overflow = "hidden"; const a = card.animate([{ height: tall + "px" }, { height: now + "px" }], { duration: 380, easing: OUT }); a.onfinish = a.oncancel = () => { card.style.overflow = ""; }; } tall = now; };
  new MutationObserver((recs) => {
    const step = recs.map((r) => r.target).find((e) => e.matches?.(STEPS) && !e.hidden);
    const fields = recs.map((r) => r.target).filter((e) => !e.hidden && !e.matches?.(STEPS));
    if (step) { if (!ready) { ready = true; swing("rotateX(-32deg) translateY(90px) scale(.9)", 900); } else swing("rotateY(-62deg) scale(.92)", 640); parts([...(step.matches("form") ? step : step.querySelector("form") || step).children]); tall = card.offsetHeight; }
    else { grow(); if (ready) parts(fields); }
  }).observe(card, { subtree: true, attributes: true, attributeFilter: ["hidden"] });
  const start = () => { if (!ready && [...card.querySelectorAll(STEPS)].some((e) => !e.hidden)) { ready = true; tall = card.offsetHeight; swing("rotateX(-32deg) translateY(90px) scale(.9)", 900); } };
  if (document.documentElement.classList.contains("eh-mono") && !document.documentElement.classList.contains("eh-ready")) { const w = new MutationObserver(() => { if (document.documentElement.classList.contains("eh-ready")) { w.disconnect(); ready = false; start(); } }); w.observe(document.documentElement, { attributes: true }); } else requestAnimationFrame(start);
  if (matchMedia("(pointer: fine)").matches) {
    let due = 0;
    card.style.transition = "transform .35s cubic-bezier(.16,.84,.28,1)";
    addEventListener("pointermove", (e) => { if (!due) due = requestAnimationFrame(() => { due = 0; if (!on()) return; const r = card.getBoundingClientRect(), typing = card.contains(document.activeElement) && document.activeElement.matches("input") ? 0.45 : 1;
      const x = Math.max(-1, Math.min(1, (e.clientX - r.left - r.width / 2) / innerWidth * 2)), y = Math.max(-1, Math.min(1, (e.clientY - r.top - r.height / 2) / innerHeight * 2));
      card.style.transform = `perspective(1200px) rotateX(${(-y * 5 * typing).toFixed(2)}deg) rotateY(${(x * 7 * typing).toFixed(2)}deg)`; }); }, { passive: true });
    document.addEventListener("pointerleave", () => { card.style.transform = ""; });
  }
})();
</script>
<script>
const $ = id => document.getElementById(id);
const SUN = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>';
const MOON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg>';
function paintTheme() { $("theme").innerHTML = document.documentElement.dataset.theme === "light" ? MOON : SUN; }
$("theme").onclick = () => { const t = document.documentElement.dataset.theme === "light" ? "dark" : "light", H = document.documentElement, r = $("theme").getBoundingClientRect();
  const go = () => { H.dataset.theme = t; try { localStorage.setItem("eh-signup-theme", t); } catch (e) {} paintTheme(); };
  if (!document.startViewTransition || matchMedia("(prefers-reduced-motion: reduce)").matches) return go();
  H.style.setProperty("--rx", r.left + r.width / 2 + "px"); H.style.setProperty("--ry", r.top + r.height / 2 + "px"); H.classList.add("round");  // the new look opens as a circle from the button
  const vt = turn = document.startViewTransition(go); vt.ready.catch(() => {}); vt.finished.catch(() => {}).finally(() => { if (turn === vt) H.classList.remove("round"); }); };
let turn = null;
paintTheme();

const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;
const CODE = ehCode($("code"));  // the animated code box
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
  CODE.reset(); $("codeBtn").disabled = false; show("codeStep"); tick();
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
  e && e.preventDefault(); if (CODE.state !== "idle") return; err("");
  if (!$("emailAgainBox").hidden) {
    const em = $("emailAgain").value.trim();
    if (!EMAIL.test(em)) return err("Type the email you asked with.");
    email = em;
  }
  const code = $("code").value.replace(/\s+/g, "");
  if (!/^\d{6}$/.test(code)) return err("The code is 6 numbers. Ask the studio's owner for it.");
  $("codeBtn").disabled = true; CODE.check();
  try { await post("/api/install", { email, code }); poll(); }  // the code box shows the check, then the install starts
  catch (x) { await CODE.wrong(() => err(x.message)); $("codeBtn").disabled = false; }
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
  if (CODE.state === "check") {
    if (job.state === "working" && job.step === "code") { polling = setTimeout(poll, 400); return; }
    if (job.state === "error" && job.step === "code") { email = job.email || email; await CODE.wrong(() => err(job.error)); $("codeBtn").disabled = false; return; }
    await CODE.right(() => { $("codeTitle").textContent = "That's the one"; }); show("workStep"); $("codeTitle").textContent = "Type your code";
  }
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
$("code").addEventListener("input", () => { $("code").value = $("code").value.replace(/\D/g, "").slice(0, 6);
  if ($("code").value.length === 6 && ($("emailAgainBox").hidden || EMAIL.test($("emailAgain").value.trim()))) install(); });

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
