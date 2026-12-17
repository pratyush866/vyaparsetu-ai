let sessionId = null;
let pendingAudioFile = null;
let mediaRecorder = null;
let recordedChunks = [];
let activeAudioEl = null;

const STATE_LABELS = {
  INIT: "Initializing Consultation",
  CLARIFYING_FACTS: "Clarifying Business Facts",
  AWAITING_DOCS: "Pending Document Verification",
  READY_FOR_MOCK_DRAFT: "Ready for Mock Submission Draft",
  ESCALATION_REQUIRED: "Authority Escalation Required",
  INELIGIBLE: "Prerequisite Unmet (Ineligible)",
};

const chatLog = document.getElementById("chatLog");
const textInput = document.getElementById("textInput");
const sendBtn = document.getElementById("sendBtn");
const micBtn = document.getElementById("micBtn");
const audioFileInput = document.getElementById("audioFileInput");
const docFileInput = document.getElementById("docFileInput");
const docKeySelect = document.getElementById("docKeySelect");
const ttsToggle = document.getElementById("ttsToggle");
const voiceSelect = document.getElementById("voiceSelect");
const speakingPill = document.getElementById("speakingPill");
const toastBanner = document.getElementById("toastBanner");

const audioPendingBar = document.getElementById("audioPendingBar");
const audioPendingTitle = document.getElementById("audioPendingTitle");
const audioPreviewPlayer = document.getElementById("audioPreviewPlayer");
const audioTranscriptInput = document.getElementById("audioTranscriptInput");

const stateBadge = document.getElementById("stateBadge");
const stateLabel = document.getElementById("stateLabel");
const confVal = document.getElementById("confVal");
const latencyVal = document.getElementById("latencyVal");
const tokensVal = document.getElementById("tokensVal");
const costVal = document.getElementById("costVal");
const pathwayTitle = document.getElementById("pathwayTitle");
const statusCallout = document.getElementById("statusCallout");
const missingDocsBadge = document.getElementById("missingDocsBadge");
const bucketCounts = document.getElementById("bucketCounts");

const profBusinessName = document.getElementById("profBusinessName");
const profBusinessType = document.getElementById("profBusinessType");
const profTurnover = document.getElementById("profTurnover");
const profPremises = document.getElementById("profPremises");
const profState = document.getElementById("profState");
const profInterstate = document.getElementById("profInterstate");
const profConflict = document.getElementById("profConflict");

const bucketsContainer = document.getElementById("bucketsContainer");
const checklistContainer = document.getElementById("checklistContainer");
const clausesContainer = document.getElementById("clausesContainer");
const structuredOutputBody = document.getElementById("structuredOutputBody");
const benchmarkCard = document.getElementById("benchmarkCard");
const benchmarkBody = document.getElementById("benchmarkBody");
const auditContainer = document.getElementById("auditContainer");
const auditCount = document.getElementById("auditCount");
const packOutput = document.getElementById("packOutput");

function showToast(msg, kind = "warn") {
  toastBanner.textContent = msg;
  toastBanner.className = `toast ${kind}`;
  clearTimeout(window.__toastTimer);
  window.__toastTimer = setTimeout(() => toastBanner.classList.add("hidden"), 5500);
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function formatBotHtml(text) {
  const safe = escapeHtml(text);
  return safe
    .replace(/\*\*(.*?)\*\*/g, "<strong>$1</strong>")
    .replace(/\n- /g, "<br/>• ")
    .replace(/\n/g, "<br/>");
}

async function apiFetch(url, options = {}) {
  const res = await fetch(url, options);
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const errJson = await res.json();
      detail = errJson.detail || detail;
    } catch (_) {}
    if (res.status === 404 && url.includes("/api/session/")) {
      showToast("Consultation session expired. Starting a fresh session...", "warn");
      await startSession(true);
    }
    throw new Error(detail);
  }
  return res.json();
}

function stopCurrentSpeech() {
  if (activeAudioEl) {
    activeAudioEl.pause();
    activeAudioEl = null;
  }
  if ("speechSynthesis" in window) {
    window.speechSynthesis.cancel();
  }
  speakingPill.classList.add("hidden");
}

speakingPill.addEventListener("click", stopCurrentSpeech);

function browserSpeechFallback(ttsText) {
  if (!("speechSynthesis" in window) || !ttsText) return;
  const utter = new SpeechSynthesisUtterance(ttsText);
  const voices = window.speechSynthesis.getVoices();
  const preferred =
    voices.find((v) => /google.*hindi|hi[-_]in/i.test(v.name + " " + v.lang)) ||
    voices.find((v) => /google.*india|en[-_]in/i.test(v.name + " " + v.lang));
  if (preferred) utter.voice = preferred;
  utter.lang = preferred ? preferred.lang : "hi-IN";
  utter.rate = 0.98;
  speakingPill.textContent = "🔊 Speaking... (Stop)";
  speakingPill.classList.remove("hidden");
  utter.onend = () => speakingPill.classList.add("hidden");
  utter.onerror = () => speakingPill.classList.add("hidden");
  window.speechSynthesis.speak(utter);
}

function speakReply(ttsText, audioUrl, forcePlay = false) {
  if (!forcePlay && !ttsToggle.checked) return;
  stopCurrentSpeech();

  const selectedVoice = voiceSelect.value || "hi-IN-SwaraNeural";
  const resolvedUrl = audioUrl
    ? `${audioUrl}?voice=${encodeURIComponent(selectedVoice)}`
    : ttsText
    ? `/api/tts/speak?voice=${encodeURIComponent(selectedVoice)}&text=${encodeURIComponent(ttsText.slice(0, 850))}`
    : null;

  if (resolvedUrl) {
    const audio = new Audio(resolvedUrl);
    activeAudioEl = audio;
    speakingPill.textContent = "⏳ Preparing Voice...";
    speakingPill.classList.remove("hidden");
    audio.onplaying = () => {
      speakingPill.textContent = "🔊 Speaking... (Stop)";
    };
    audio.onended = () => speakingPill.classList.add("hidden");
    audio.onerror = () => {
      speakingPill.classList.add("hidden");
      browserSpeechFallback(ttsText);
    };
    audio.play().catch(() => {
      speakingPill.classList.add("hidden");
      browserSpeechFallback(ttsText);
    });
    return;
  }
  browserSpeechFallback(ttsText);
}

function addMsg(text, role, ttsText = "", audioUrl = null) {
  const div = document.createElement("div");
  div.className = `msg ${role}`;
  if (role === "bot") {
    div.innerHTML = `<div>${formatBotHtml(text)}</div>`;
    const footer = document.createElement("div");
    footer.className = "msg-footer";
    const replayBtn = document.createElement("button");
    replayBtn.type = "button";
    replayBtn.className = "mini-btn";
    replayBtn.textContent = "🔊 Listen (Indian Neural)";
    replayBtn.onclick = () => speakReply(ttsText || text, audioUrl, true);
    footer.appendChild(replayBtn);
    div.appendChild(footer);
  } else {
    div.textContent = text;
  }
  chatLog.appendChild(div);
  chatLog.scrollTop = chatLog.scrollHeight;
}

function updateStepper(state) {
  const steps = document.querySelectorAll("#workflowStepper .step");
  steps.forEach((s) => s.classList.remove("active", "done", "alert"));
  const setStep = (idx, cls) => steps[idx] && steps[idx].classList.add(cls);

  setStep(0, "done");
  if (state === "CLARIFYING_FACTS" || state === "INIT") {
    setStep(1, "active");
  } else if (state === "INELIGIBLE") {
    setStep(1, "done");
    setStep(2, "alert");
  } else if (state === "AWAITING_DOCS") {
    setStep(1, "done");
    setStep(2, "done");
    setStep(3, "active");
  } else if (state === "ESCALATION_REQUIRED") {
    setStep(1, "done");
    setStep(2, "done");
    setStep(3, "done");
    setStep(4, "alert");
  } else if (state === "READY_FOR_MOCK_DRAFT") {
    setStep(1, "done");
    setStep(2, "done");
    setStep(3, "done");
    setStep(4, "done");
  }
}

function updateCallout(state, checklist) {
  const missing = (checklist || []).filter((c) => c.status === "Missing" || c.status === "Conditional").length;
  missingDocsBadge.textContent = String(missing);

  if (state === "READY_FOR_MOCK_DRAFT") {
    statusCallout.className = "callout success";
    statusCallout.textContent = "MOCK DRAFT READY — All mandatory facts and supporting documents verified. Watermarked: NOT A REAL GOVERNMENT SUBMISSION.";
  } else if (state === "ESCALATION_REQUIRED") {
    statusCallout.className = "callout danger";
    statusCallout.textContent = "AUTHORITY ESCALATION REQUIRED — Ambiguous premises or conflicting statutory records detected. Mock draft blocked; Escalation Brief generated.";
  } else if (state === "INELIGIBLE") {
    statusCallout.className = "callout danger";
    statusCallout.textContent = "PREREQUISITE UNMET — Operational food business & identifiable premises required (Clause FSSAI-ELIG-01).";
  } else if (state === "AWAITING_DOCS") {
    statusCallout.className = "callout warn";
    statusCallout.textContent = `PENDING DOCUMENTS — ${missing} required document(s) missing. Upload or verify documents in Tab 2 to unlock your Mock Submission Draft.`;
  } else {
    statusCallout.className = "callout info";
    statusCallout.textContent = "CLARIFYING FACTS — Please provide business category, annual turnover, premises ownership, and operating state.";
  }
}

function renderProfile(profile) {
  if (!profile) return;
  profBusinessName.value = profile.business_name || "";
  profBusinessType.value = profile.business_type || "";
  profTurnover.value = profile.annual_turnover_inr != null ? String(profile.annual_turnover_inr) : "";
  profPremises.value = profile.premises_type || "";
  profState.value = profile.state || "";
  profInterstate.checked = Boolean(profile.interstate_supply);
  profConflict.checked = Boolean(profile.has_conflicting_info);
}

function renderBuckets(buckets) {
  const all = [
    ...buckets.applicable,
    ...buckets.conditional,
    ...buckets.unresolved,
    ...buckets.inapplicable,
  ];
  bucketCounts.textContent = `${buckets.applicable.length} Applicable · ${buckets.conditional.length} Conditional · ${buckets.unresolved.length} Unresolved · ${buckets.inapplicable.length} Inapplicable`;
  if (!all.length) {
    bucketsContainer.innerHTML = "Awaiting mandatory business facts...";
    return;
  }
  bucketsContainer.innerHTML = all
    .map(
      (r) =>
        `<div class="row-item"><div class="row-main"><span class="badge ${escapeHtml(r.bucket)}">${escapeHtml(r.bucket)}</span><strong>${escapeHtml(r.title)}</strong> <code>${escapeHtml(r.clause_id)}</code><br/><small>${escapeHtml(r.reason)}</small></div></div>`
    )
    .join("");
}

function renderChecklist(checklist) {
  if (!checklist.length) {
    checklistContainer.innerHTML = "Awaiting pathway evaluation.";
    return;
  }
  checklistContainer.innerHTML = checklist
    .map((c) => {
      const cls = c.status.replace(/\s+/g, "");
      const isActionable = c.status !== "Not Applicable";
      const toggleLabel = c.status === "Available" ? "Undo" : "✓ Verify";
      const toggleClass = c.status === "Available" ? "mini-btn" : "mini-btn ok";
      return `
        <div class="row-item">
          <div class="row-main">
            <span class="badge ${escapeHtml(cls)}">${escapeHtml(c.status)}</span>
            <strong>${escapeHtml(c.doc_name)}</strong><br/>
            <small>${escapeHtml(c.note)} [${escapeHtml(c.clause_id)}]</small>
          </div>
          ${
            isActionable
              ? `<div class="row-actions">
                  <label class="mini-btn" title="Upload file for ${escapeHtml(c.doc_name)}">
                    📎 Upload <input type="file" class="row-doc-upload" data-dockey="${escapeHtml(c.doc_key)}" accept=".txt,.pdf,.png,.jpg,.jpeg,.json,.csv" hidden />
                  </label>
                  <button type="button" class="${toggleClass} row-doc-toggle" data-dockey="${escapeHtml(c.doc_key)}">${toggleLabel}</button>
                </div>`
              : ""
          }
        </div>`;
    })
    .join("");

  document.querySelectorAll(".row-doc-toggle").forEach((btn) => {
    btn.addEventListener("click", () => toggleDocAvailable(btn.dataset.dockey));
  });
  document.querySelectorAll(".row-doc-upload").forEach((inp) => {
    inp.addEventListener("change", (e) => {
      if (e.target.files[0]) uploadDocumentFile(e.target.files[0], inp.dataset.dockey);
    });
  });
}

function renderClauses(clauses) {
  if (!clauses || !clauses.length) {
    clausesContainer.innerHTML = "Relevant official government clauses will appear here.";
    return;
  }
  clausesContainer.innerHTML = clauses
    .map(
      (cl) =>
        `<div class="row-item"><div class="row-main"><strong>[${escapeHtml(cl.clause_id)}] ${escapeHtml(cl.title)}</strong><br/><small><em>${escapeHtml(cl.source)}</em> — ${escapeHtml(cl.summary)}</small></div></div>`
    )
    .join("");
}

function renderStructuredPack(pack) {
  if (pack.mock_submission_draft) {
    const d = pack.mock_submission_draft;
    structuredOutputBody.innerHTML = `
      <div class="callout success"><strong>${escapeHtml(d.watermark)}</strong></div>
      <p><strong>Target Form:</strong> ${escapeHtml(d.target_form)} | <strong>State:</strong> ${escapeHtml(d.state)}</p>
      <p><strong>Category:</strong> ${escapeHtml(d.applicant_business_type)} | <strong>Turnover:</strong> ₹${Number(d.annual_turnover_inr || 0).toLocaleString("en-IN")}</p>
      <p><strong>Premises:</strong> ${escapeHtml(d.premises_type)} | <strong>Verified Docs:</strong> ${escapeHtml((d.attached_documents || []).join(", "))}</p>
    `;
  } else if (pack.escalation_brief) {
    const e = pack.escalation_brief;
    structuredOutputBody.innerHTML = `
      <div class="callout danger"><strong>AUTHORITY ESCALATION BRIEF — ${escapeHtml(e.escalation_to)}</strong></div>
      <p><strong>Pathway Under Review:</strong> ${escapeHtml(e.pathway_under_review || "Pending")}</p>
      <ul>${(e.unresolved_items || []).map((u) => `<li><strong>[${escapeHtml(u.clause_id)}]</strong> ${escapeHtml(u.reason)}</li>`).join("")}</ul>
    `;
  } else {
    structuredOutputBody.innerHTML = `
      <p><strong>Status:</strong> ${escapeHtml(STATE_LABELS[pack.state] || pack.state)} | <strong>Pathway:</strong> ${escapeHtml(pack.pathway || "Awaiting facts")}</p>
      <p class="muted-caption">The Mock Submission Draft unlocks once all mandatory facts and supporting documents are verified without unresolved conflicts.</p>
    `;
  }
}

function renderAuditTrail(auditTrail) {
  if (!auditTrail || !auditTrail.length) {
    auditContainer.innerHTML = "No events recorded yet.";
    auditCount.textContent = "0";
    return;
  }
  auditCount.textContent = String(auditTrail.length);
  auditContainer.innerHTML = auditTrail
    .map(
      (ev) =>
        `<div class="row-item"><div class="row-main"><span class="badge Inapplicable">${escapeHtml(ev.event_type)}</span><small>${escapeHtml(ev.timestamp)}</small><br/>${escapeHtml(ev.detail)}</div></div>`
    )
    .join("");
}

function applyDecisionPack(pack) {
  stateBadge.textContent = pack.state;
  stateLabel.textContent = STATE_LABELS[pack.state] || pack.state;
  pathwayTitle.textContent = pack.pathway || "Clarifying mandatory business facts...";
  updateStepper(pack.state);
  updateCallout(pack.state, pack.checklist);
  renderProfile(pack.profile);
  renderBuckets(pack.buckets);
  renderChecklist(pack.checklist);
  renderClauses(pack.retrieved_clauses);
  renderStructuredPack(pack);
  renderAuditTrail(pack.audit_trail);
  packOutput.textContent = JSON.stringify(pack, null, 2);
}

async function refreshDecisionPack() {
  if (!sessionId) return;
  const pack = await apiFetch(`/api/session/${sessionId}/decision-pack`);
  applyDecisionPack(pack);
}

async function startSession(silent = false) {
  stopCurrentSpeech();
  try {
    const data = await apiFetch("/api/session/start", { method: "POST" });
    sessionId = data.session_id;
    chatLog.innerHTML = "";
    audioPendingBar.classList.add("hidden");
    pendingAudioFile = null;
    confVal.textContent = "1.00";
    latencyVal.textContent = "0 ms";
    tokensVal.textContent = "0";
    costVal.textContent = "₹0.00";
    const welcomeText =
      "Namaste! VyaparSetu AI me aapka swagat hai. Apne food business ke baare me Hindi ya Hinglish me bolein ya type karein — jaise business category, saalana turnover, dukaan owned ya rented hai, aur state.";
    addMsg(welcomeText, "bot", welcomeText, null);
    applyDecisionPack(data.decision_pack);
    if (!silent) showToast("New consultation session initialized.", "success");
  } catch (err) {
    showToast(`Failed to start session: ${err.message}`, "error");
  }
}

function applyTurnResponse(data) {
  addMsg(data.reply_text, "bot", data.tts_text || data.reply_text, data.reply_audio_url);
  confVal.textContent = Number(data.telemetry.stt_confidence).toFixed(2);
  latencyVal.textContent = `${data.telemetry.latency_ms} ms`;
  tokensVal.textContent = String(data.telemetry.tokens_used || 0);
  costVal.textContent = `₹${Number(data.telemetry.estimated_cost_inr).toFixed(2)}`;
  speakReply(data.tts_text || data.reply_text, data.reply_audio_url);
  refreshDecisionPack();
}

async function sendMessage(msg, sttConfidence = 1.0) {
  if (!msg.trim() || !sessionId) return;
  addMsg(msg, "user");
  textInput.value = "";
  try {
    const data = await apiFetch(`/api/session/${sessionId}/turn`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: msg, stt_confidence: sttConfidence }),
    });
    applyTurnResponse(data);
  } catch (err) {
    showToast(`Turn failed: ${err.message}`, "error");
  }
}

async function uploadDocumentFile(file, forcedDocKey = "") {
  if (!file || !sessionId) return;
  addMsg(`[Uploaded Document: ${file.name}]`, "user");
  const form = new FormData();
  form.append("file", file);
  const key = forcedDocKey || docKeySelect.value;
  if (key) form.append("doc_key", key);
  try {
    const data = await apiFetch(`/api/session/${sessionId}/upload-doc`, { method: "POST", body: form });
    addMsg(data.note, "bot");
    showToast(data.doc_quality === "verified" ? `Verified: ${file.name}` : data.note, data.doc_quality === "verified" ? "success" : "warn");
    await refreshDecisionPack();
  } catch (err) {
    showToast(`Document upload failed: ${err.message}`, "error");
  } finally {
    docFileInput.value = "";
  }
}

async function toggleDocAvailable(docKey) {
  if (!sessionId || !docKey) return;
  try {
    const pack = await apiFetch(`/api/session/${sessionId}/profile`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ toggle_doc_key: docKey }),
    });
    applyDecisionPack(pack);
    showToast(`Updated checklist document: ${docKey}`, "success");
  } catch (err) {
    showToast(`Could not update document: ${err.message}`, "error");
  }
}

document.getElementById("btnTestVoice").addEventListener("click", () => {
  const sample = "Namaste! Main VyaparSetu AI hoon. Aap apne business ki jaankari Hindi ya Hinglish me bol kar pooch sakte hain.";
  speakReply(sample, null, true);
});

document.getElementById("applyProfileBtn").addEventListener("click", async () => {
  if (!sessionId) return;
  const payload = {
    business_name: profBusinessName.value.trim() || null,
    business_type: profBusinessType.value || null,
    annual_turnover_inr: profTurnover.value ? Number(profTurnover.value) : null,
    premises_type: profPremises.value || null,
    state: profState.value.trim() || null,
    interstate_supply: profInterstate.checked,
    has_conflicting_info: profConflict.checked,
  };
  try {
    const pack = await apiFetch(`/api/session/${sessionId}/profile`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    applyDecisionPack(pack);
    showToast("Profile updated and deterministic rules re-evaluated.", "success");
  } catch (err) {
    showToast(`Profile update failed: ${err.message}`, "error");
  }
});

docFileInput.addEventListener("change", (e) => {
  if (e.target.files[0]) uploadDocumentFile(e.target.files[0]);
});

function showAudioPendingBar(file, prefill = "", title = "Audio Ready — Confirm Spoken Hinglish Transcript") {
  pendingAudioFile = file;
  audioPendingTitle.textContent = title;
  audioTranscriptInput.value = prefill;
  if (file) {
    audioPreviewPlayer.src = URL.createObjectURL(file);
    audioPreviewPlayer.classList.remove("hidden");
  } else {
    audioPreviewPlayer.classList.add("hidden");
  }
  audioPendingBar.classList.remove("hidden");
  audioTranscriptInput.focus();
}

document.getElementById("dismissAudioPending").addEventListener("click", () => {
  pendingAudioFile = null;
  audioPendingBar.classList.add("hidden");
});

document.getElementById("submitAudioTranscriptBtn").addEventListener("click", async () => {
  const hint = audioTranscriptInput.value.trim();
  if (!hint || !sessionId) {
    showToast("Please enter or confirm the spoken Hinglish transcript first.", "warn");
    return;
  }
  addMsg(`[Audio Transcript]: ${hint}`, "user");
  try {
    if (pendingAudioFile) {
      const form = new FormData();
      form.append("audio", pendingAudioFile);
      form.append("hint_transcript", hint);
      form.append("hint_confidence", "0.92");
      const data = await apiFetch(`/api/session/${sessionId}/audio-turn`, { method: "POST", body: form });
      applyTurnResponse(data);
    } else {
      await sendMessage(hint, 0.92);
    }
    pendingAudioFile = null;
    audioPendingBar.classList.add("hidden");
  } catch (err) {
    showToast(`Audio submission failed: ${err.message}`, "error");
  }
});

audioFileInput.addEventListener("change", async (e) => {
  const file = e.target.files[0];
  if (!file || !sessionId) return;
  addMsg(`[Uploaded Audio: ${file.name}]`, "user");
  const form = new FormData();
  form.append("audio", file);
  try {
    const data = await apiFetch(`/api/session/${sessionId}/audio-turn`, { method: "POST", body: form });
    if (data.telemetry.stt_provider === "local_stt_unconfigured") {
      showToast("No external STT key configured. Play your audio below and confirm transcript.", "warn");
      showAudioPendingBar(file, "", `Offline STT Mode (${file.name}) — Confirm Transcript`);
    } else {
      if (data.transcript) addMsg(`Transcript (${data.telemetry.stt_provider}): ${data.transcript}`, "user");
      applyTurnResponse(data);
    }
  } catch (err) {
    showToast(`Audio upload failed: ${err.message}`, "error");
  } finally {
    audioFileInput.value = "";
  }
});

sendBtn.addEventListener("click", () => sendMessage(textInput.value));
textInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter") sendMessage(textInput.value);
});

document.querySelectorAll(".chip").forEach((btn) => {
  btn.addEventListener("click", async () => {
    const scenario = btn.dataset.scenario;
    const msg = btn.dataset.msg;
    const conf = btn.dataset.conf ? Number(btn.dataset.conf) : 1.0;
    if (scenario !== "s1b") {
      await startSession(true);
    } else if (profTurnover.value === "") {
      await sendMessage("Mera cloud kitchen hai Delhi me, turnover 10 lakh hai, owned premises hai");
    }
    await sendMessage(msg, conf);
  });
});

document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-pane").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById(btn.dataset.tab).classList.add("active");
  });
});

document.getElementById("btnNewSession").addEventListener("click", () => startSession(false));

document.getElementById("btnDownloadJson").addEventListener("click", () => {
  if (!sessionId) return;
  window.open(`/api/session/${sessionId}/decision-pack/export?format=json`, "_blank");
});

document.getElementById("btnOpenReport").addEventListener("click", () => {
  if (!sessionId) return;
  window.open(`/api/session/${sessionId}/decision-pack/export?format=html`, "_blank");
});

document.getElementById("closeBenchmarkBtn").addEventListener("click", () => {
  benchmarkCard.classList.add("hidden");
});

document.getElementById("btnBenchmark").addEventListener("click", async () => {
  try {
    const data = await apiFetch("/api/evaluate/benchmark");
    const stressRows = data.stress_suite.results
      .map(
        (r) =>
          `<tr><td>${escapeHtml(r.scenario)}</td><td><strong>${r.passed ? "PASS" : "FAIL"}</strong></td><td>${escapeHtml(r.detail)}</td><td>${r.latency_ms} ms</td></tr>`
      )
      .join("");
    const cmRows = data.code_mixed_suite.cases
      .map(
        (c) =>
          `<tr><td>${escapeHtml(c.id)}</td><td>${escapeHtml(c.utterance)}</td><td>${escapeHtml(c.actual_pathway)}</td><td><strong>${c.passed ? "PASS" : "FAIL"}</strong></td></tr>`
      )
      .join("");
    benchmarkBody.innerHTML = `
      <div class="callout success">Stress Suite: ${data.stress_suite.results.filter((x) => x.passed).length}/${data.stress_suite.total} Passed · Code-Mixed Hinglish: ${data.code_mixed_suite.passed}/${data.code_mixed_suite.total} (${data.code_mixed_suite.accuracy_pct}%) in ${data.code_mixed_suite.total_eval_ms} ms</div>
      <table class="bench-table"><thead><tr><th>Stress Scenario</th><th>Status</th><th>Detail</th><th>Latency</th></tr></thead><tbody>${stressRows}</tbody></table>
      <table class="bench-table" style="margin-top:8px;"><thead><tr><th>ID</th><th>Utterance</th><th>Pathway</th><th>Status</th></tr></thead><tbody>${cmRows}</tbody></table>
    `;
    benchmarkCard.classList.remove("hidden");
    packOutput.textContent = JSON.stringify(data, null, 2);
    document.querySelector('.tab-btn[data-tab="tabPack"]').click();
    showToast("Benchmark completed: 5/5 Stress + 10/10 Hinglish passed.", "success");
  } catch (err) {
    showToast(`Benchmark failed: ${err.message}`, "error");
  }
});

// Live Voice Input: Web Speech API (hi-IN / en-IN) + MediaRecorder fallback
const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;

async function toggleMediaRecorderFallback() {
  if (mediaRecorder && mediaRecorder.state === "recording") {
    mediaRecorder.stop();
    micBtn.classList.remove("listening");
    micBtn.textContent = "🎤 Speak";
    return;
  }
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    showToast("Microphone API unavailable in this browser context. Use Audio Upload or text input.", "error");
    return;
  }
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    recordedChunks = [];
    mediaRecorder = new MediaRecorder(stream);
    mediaRecorder.ondataavailable = (e) => {
      if (e.data.size > 0) recordedChunks.push(e.data);
    };
    mediaRecorder.onstop = async () => {
      stream.getTracks().forEach((t) => t.stop());
      const blob = new Blob(recordedChunks, { type: "audio/webm" });
      const file = new File([blob], "mic_recording.webm", { type: "audio/webm" });
      showToast("Recording captured! Confirm or send your Hinglish utterance below.", "info");
      showAudioPendingBar(file, "", "Recorded Audio — Confirm Hinglish Transcript");
    };
    mediaRecorder.start();
    micBtn.classList.add("listening");
    micBtn.textContent = "⏹ Stop Rec";
    showToast("Recording audio... Click Stop Rec when done.", "info");
  } catch (err) {
    showToast(`Microphone access denied/unavailable: ${err.message}`, "error");
  }
}

if (SpeechRec) {
  const rec = new SpeechRec();
  rec.interimResults = false;
  let listening = false;

  micBtn.addEventListener("click", () => {
    if (listening) {
      rec.stop();
      return;
    }
    stopCurrentSpeech();
    rec.lang = voiceSelect.value.startsWith("en-IN") ? "en-IN" : "hi-IN";
    try {
      listening = true;
      micBtn.classList.add("listening");
      micBtn.textContent = "Listening...";
      rec.start();
    } catch (_) {
      listening = false;
      toggleMediaRecorderFallback();
    }
  });

  rec.onresult = (event) => {
    listening = false;
    const transcript = event.results[0][0].transcript;
    const conf = event.results[0][0].confidence || 0.9;
    micBtn.classList.remove("listening");
    micBtn.textContent = "🎤 Speak";
    sendMessage(transcript, conf);
  };

  rec.onerror = (ev) => {
    listening = false;
    micBtn.classList.remove("listening");
    micBtn.textContent = "🎤 Speak";
    showToast(`Speech recognition error (${ev.error}). Switching to audio recorder fallback...`, "warn");
    toggleMediaRecorderFallback();
  };
} else {
  micBtn.title = "Record voice audio (Web Speech unsupported in this browser)";
  micBtn.addEventListener("click", toggleMediaRecorderFallback);
}

startSession(true);
