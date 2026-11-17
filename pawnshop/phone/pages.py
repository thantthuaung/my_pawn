# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The phone's pages: one HTML file each, with their own small script. No outside files
(no internet): the passkey calls are the browser's own (navigator.credentials)."""
from __future__ import annotations

import html
import json

ICON = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="14" fill="#16233F"/>
<path d="M20 30v-6a12 12 0 0 1 24 0v6" fill="none" stroke="#F5B759" stroke-width="5" stroke-linecap="round"/>
<rect x="15" y="29" width="34" height="23" rx="5" fill="#F5B759"/></svg>"""

STYLE = """
:root { color-scheme: light; }
* { box-sizing: border-box; }
body { margin: 0; font: 17px/1.45 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; color: #141821; background: #F3F4F6; }
header { background: #16233F; color: #fff; padding: 16px 18px; display: flex; gap: 12px; align-items: center; }
header img { width: 34px; height: 34px; }
header b { display: block; font-size: 19px; }
header small { color: #C9D2E3; font-size: 13px; word-break: break-all; }
main { padding: 16px; max-width: 560px; margin: 0 auto; }
.card { background: #fff; border: 1px solid #DDE2E8; border-radius: 16px; padding: 18px; margin-bottom: 14px; }
.card.chosen { border: 3px solid #F5B759; }
h1 { font-size: 22px; margin: 0 0 6px; }
.what { font-size: 21px; font-weight: 800; margin: 2px 0 4px; }
.small { color: #566070; font-size: 15px; }
.count { font-variant-numeric: tabular-nums; font-weight: 700; color: #7A3A05; }
button { width: 100%; min-height: 54px; border-radius: 12px; border: 2px solid #16233F; background: #fff; color: #16233F;
         font: inherit; font-weight: 700; margin-top: 10px; }
button.main { background: #16233F; color: #fff; }
button.refuse { border-color: #912018; color: #912018; }
input { width: 100%; min-height: 52px; font: inherit; padding: 10px 14px; border: 2px solid #C7CDD6; border-radius: 12px; margin-top: 10px; }
.msg { border-radius: 12px; padding: 12px 14px; margin-top: 12px; font-weight: 600; }
.ok { background: #EAF5EF; color: #145A3A; } .bad { background: #FEF3F2; color: #912018; } .note { background: #FDF1E3; color: #7A3A05; }
.empty { text-align: center; color: #566070; padding: 26px 8px; }
"""

SCRIPT = r"""
const dec = s => Uint8Array.from(atob(s.replace(/-/g, '+').replace(/_/g, '/') + '==='.slice((s.length + 3) % 4)), c => c.charCodeAt(0));
const enc = b => btoa(String.fromCharCode(...new Uint8Array(b))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
async function post(path, data) {
  const r = await fetch(path, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data)});
  const body = await r.json().catch(() => ({error: 'No answer from the PC'}));
  if (!r.ok) throw Object.assign(new Error(body.error || 'Refused'), body);
  return body;
}
function creation(o) {
  o.challenge = dec(o.challenge); o.user.id = dec(o.user.id);
  (o.excludeCredentials || []).forEach(c => c.id = dec(c.id));
  return o;
}
function request(o) {
  o.challenge = dec(o.challenge);
  (o.allowCredentials || []).forEach(c => c.id = dec(c.id));
  return o;
}
function made(c) {
  return {id: c.id, rawId: enc(c.rawId), type: c.type, authenticatorAttachment: c.authenticatorAttachment,
          clientExtensionResults: c.getClientExtensionResults(),
          response: {clientDataJSON: enc(c.response.clientDataJSON), attestationObject: enc(c.response.attestationObject),
                     transports: c.response.getTransports ? c.response.getTransports() : []}};
}
function used(c) {
  return {id: c.id, rawId: enc(c.rawId), type: c.type, authenticatorAttachment: c.authenticatorAttachment,
          clientExtensionResults: c.getClientExtensionResults(),
          response: {clientDataJSON: enc(c.response.clientDataJSON), authenticatorData: enc(c.response.authenticatorData),
                     signature: enc(c.response.signature),
                     userHandle: c.response.userHandle ? enc(c.response.userHandle) : null}};
}
function say(el, kind, text) { el.className = 'msg ' + kind; el.textContent = text; el.hidden = !text; }
function canPasskey() { return window.isSecureContext && 'PublicKeyCredential' in window; }
"""


def _head(title: str) -> str:
    return (
        f"<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        f"<meta name='viewport' content='width=device-width, initial-scale=1'>"
        f"<meta name='theme-color' content='#16233F'><title>{html.escape(title)}</title>"
        f"<link rel='icon' href='/icon.svg'><style>{STYLE}</style></head><body>"
    )


def _header(origin: str) -> str:
    return (
        f"<header><img src='/icon.svg' alt=''><div><b>Pawn shop · Boss</b>"
        f"<small>{html.escape(origin)}</small></div></header>"
    )


def phone_page(origin: str, highlight: str = "", passkeys: bool = True) -> str:
    """What is waiting: Approve (passkey, at the name), Use password, Refuse; new requests show
    by themselves. And Change the boss password."""
    return _head("Pawn shop · Boss") + _header(origin) + """
<main>
  <div id="warn" class="msg bad" hidden></div>
  <div id="list"></div>
  <p class="small" id="who"></p>
  <div class="card" id="change" hidden>
    <button id="openChange">Change the boss password</button>
    <div id="changeBox" hidden>
      <input type="password" id="current" placeholder="Password now" autocomplete="current-password">
      <input type="password" id="new" placeholder="New password" autocomplete="new-password">
      <input type="password" id="repeat" placeholder="New password again" autocomplete="new-password">
      <button class="main" id="saveChange">Change the password</button>
      <div id="changeMsg" class="msg" hidden></div>
    </div>
  </div>
</main>
<script>""" + SCRIPT + """
const chosen = """ + json.dumps(highlight) + """, passkeysHere = """ + json.dumps(passkeys) + """;
const list = document.getElementById('list'), warn = document.getElementById('warn'), who = document.getElementById('who');
let shown = '', done = {}, withPasskey = false;
if (passkeysHere && !canPasskey()) say(warn, 'bad', 'This page is not trusted yet: install the shop certificate, then open it again.');
function card(r) {
  const el = document.createElement('div');
  el.className = 'card' + (r.id === chosen ? ' chosen' : '');
  el.innerHTML = `<div class="small">${r.computer} asks the boss</div><div class="what"></div>
    <div class="small">Time left: <span class="count">${r.seconds}</span> s</div>
    <button class="main key">Approve with fingerprint or face</button>
    <button class="pw">Use password</button>
    <div class="pwbox" hidden><input type="password" placeholder="Boss password" autocomplete="current-password">
      <button class="main send">Approve with password</button></div>
    <button class="refuse">Refuse</button><div class="msg" hidden></div>`;
  el.querySelector('.what').textContent = r.action;
  const msg = el.querySelector('.msg');
  const finished = text => { done[r.id] = text; render(lastList); };
  const key = el.querySelector('.key');
  if (!withPasskey) { key.hidden = true; el.querySelector('.pwbox').hidden = false; el.querySelector('.pw').hidden = true; }
  key.onclick = async () => {
    try {
      const options = await post('/api/approve/options', {id: r.id});
      const cred = await navigator.credentials.get({publicKey: request(options)});
      await post('/api/approve', {id: r.id, credential: used(cred)});
      finished('Approved ✓');
    } catch (e) { say(msg, 'bad', e.message || String(e)); }
  };
  el.querySelector('.pw').onclick = () => { el.querySelector('.pwbox').hidden = false; el.querySelector('input').focus(); };
  el.querySelector('.send').onclick = async () => {
    try { await post('/api/password', {id: r.id, password: el.querySelector('input').value}); finished('Approved ✓'); }
    catch (e) { el.querySelector('input').value = ''; say(msg, 'bad', e.message); }
  };
  el.querySelector('.refuse').onclick = async () => {
    try { await post('/api/refuse', {id: r.id}); finished('Refused'); } catch (e) { say(msg, 'bad', e.message); }
  };
  return el;
}
let lastList = [];
function render(requests) {
  lastList = requests;
  const key = JSON.stringify(requests.map(r => r.id)) + JSON.stringify(done);
  if (key === shown) {  // the same requests: only the seconds move
    requests.forEach(r => { const c = list.querySelector(`[data-id="${r.id}"] .count`); if (c) c.textContent = r.seconds; });
    return;
  }
  shown = key;
  list.innerHTML = '';
  Object.entries(done).forEach(([id, text]) => {
    const el = document.createElement('div'); el.className = 'card';
    el.innerHTML = `<div class="msg ${text === 'Refused' ? 'note' : 'ok'}"></div>`; el.firstChild.textContent = text;
    list.appendChild(el);
  });
  requests.filter(r => !(r.id in done)).forEach(r => { const el = card(r); el.dataset.id = r.id; list.appendChild(el); });
  if (!requests.length && !Object.keys(done).length) list.innerHTML = '<div class="card empty">Nothing is waiting.<br>New requests show here by themselves.</div>';
}
async function refresh() {
  try {
    const r = await fetch('/api/waiting', {cache: 'no-store'});
    const body = await r.json();
    if (body.not_a_phone) { list.innerHTML = ''; say(warn, 'note', body.error); who.textContent = ''; return; }
    withPasskey = body.passkey;
    who.textContent = 'This phone: ' + body.phone + (body.passkey ? '' : ' · approves with the password');
    document.getElementById('change').hidden = false;
    render(body.requests);
  } catch (e) { say(warn, 'bad', 'The PC does not answer. Is the phone on the shop Wi-Fi?'); }
}
document.getElementById('openChange').onclick = () => { document.getElementById('changeBox').hidden = false; };
document.getElementById('saveChange').onclick = async () => {
  const msg = document.getElementById('changeMsg'), boxes = ['current', 'new', 'repeat'].map(id => document.getElementById(id));
  try {
    await post('/api/change-password', {current: boxes[0].value, new: boxes[1].value, repeat: boxes[2].value});
    say(msg, 'ok', 'The boss password is changed.');
  } catch (e) { say(msg, 'bad', e.message); }
  boxes.forEach(b => b.value = '');
};
refresh();
setInterval(() => { if (document.visibilityState === 'visible') refresh(); }, 1500);
</script></body></html>"""


def add_page(origin: str, code: str, passkeys: bool = True) -> str:
    """Add this phone: its name, then its passkey (at the name), or the password only (at the address)."""
    how = ("The boss approves from this phone with fingerprint, face or the phone's screen lock." if passkeys else
           "At this address the phone approves with the boss password (fingerprint needs the shop's name).")
    return _head("Add this phone") + _header(origin) + """
<main><div class="card">
  <h1>Add this phone</h1>
  <p class="small">""" + html.escape(how) + """</p>
  <input id="name" value="Boss's phone" maxlength="40" aria-label="Name of this phone">
  <button class="main" id="go">Add this phone</button>
  <div id="msg" class="msg" hidden></div>
</div></main>
<script>""" + SCRIPT + """
const code = """ + json.dumps(code) + """, passkeysHere = """ + json.dumps(passkeys) + """, msg = document.getElementById('msg');
if (passkeysHere && !canPasskey()) say(msg, 'bad', 'This page is not trusted yet: install the shop certificate, then scan the QR code again.');
document.getElementById('go').onclick = async () => {
  try {
    const name = document.getElementById('name').value;
    let body;
    if (passkeysHere) {
      const options = await post('/api/add/options', {code, name});
      const cred = await navigator.credentials.create({publicKey: creation(options)});
      body = await post('/api/add/finish', {code, credential: made(cred)});
    } else {
      body = await post('/api/add/plain', {code, name});
    }
    say(msg, 'ok', 'Added: ' + body.phone + '. Now Chrome ⋮ → Add to Home screen, so the shop icon is one tap away.');
    document.getElementById('go').hidden = true;
    setTimeout(() => location.href = '/', 4000);
  } catch (e) { say(msg, 'bad', e.message || String(e)); }
};
</script></body></html>"""


def certificate_page(fingerprint: str) -> str:
    """Port 8080 (plain HTTP): the shop certificate to download and install."""
    return _head("Shop certificate") + """
<main><div class="card">
  <h1>Shop certificate</h1>
  <p>Download it, then install it as a <b>CA certificate</b> in the phone's settings
  (Security → Encryption &amp; credentials → Install a certificate → CA certificate).</p>
  <a href="/shop-ca.crt"><button class="main">Download shop-ca.crt</button></a>
  <p class="small">Check the code matches the one on the PC:<br><code style="word-break: break-all">""" + html.escape(
        fingerprint
    ) + """</code></p>
</div></main></body></html>"""
