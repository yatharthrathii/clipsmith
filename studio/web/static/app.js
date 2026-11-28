// Story Studio UI helpers: copy, job polling, segment/meta save, build, policy, upload.
let JOB = null, POLL = null;

function copyText(btn) {
  const pre = btn.parentElement.querySelector("pre");
  navigator.clipboard.writeText(pre.innerText).then(() => { btn.textContent = "copied"; setTimeout(() => btn.textContent = "copy", 1500); });
}
function toggleLog() { const l = document.getElementById("joblog"); l.hidden = !l.hidden; }

// tabs: scroll-spy (active tab = section in view)
document.addEventListener("DOMContentLoaded", () => {
  const tabs = document.querySelectorAll("#tabs a"); if (!tabs.length) return;
  const secs = [...tabs].map(a => document.querySelector(a.getAttribute("href"))).filter(Boolean);
  const mark = () => {
    let cur = secs[0];
    for (const s of secs) if (s.getBoundingClientRect().top <= 120) cur = s;
    tabs.forEach(a => a.classList.toggle("active", a.getAttribute("href") === "#" + cur.id));
  };
  document.addEventListener("scroll", mark, { passive: true }); mark();
});

async function post(url, body, json = true) {
  const r = await fetch(url, { method: "POST", headers: json ? { "Content-Type": "application/json" } : {}, body: body ? (json ? JSON.stringify(body) : body) : undefined });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) { alert(data.error || data.detail || ("Error " + r.status)); return null; }
  if (data.job) watchJob(data.job);
  return data;
}

function watchJob(id) {
  JOB = id;
  const bar = document.getElementById("jobbar"); bar.hidden = false;
  document.getElementById("joblog").hidden = false;
  clearInterval(POLL);
  POLL = setInterval(async () => {
    const j = await (await fetch("/jobs/" + id)).json();
    document.getElementById("joblabel").textContent = j.label;
    const st = document.getElementById("jobstatus"); st.textContent = j.status; st.className = "st " + j.status;
    const log = document.getElementById("joblog"); log.textContent = j.log.join("\n"); log.scrollTop = log.scrollHeight;
    if (j.status !== "running") { clearInterval(POLL); if (j.status === "done") setTimeout(() => location.reload(), 800); }
  }, 1000);
}

function sim(action) {
  const fd = new FormData();
  fd.append("action", action);
  fd.append("script", document.getElementById("sim_script").value);
  fd.append("quality", document.getElementById("sim_quality").value);
  fd.append("shots", document.getElementById("sim_shots").value);
  if (action === "render" && !confirm("Render clips? Final quality can take 30 to 70 min (the log will appear above).")) return;
  post(`/s/${SLUG}/p/${N}/sim`, fd, false);
}
async function sheet() { const r = await post(`/s/${SLUG}/p/${N}/sheet`); if (r) location.reload(); }
async function phoneSheet() { const r = await post(`/s/${SLUG}/p/${N}/phone-sheet`); if (r) location.reload(); }
async function hookCheck() { const r = await post(`/s/${SLUG}/p/${N}/hookcheck`); if (r) location.reload(); }
function reviewClips() { post(`/s/${SLUG}/p/${N}/review-clips`); }
function relabel() {
  if (!confirm("Re-extract labels + frame-sync sound? Blender runs for ~1 min without rendering. Click Build afterwards.")) return;
  post(`/s/${SLUG}/p/${N}/relabel`, new FormData(), false);
}

function build(mode) { const fd = new FormData(); fd.append("mode", mode); post(`/s/${SLUG}/p/${N}/build`, fd, false); }

async function runPolicy() {
  const rep = await post(`/s/${SLUG}/p/${N}/policy`);
  if (rep) location.reload();
}

function num(v) { const x = parseFloat(v); return isNaN(x) ? null : x; }

async function saveSeg(id) {
  const tr = document.querySelector(`tr[data-id="${id}"]`);
  const g = k => tr.querySelector(`[data-k="${k}"]`);
  const body = {
    image: g("image").value || null, clip: g("clip").value || null,
    zoom: [num(g("zoom0").value), num(g("zoom1").value)], focus: [num(g("focus0").value), num(g("focus1").value)],
  };
  if (!g("dur").disabled) body.dur = num(g("dur").value);
  try { body.fx = JSON.parse(g("fx").value || "{}"); } catch (e) { alert("Invalid fx JSON"); return; }
  const r = await post(`/s/${SLUG}/p/${N}/segment/${id}`, body);
  if (r) { tr.style.outline = "1px solid #3ddc84"; setTimeout(() => tr.style.outline = "", 800); }
}

async function saveMeta() {
  const v = id => document.getElementById(id).value;
  const r = await post(`/s/${SLUG}/p/${N}/meta`, { new_event: v("m_new"), end_question: v("m_end"), hook: v("m_hook"), title_until: num(v("m_title_until")) });
  if (r) location.reload();
}

async function saveUpload() {
  const r = await post(`/s/${SLUG}/p/${N}/meta`, { upload: {
    title: document.getElementById("u_title").value, description: document.getElementById("u_desc").value,
    synthetic_label: document.getElementById("u_syn").checked, made_for_kids: document.getElementById("u_kids").checked } });
  if (r) location.reload();
}

async function ytUpload() {
  const fd = new FormData();
  fd.append("when", document.getElementById("u_when").value);
  fd.append("at", document.getElementById("u_at").value);
  fd.append("force", document.getElementById("u_force").checked ? "1" : "0");
  if (!confirm("Upload to YouTube (private/scheduled)? Have you read the Policy Guard card?")) return;
  post(`/s/${SLUG}/p/${N}/yt-upload`, fd, false);
}

function _v(id) { const e = document.getElementById(id); return e ? e.value.trim() : ""; }
function ttsRun() {
  const voice = _v("v_voice"), only = _v("v_only"), force = document.getElementById("v_force").checked;
  if (voice && !only && !confirm(`Switch ALL TTS lines of this part to '${voice}'? (Your own recordings are not touched; the old audio stays available in takes.)`)) return;
  if (force && !confirm("Regenerating uses new credits. Continue?")) return;
  post(`/s/${SLUG}/p/${N}/tts`, { voice, only, force });
}
function voiceCompare() {
  const only = _v("v_only"), voice = _v("v_voice");
  if (!only && !confirm("No lines given: the WHOLE part will be generated in every voice (ElevenLabs ~1 credit/character). Listing one or two lines is cheaper. Continue anyway?")) return;
  post(`/s/${SLUG}/p/${N}/voice-compare`, { only, voices: voice });
}
function voiceStt() { post(`/s/${SLUG}/p/${N}/voice-stt`, { only: _v("v_only") }); }
async function useTake(take, only) {
  const r = await post(`/s/${SLUG}/p/${N}/voice-use`, { take, only });
  if (r) { if (r.errors && r.errors.length) alert(r.errors.join("\n")); location.reload(); }
  return false;
}
async function setPartVoice(v) { const r = await post(`/s/${SLUG}/p/${N}/meta`, { voice: v || null }); if (r) location.reload(); }
let TAKE_AUDIO = null;
function playTake(btn, url) {
  const same = TAKE_AUDIO && TAKE_AUDIO._btn === btn;
  if (TAKE_AUDIO) { TAKE_AUDIO.pause(); TAKE_AUDIO = null; }
  if (same) return;
  TAKE_AUDIO = new Audio(url + "?t=" + Date.now()); TAKE_AUDIO._btn = btn; TAKE_AUDIO.play();
}

async function uploadTake(ev) {
  ev.preventDefault();
  const fd = new FormData(ev.target);
  const out = document.getElementById("takeout"); out.hidden = false; out.textContent = "splitting...";
  const r = await fetch(`/s/${SLUG}/p/${N}/voice-take`, { method: "POST", body: fd });
  const j = await r.json();
  out.textContent = JSON.stringify(j, null, 2);
  if (j.ok) setTimeout(() => location.reload(), 1200);
  return false;
}
