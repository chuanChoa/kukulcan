/* ==========================================================================
   Kukulcán — Motor UI Fiel a Figma (PC + Mobile/Tablet)
   5 secciones: Inicio, Pagos, Tarjetas, Perfil, Ajustes
   (Cero emojis, Cero inline handlers, Web Audio API táctil)
   ========================================================================== */

const CYCLE_MONTHLY_FACTORS = {
  diario: 30.0,
  semanal: 30.0 / 7.0,
  quincenal: 2.0,
  mensual: 1.0,
  bimestral: 0.5,
  anual: 1.0 / 12.0,
};

/* ==========================================================================
   Motor de Sonidos Suaves (Web Audio API)
   ========================================================================== */
const SoundEngine = {
  ctx: null,
  enabled: true,

  _ensureCtx() {
    if (!this.enabled) return null;
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return null;
    if (!this.ctx) {
      this.ctx = new AudioCtx();
    }
    if (this.ctx.state === "suspended") {
      this.ctx.resume().catch(() => {});
    }
    return this.ctx;
  },

  _tone(freqStart, freqEnd, durationSec, peakGain = 0.022, type = "sine") {
    const ctx = this._ensureCtx();
    if (!ctx) return;
    try {
      const now = ctx.currentTime;
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = type;
      osc.frequency.setValueAtTime(freqStart, now);
      if (freqEnd !== freqStart) {
        osc.frequency.exponentialRampToValueAtTime(freqEnd, now + durationSec);
      }
      gain.gain.setValueAtTime(0.0001, now);
      gain.gain.linearRampToValueAtTime(peakGain, now + 0.008);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + durationSec);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now);
      osc.stop(now + durationSec + 0.01);
    } catch (_) {}
  },

  tap()     { this._tone(520, 420, 0.042, 0.02, "sine"); },
  morph()   { this._tone(360, 560, 0.09, 0.024, "triangle"); },
  open()    { this._tone(420, 620, 0.075, 0.02, "sine"); },
  close()   { this._tone(540, 350, 0.065, 0.018, "sine"); },
  success() {
    this._tone(523.25, 523.25, 0.09, 0.025, "sine");
    setTimeout(() => this._tone(659.25, 783.99, 0.13, 0.025, "sine"), 75);
  },
  warn()    { this._tone(240, 190, 0.09, 0.025, "triangle"); },
};

/* ==========================================================================
   Iconografía SVG Limpia (Sin Emojis)
   ========================================================================== */
const SVG_ICONS = {
  eye: `<svg viewBox="0 0 24 24" class="ico ico-xs" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M2 12s3.8-6.5 10-6.5S22 12 22 12s-3.8 6.5-10 6.5S2 12 2 12z"/><circle cx="12" cy="12" r="2.8"/></svg>`,
  eyeOff: `<svg viewBox="0 0 24 24" class="ico ico-xs" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 3l18 18"/><path d="M10.5 6.2A9.7 9.7 0 0 1 12 6c6.2 0 10 6 10 6a16.8 16.8 0 0 1-3.2 3.9"/><path d="M6.4 6.7C3.8 8.5 2 12 2 12s3.8 6 10 6c1.5 0 2.9-.3 4.2-.9"/></svg>`,
  qr: `<svg viewBox="0 0 24 24" class="ico ico-xs" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><path d="M14 14h3v3h-3zM18 18h3v3h-3z"/></svg>`,
  arrowUp: `<svg viewBox="0 0 24 24" class="ico ico-xs" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><line x1="12" y1="19" x2="12" y2="5"/><polyline points="6 11 12 5 18 11"/></svg>`,
  refresh: `<svg viewBox="0 0 24 24" class="ico ico-xs" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><polyline points="23 4 23 10 17 10"/><path d="M20.5 15a8.5 8.5 0 1 1-2.1-8.8L23 10"/></svg>`,
  trash: `<svg viewBox="0 0 24 24" class="ico ico-xs" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14H6L5 6"/><path d="M9 6V4h6v2"/></svg>`,
  arrowDownLeft: `<svg viewBox="0 0 24 24" class="ico ico-sm" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><line x1="17" y1="7" x2="7" y2="17"/><polyline points="15 17 7 17 7 9"/></svg>`,
  musicWave: `<svg viewBox="0 0 24 24" class="ico ico-sm" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round"><path d="M5 9.5c4.5-1.5 9.5-1.2 14 .8"/><path d="M6.5 13c3.8-1 7.8-.8 11 .7"/><path d="M8 16.5c2.8-.6 5.6-.4 8 .5"/></svg>`,
  homeRoof: `<svg viewBox="0 0 24 24" class="ico ico-sm" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M3 10.5L12 3l9 7.5"/><path d="M6 10v10h12V10"/><path d="M10 20v-4.5h4V20"/></svg>`,
  bolt: `<svg viewBox="0 0 24 24" class="ico ico-sm" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="13 2 4 14 11 14 10 22 20 10 13 10 13 2"/></svg>`,
  tvPlay: `<svg viewBox="0 0 24 24" class="ico ico-sm" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="5" width="18" height="14" rx="2.5"/><polygon points="10 9.5 15.5 12 10 14.5 10 9.5"/></svg>`,
  droplet: `<svg viewBox="0 0 24 24" class="ico ico-sm" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2.5C12 2.5 6 9.5 6 14a6 6 0 0 0 12 0c0-4.5-6-11.5-6-11.5z"/></svg>`,
  wifi: `<svg viewBox="0 0 24 24" class="ico ico-sm" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5a10 10 0 0 1 14 0"/><path d="M8.5 16a5 5 0 0 1 7 0"/><circle cx="12" cy="19.5" r="1" fill="currentColor"/></svg>`,
};

const PROFILE_AVATARS = {
  kukulcan: { label: "Kukulcán", src: "/assets/avatars/kukulcan.jpg" },
  jaguar: { label: "Jaguar", src: "/assets/avatars/jaguar.jpg" },
  tlaloc: { label: "Tláloc", src: "/assets/avatars/tlaloc.jpg" },
};

function getProfileAvatarKey(rawKey, customData = "") {
  if (rawKey === "custom" && customData) return "custom";
  return PROFILE_AVATARS[rawKey] ? rawKey : "kukulcan";
}

function getProfileAvatarHtml(rawKey, customData = "") {
  const key = getProfileAvatarKey(rawKey, customData);
  if (key === "custom" && customData) {
    return `<img src="${esc(customData)}" alt="Tu foto de perfil" class="avatar-photo-img" />`;
  }
  const av = PROFILE_AVATARS[key];
  return `<img src="${av.src}" alt="Foto de perfil ${esc(av.label)}" class="avatar-photo-img" />`;
}

function resizeAvatarImageFile(file) {
  return new Promise((resolve, reject) => {
    if (!file || !/^image\/(jpeg|jpg|png|webp)$/i.test(file.type || "")) {
      reject(new Error("Selecciona una imagen en formato JPG, PNG o WebP."));
      return;
    }
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("No se pudo leer la imagen seleccionada."));
    reader.onload = () => {
      const img = new Image();
      img.onerror = () => reject(new Error("El archivo no es una imagen válida."));
      img.onload = () => {
        const size = 320;
        const canvas = document.createElement("canvas");
        canvas.width = size;
        canvas.height = size;
        const ctx = canvas.getContext("2d");
        const side = Math.min(img.width, img.height);
        const sx = Math.round((img.width - side) / 2);
        const sy = Math.round((img.height - side) / 2);
        ctx.drawImage(img, sx, sy, side, side, 0, 0, size, size);
        const dataUrl = canvas.toDataURL("image/jpeg", 0.85);
        resolve(dataUrl);
      };
      img.src = reader.result;
    };
    reader.readAsDataURL(file);
  });
}

function getBrandMarkHtml(item) {
  const n = `${item.name || ""} ${item.service_subtype || ""}`.toLowerCase();
  const logoBadge = (src, bg, alt) =>
    `<div class="brand-monogram has-logo" style="background:${bg}"><img src="${src}" alt="${esc(alt)}" loading="lazy" /></div>`;

  if (n.includes("música") || n.includes("musica") || n.includes("audio")) {
    return logoBadge("/assets/logos/musica.svg", "#0F9D58", "Música");
  }
  if (n.includes("streaming") || n.includes("video") || n.includes("cine") || n.includes("tv")) {
    return logoBadge("/assets/logos/streaming.svg", "#E11D48", "Streaming");
  }
  if (n.includes("agua")) return logoBadge("/assets/logos/agua.svg", "#0284C7", "Agua");
  if (n.includes("luz") || n.includes("electric")) return logoBadge("/assets/logos/luz.svg", "#D97706", "Luz");
  if (n.includes("internet") || n.includes("wifi") || n.includes("fibra")) {
    return logoBadge("/assets/logos/internet.svg", "#4F46E5", "Internet");
  }
  if (n.includes("gas")) return logoBadge("/assets/logos/gas.svg", "#EA580C", "Gas");
  if (n.includes("comida") || n.includes("despensa")) {
    return logoBadge("/assets/logos/comida.svg", "#B45309", "Comida");
  }
  if (item.category === "renta" || n.includes("renta") || n.includes("vivienda")) {
    return logoBadge("/assets/logos/renta.svg", "#06543E", "Renta");
  }
  if (item.category === "suscripcion") {
    return logoBadge("/assets/logos/streaming.svg", "#06543E", "Suscripción");
  }
  if (item.category === "servicio") {
    return logoBadge("/assets/logos/luz.svg", "#06543E", "Servicio");
  }

  const ch = (item.name || "S").trim().charAt(0).toUpperCase();
  return `<div class="brand-monogram">${esc(ch)}</div>`;
}

function getCardThreeShapesSvg(cardColor) {
  const fillMap = {
    jade: "#06543E",
    emerald: "#249B79",
    terracotta: "#9C3D26",
    obsidian: "#141A18",
    slate: "#364540",
    violet: "#6B4EE6",
    gold: "#C88A1E",
    sky: "#1D7AFC",
    cream: "#C24B29",
  };
  const shapeFill = fillMap[cardColor] || "#06543E";
  return `
    <svg viewBox="0 0 210 80" class="geo-three-shapes" aria-hidden="true">
      <path d="M 46 6 A 34 34 0 0 0 46 74 Z" fill="${shapeFill}"/>
      <path d="M 96 6 A 34 34 0 0 0 96 74 Z" fill="${shapeFill}"/>
      <circle cx="152" cy="40" r="34" fill="${shapeFill}"/>
    </svg>
  `;
}

/* ==========================================================================
   Estado Global de la Aplicación
   ========================================================================== */
const state = {
  currentUser: null,
  authMode: "login",
  profile: {
    display_name: "Usuario",
    avatar_emoji: "kukulcan",
    avatar_custom_data: "",
    public_user_id: "",
    bio_goal: "Ahorro diario sin recargos",
    phone: "",
    plan_mode: "pluma",
    serpiente_seed: 4207,
    hide_balance: false,
    sound_enabled: true,
    ranking_criterion: "mas_caras",
  },
  pendingCustomAvatar: null,
  pendingAvatarKey: null,
  social: null,
  friends: [],
  activeFriendModalUid: null,
  summary: null,
  encryptionStatus: null,
  accounts: [],
  subscriptions: [],
  carouselSubscriptions: [],
  templates: [],
  recentContributions: [],
  recentWebhooks: [],
  peyStatus: null,
  activePaymentFilter: "todos",
  activeScopeFilter: "all",
  pagosViewMode: "grid",
  activeTemplateBrand: null,
  selectedTemplateId: null,
  templatesExpanded: true,
  selectedAccountId: null,
  activeCodiRequest: null,
  pendingPlanAllocations: [],
  pendingReturnToCodi: false,
  pollTimer: null,
  pendingConfirmCallback: null,
  tour: {
    active: false,
    stepIndex: 0,
    interactedCurrentStep: false,
    userDragged: false,
    cleanupFn: null,
  },
};

const fmtMXN = (val) =>
  new Intl.NumberFormat("es-MX", {
    style: "currency",
    currency: "MXN",
    minimumFractionDigits: 2,
  }).format(Number(val || 0));

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function showToast(msg, isError = false) {
  const el = document.getElementById("toastPill");
  el.textContent = msg;
  el.className = isError ? "toast-pill error" : "toast-pill";
  el.classList.remove("hidden");
  if (isError) SoundEngine.warn();
  clearTimeout(showToast._t);
  showToast._t = setTimeout(() => el.classList.add("hidden"), 4200);
}

async function apiFetch(url, options = {}) {
  const resp = await fetch(url, {
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  let data = {};
  try {
    data = await resp.json();
  } catch (_) {
    data = {};
  }
  if (resp.status === 401 && !url.startsWith("/api/auth/")) {
    showAuthScreen("Tu sesión expiró. Inicia sesión de nuevo.");
    throw new Error(data.error || "Sesión requerida.");
  }
  if (!resp.ok || data.ok === false) {
    throw new Error(data.error || `Error HTTP ${resp.status}`);
  }
  return data;
}

/* ==========================================================================
   Pop-up de Confirmación
   ========================================================================== */
function openConfirmDialog({ title, message, confirmLabel = "Confirmar", isDanger = false, onConfirm }) {
  SoundEngine.open();
  document.getElementById("confirmTitle").textContent = title;
  document.getElementById("confirmMessage").textContent = message;
  const okBtn = document.getElementById("btnConfirmProceed");
  okBtn.textContent = confirmLabel;
  okBtn.className = isDanger ? "dialog-btn-ok danger" : "dialog-btn-ok";
  state.pendingConfirmCallback = onConfirm;
  document.getElementById("modalConfirmAction").classList.remove("hidden");
}

function closeConfirmDialog() {
  document.getElementById("modalConfirmAction").classList.add("hidden");
  state.pendingConfirmCallback = null;
}

/* ==========================================================================
   Navegación Sincronizada (Sidebar 5 ítems PC + Barra inferior 5 ítems Móvil)
   ========================================================================== */
function switchTab(tabId, playSound = true) {
  if (playSound) SoundEngine.tap();
  document.querySelectorAll(".tab-view").forEach((sec) => {
    sec.classList.toggle("active", sec.id === tabId);
  });

  let activeIdx = 0;
  document.querySelectorAll(".nav-tab, .sidebar-nav-btn").forEach((btn) => {
    const isAct = btn.dataset.target === tabId;
    btn.classList.toggle("active", isAct);
    if (isAct && btn.dataset.index !== undefined) {
      activeIdx = parseInt(btn.dataset.index || "0", 10);
    }
  });

  const pill = document.getElementById("navMorphPill");
  if (pill) {
    pill.style.transform = `translateX(${activeIdx * 100}%)`;
  }
  window.scrollTo({ top: 0, behavior: state.tour.active ? "auto" : "smooth" });
  if (state.tour.active) {
    requestAnimationFrame(() => positionTourElements());
  }
}

/* ==========================================================================
   Renderizado de QR CoDi desde qrString (EMV / Banxico)
   ========================================================================== */
function renderQrSvg(container, qrString) {
  container.innerHTML = "";
  if (!qrString) {
    container.innerHTML =
      "<p class='micro-muted' style='text-align:center'><strong>Solicitud Push CoDi enviada.</strong><br/>Autorízala desde tu app bancaria.</p>";
    return;
  }
  if (typeof window.qrcode === "function") {
    try {
      const qr = window.qrcode(0, "M");
      qr.addData(qrString);
      qr.make();
      container.innerHTML = qr.createSvgTag({ cellSize: 4, margin: 2, scalable: true });
      const svg = container.querySelector("svg");
      if (svg) {
        svg.style.width = "204px";
        svg.style.height = "204px";
      }
      return;
    } catch (_) {}
  }
  container.innerHTML = `<textarea rows="3" readonly style="width:100%;font-size:0.72rem">${esc(qrString)}</textarea>`;
}

/* ==========================================================================
   Carga y Sincronización Global
   ========================================================================== */
async function loadDashboard() {
  try {
    const data = await apiFetch("/api/dashboard");
    applySnapshot(data);
  } catch (err) {
    showToast(err.message, true);
  }
}

function applySnapshot(data) {
  state.peyStatus = data.pey_status || state.peyStatus;
  state.profile = data.profile || state.profile;
  state.social = data.social || state.social;
  state.friends = data.friends || state.friends || [];
  state.summary = data.summary || state.summary;
  state.encryptionStatus = data.encryption_status || state.encryptionStatus;
  state.accounts = data.accounts || [];
  state.subscriptions = data.subscriptions || [];
  state.carouselSubscriptions = data.carousel_subscriptions || state.subscriptions;
  state.templates = data.templates || state.templates;
  state.recentContributions = data.recent_contributions || [];
  state.recentWebhooks = data.recent_webhooks || [];

  SoundEngine.enabled = Boolean(state.profile.sound_enabled);

  if (
    state.accounts.length &&
    !state.accounts.some((a) => a.id === state.selectedAccountId)
  ) {
    state.selectedAccountId = state.accounts[0].id;
  }

  renderChromeStatus();
  renderSection1Home();
  renderSection2Payments();
  renderSection3Cards();
  renderSection3BFriends();
  renderSection4Profile();
  renderSection5Settings();
  populateAccountSelects();
  renderBrandCarousel();
  renderTemplatesRow();

  if (
    state.activeFriendModalUid &&
    !document.getElementById("modalFriendProfile").classList.contains("hidden")
  ) {
    renderFriendProfileModalBody(state.activeFriendModalUid);
  }
  if (!document.getElementById("modalInviteGroup").classList.contains("hidden")) {
    renderInviteGroupModalContent();
  }

  if (state.tour.active) {
    requestAnimationFrame(() => positionTourElements());
  }
}

function renderChromeStatus() {
  const online = Boolean(state.peyStatus && state.peyStatus.configured);
  const sideChip = document.getElementById("sidebarPeyChip");
  const mobChip = document.getElementById("mobilePeyChip");
  if (sideChip) sideChip.classList.toggle("online", online);
  if (mobChip) mobChip.classList.toggle("online", online);

  document.querySelectorAll("#heroScopePill .scope-pill-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.scope === state.activeScopeFilter);
  });
}

/* ==========================================================================
   Cálculo Dinámico Filtrado por Scope (Todas | Individual | Grupal)
   ========================================================================== */
function getMyDailyQuota(sub) {
  if (!sub) return 0;
  const participants = Math.max(1, Number(sub.participants_count || 1));
  const isShared = Boolean(sub.is_shared || sub.subscription_group === "grupal") && participants > 1;
  if (isShared && Number(sub.recommended_today_per_person || 0) > 0) {
    return Number(sub.recommended_today_per_person);
  }
  const base = Number(sub.recommended_today || 0);
  return isShared ? Number((base / participants).toFixed(2)) : base;
}

function getScopedStats() {
  const s = state.summary;
  if (!s) return null;
  const scope = state.activeScopeFilter;

  if (scope === "individual") {
    const g = s.individual_account_summary;
    const filteredSubs = state.subscriptions.filter((x) => x.subscription_group !== "grupal");
    return {
      saved: g.saved_amount,
      target: g.target_amount,
      weekly: g.weekly_equivalent ?? Number(((g.monthly_equivalent * 7) / 30).toFixed(2)),
      progress: g.progress_percent,
      recommendedToday: g.my_recommended_today ?? g.recommended_today ?? 0,
      subs: filteredSubs,
    };
  }
  if (scope === "grupal") {
    const g = s.grupal_account_summary;
    const filteredSubs = state.subscriptions.filter((x) => x.subscription_group === "grupal");
    return {
      saved: g.saved_amount,
      target: g.target_amount,
      weekly: g.weekly_equivalent ?? Number(((g.monthly_equivalent * 7) / 30).toFixed(2)),
      progress: g.progress_percent,
      recommendedToday: g.my_recommended_today ?? g.recommended_today ?? 0,
      subs: filteredSubs,
    };
  }
  return {
    saved: s.total_saved_to_date,
    target: s.total_target_current_cycle,
    weekly: s.total_weekly_equivalent ?? Number(((s.total_monthly_equivalent * 7) / 30).toFixed(2)),
    progress: s.global_progress_percent,
    recommendedToday: s.my_recommended_today ?? s.recommended_today,
    subs: state.subscriptions,
  };
}

function buildFilteredDailyBlocks(subs) {
  if (!subs.length) return [];
  const days = [];
  const maxLen = Math.max(...subs.map((x) => (x.schedule_preview || []).length), 0);
  for (let idx = 0; idx < Math.min(14, maxLen); idx += 1) {
    let daySum = 0;
    let label = "";
    let subLabel = "";
    for (const sub of subs) {
      const prev = sub.schedule_preview || [];
      if (idx < prev.length) {
        const participants = Math.max(1, Number(sub.participants_count || 1));
        const isShared = Boolean(sub.is_shared || sub.subscription_group === "grupal") && participants > 1;
        const rawAmt = Number(prev[idx].amount || 0);
        daySum += isShared ? rawAmt / participants : rawAmt;
        if (!label) {
          label = prev[idx].label || "";
          subLabel = prev[idx].sub_label || "";
        }
      }
    }
    days.push({
      dayIndex: idx + 1,
      label,
      subLabel,
      amount: Number(daySum.toFixed(2)),
    });
  }
  return days;
}

/* ==========================================================================
   SECCIÓN 1: INICIO (REPLICA EXACTA FIGMA)
   ========================================================================== */
function renderSection1Home() {
  const s = state.summary;
  const p = state.profile;
  if (!s) return;

  const scoped = getScopedStats();
  const hidden = Boolean(p.hide_balance);

  document.getElementById("homeGreetingName").textContent = p.display_name || "Usuario";
  document.getElementById("homeAvatarIcon").innerHTML = getProfileAvatarHtml(
    p.avatar_emoji,
    p.avatar_custom_data || ""
  );

  document.getElementById("eyeIconSlot").innerHTML = hidden ? SVG_ICONS.eyeOff : SVG_ICONS.eye;
  document.getElementById("eyeLabel").textContent = hidden ? "Mostrar" : "Ocultar";

  document.getElementById("valHeroSaved").textContent = hidden ? "$••••••" : fmtMXN(scoped.saved);
  document.getElementById("valHeroWeeklyRate").textContent = hidden
    ? "$••• por semana"
    : `${fmtMXN(scoped.weekly)} por semana`;

  // Arco semicircular superior 180° grande (radio 136 -> longitud pi * 136 = 427.26)
  const pct = Math.max(0, Math.min(100, Number(scoped.progress || 0)));
  const arcLen = 427.26;
  document.getElementById("semiProgressArc").style.strokeDashoffset = String(
    (arcLen - (arcLen * pct) / 100).toFixed(2)
  );
  document.getElementById("valSemiPercent").textContent = `${Math.round(pct)}%`;
  document.getElementById("valSemiDetail").textContent = hidden
    ? "Meta oculta"
    : `${fmtMXN(scoped.saved)} de ${fmtMXN(scoped.target)}`;

  const streakDays = state.social ? state.social.streak_days : 0;
  document.getElementById("valHeroStreakNum").textContent = String(streakDays);

  // Plan diario & Tipo de pago (Pluma / Serpiente)
  const isSerp = p.plan_mode === "serpiente";
  document.getElementById("planMorphTrack").dataset.active = isSerp ? "serpiente" : "pluma";
  document.getElementById("btnPlanPluma").classList.toggle("active", !isSerp);
  document.getElementById("btnPlanSerpiente").classList.toggle("active", isSerp);
  document.getElementById("btnChangeSeed").classList.toggle("hidden", !isSerp);
  document.getElementById("lblSeedTag").textContent = `Semilla #${s.serpiente_seed}`;

  document.getElementById("valTodayRecommended").textContent = hidden
    ? "$••••"
    : fmtMXN(scoped.recommendedToday);
  document.getElementById("lblTodayPlanDesc").textContent = isSerp
    ? "*Recomendado para este día (Serpiente)"
    : "*Recomendado para este día";

  // Bloques de próximos días (omitiendo Hoy que ya se muestra a la izquierda, o mostrando si solo hay 1 día)
  const allDays = buildFilteredDailyBlocks(scoped.subs);
  const nextDays = allDays.length > 1 ? allDays.slice(1) : allDays;
  const daysEl = document.getElementById("daysCarousel");

  if (!nextDays.length) {
    daysEl.innerHTML = `
      <div class="day-color-block tone-0" style="min-width:100%">
        <span class="day-block-label">sin cuotas pendientes</span>
        <strong class="day-block-amount">$0.00</strong>
      </div>
    `;
  } else {
    daysEl.innerHTML = nextDays
      .map(
        (d, idx) => `
        <div class="day-color-block tone-${idx % 3}" title="${esc(d.label)} (${esc(d.subLabel)})">
          <div>
            <span class="day-block-label">${esc(d.label)}</span>
            <span class="day-block-sub"> ${esc(d.subLabel)}</span>
          </div>
          <strong class="day-block-amount">${hidden ? "$•••" : fmtMXN(d.amount)}</strong>
        </div>
      `
      )
      .join("");
  }

  // Carrusel rankeado de suscripciones y rentas
  document.getElementById("selectCarouselRank").value = p.ranking_criterion || "mas_caras";
  const track = document.getElementById("homeCarousel");
  const ranked = (state.carouselSubscriptions || []).filter(
    (it) => state.activeScopeFilter === "all" || it.subscription_group === state.activeScopeFilter
  );

  if (!ranked.length) {
    track.innerHTML = `
      <div class="carousel-mini-card" style="min-width:100%">
        <strong>Sin suscripciones ni rentas activas</strong>
        <span class="micro-muted">Agrega un pago periódico o carga plantillas de ejemplo de México.</span>
        <div class="inline-controls" style="margin-top:6px">
          <button type="button" class="btn-add-compact" data-action="open-add-payment">Agregar pago</button>
          <button type="button" class="btn-outline-pill" data-action="seed-demo">Cargar ejemplos México</button>
        </div>
      </div>
    `;
    return;
  }

  track.innerHTML = ranked
    .map(
      (item, idx) => `
      <article class="carousel-mini-card" data-codi-sub="${item.id}" data-codi-mode="PERSONAL">
        <div class="section-head-row" style="margin-bottom:4px">
          <div class="pay-card-title-group">
            ${getBrandMarkHtml(item)}
            <div style="min-width:0">
              <strong style="display:block;font-size:0.9rem;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${esc(
                item.name
              )}</strong>
              <span class="micro-muted">#${idx + 1} • ${esc(item.billing_cycle_label)}</span>
            </div>
          </div>
          <strong style="font-family:var(--font-display);font-size:0.86rem">${fmtMXN(item.total_amount)}</strong>
        </div>
        <div class="pay-progress-track">
          <div class="pay-progress-fill" style="width:${item.progress_percent}%"></div>
        </div>
        ${renderGroupMembersMiniHtml(item, true)}
        <div class="section-head-row" style="margin-bottom:0;font-size:0.75rem">
          <span class="micro-muted">${item.is_shared ? "Tu parte hoy" : "Hoy"}: <strong>${fmtMXN(
        getMyDailyQuota(item)
      )}</strong></span>
          <span class="micro-muted">${item.progress_percent}% • -1d: ${item.effective_days_remaining}d</span>
        </div>
      </article>
    `
    )
    .join("");
}

/* ==========================================================================
   SECCIÓN 2: PAGOS (DISEÑO FIGMA + CUADRÍCULA / LISTA)
   ========================================================================== */
function renderSection2Payments() {
  const s = state.summary;
  const hidden = Boolean(state.profile.hide_balance);

  document.getElementById("eyeIconPagosSlot").innerHTML = hidden ? SVG_ICONS.eyeOff : SVG_ICONS.eye;

  if (s) {
    document.getElementById("valSection2Monthly").textContent = hidden
      ? "$••••••"
      : fmtMXN(s.total_monthly_equivalent);
    const pend = s.pending_subscriptions_count ?? s.subscriptions_count;
    document.getElementById("valSection2Count").textContent = `${pend} pagos pendientes`;

    const indiv = s.individual_account_summary;
    const grp = s.grupal_account_summary;
    document.getElementById("valScopeIndiv").textContent = hidden ? "$••••" : fmtMXN(indiv.target_amount);
    document.getElementById("subScopeIndiv").textContent = `${indiv.count} activos • Ahorro ${fmtMXN(
      indiv.saved_amount
    )}`;

    document.getElementById("valScopeGroup").textContent = hidden ? "$••••" : fmtMXN(grp.target_amount);
    document.getElementById("subScopeGroup").textContent = `${grp.count} activos • Ahorro ${fmtMXN(
      grp.saved_amount
    )}`;
  }

  document
    .getElementById("btnFilterScopeIndiv")
    .classList.toggle("is-selected", state.activeScopeFilter === "individual");
  document
    .getElementById("btnFilterScopeGroup")
    .classList.toggle("is-selected", state.activeScopeFilter === "grupal");

  const listEl = document.getElementById("paymentsFullList");
  listEl.classList.toggle("view-grid", state.pagosViewMode === "grid");
  listEl.classList.toggle("view-list", state.pagosViewMode === "list");
  document.getElementById("btnViewGrid").classList.toggle("active", state.pagosViewMode === "grid");
  document.getElementById("btnViewList").classList.toggle("active", state.pagosViewMode === "list");

  const filtered = state.subscriptions.filter((item) => {
    const matchCat =
      state.activePaymentFilter === "todos" || item.category === state.activePaymentFilter;
    const matchScope =
      state.activeScopeFilter === "all" || item.subscription_group === state.activeScopeFilter;
    return matchCat && matchScope;
  });

  if (!filtered.length) {
    listEl.innerHTML = `
      <div class="figma-card" style="text-align:center;grid-column:1/-1">
        <p class="micro-muted" style="margin:0 0 12px">No hay pagos registrados en esta vista.</p>
        <div class="inline-controls" style="justify-content:center">
          <button type="button" class="btn-add-compact" data-action="open-add-payment">Agregar pago</button>
          <button type="button" class="btn-outline-pill" data-action="seed-demo">Cargar ejemplos México</button>
        </div>
      </div>
    `;
    return;
  }

  listEl.innerHTML = filtered
    .map((item) => {
      const actionButtonsHtml = item.is_shared
        ? `
          <button type="button" class="btn-pay-apartar" data-codi-sub="${item.id}" data-codi-mode="PERSONAL">
            ${SVG_ICONS.arrowUp}<span>Pagar mi parte</span>
          </button>
          <button type="button" class="btn-pay-qr-grupal" data-codi-sub="${item.id}" data-codi-mode="COMPARTIDO">
            ${SVG_ICONS.qr}<span>QR Grupal CoDi</span>
          </button>
        `
        : `
          <button type="button" class="btn-pay-apartar" data-codi-sub="${item.id}" data-codi-mode="PERSONAL">
            ${SVG_ICONS.arrowUp}<span>Pagar con CoDi</span>
          </button>
        `;

      return `
        <article class="pay-card" data-sub-card="${item.id}">
          <div class="pay-card-head">
            <div class="pay-card-title-group">
              ${getBrandMarkHtml(item)}
              <div style="min-width:0">
                <h4 class="pay-card-title">${esc(item.name)}</h4>
                <span class="pay-card-sub">${esc(item.sharing_label)} • ${esc(item.billing_cycle_label)}</span>
              </div>
            </div>
            <div class="pay-card-amounts">
              <span class="pay-card-total">${hidden ? "$••••" : fmtMXN(item.total_amount)}</span>
              <span class="pay-card-saved">Ahorro: ${hidden ? "$•••" : fmtMXN(item.saved_amount)}</span>
            </div>
          </div>

          <div class="pay-progress-track">
            <div class="pay-progress-fill" style="width:${item.progress_percent}%"></div>
          </div>

          ${renderGroupMembersMiniHtml(item, false)}

          <div class="pay-meta-grid">
            <div class="pay-meta-col">
              <div>Cuenta: <strong>${esc(item.account_alias)}</strong></div>
              <div>Cobro: <strong>${esc(item.next_due_date)}</strong></div>
              <div>Personas: <strong>${
                item.subscription_group === "grupal"
                  ? `${(item.group_members || []).length} de ${Math.max(2, Number(item.participants_count || 2))}`
                  : "1 (Individual)"
              }</strong></div>
            </div>
            <div class="pay-meta-col pay-meta-col-right">
              <div class="pay-meta-today-line">${
                item.is_shared
                  ? `Tu parte hoy: <strong>${fmtMXN(getMyDailyQuota(item))}</strong>`
                  : `Hoy: <strong>${fmtMXN(item.recommended_today)}</strong>`
              }</div>
              ${
                item.is_shared
                  ? `<div class="micro-muted">Grupo hoy: <strong>${fmtMXN(item.recommended_today)}</strong></div>`
                  : ""
              }
              <div>Límite (-1d): <strong>${esc(item.effective_cutoff_date)}</strong></div>
              <div>Avance: <strong>${item.progress_percent}%</strong></div>
            </div>
          </div>

          <div class="pay-actions-row">
            ${actionButtonsHtml}
            <button type="button" class="btn-icon-sq" data-advance-sub="${item.id}" data-sub-name="${esc(
        item.name
      )}" aria-label="Siguiente ciclo" title="Siguiente ciclo">
              ${SVG_ICONS.refresh}
            </button>
            <button type="button" class="btn-icon-sq danger" data-delete-sub="${item.id}" data-sub-name="${esc(
        item.name
      )}" aria-label="Eliminar pago" title="Eliminar">
              ${SVG_ICONS.trash}
            </button>
          </div>
        </article>
      `;
    })
    .join("");
}

/* ==========================================================================
   SECCIÓN 3: TARJETAS, FONDOS CODI E HISTORIAL DE MOVIMIENTOS
   ========================================================================== */
function renderSection3Cards() {
  const s = state.summary;
  const hidden = Boolean(state.profile.hide_balance);

  if (s) {
    document.getElementById("valSection3Saved").textContent = hidden
      ? "$••••••"
      : fmtMXN(s.total_saved_current_cycle);
  }

  const accounts = (s && s.by_account) || [];
  document.getElementById("valAccountsCountLabel").textContent = `${accounts.length} fondo(s)`;

  const unlinkedAcc = accounts.find((a) => !a.is_bank_linked);
  const guideBanner = document.getElementById("bankOnboardingBanner");
  if (guideBanner) {
    guideBanner.classList.toggle("hidden", !unlinkedAcc);
  }

  const cardsEl = document.getElementById("cardsCascadeStack");
  const detailEl = document.getElementById("selectedCardDetail");

  if (!accounts.length) {
    cardsEl.innerHTML = "<p class='micro-muted'>Aún no has agregado tarjetas ni fondos.</p>";
    detailEl.innerHTML = "";
    return;
  }

  const activeAcc = accounts.find((a) => a.account_id === state.selectedAccountId) || accounts[0];
  state.selectedAccountId = activeAcc.account_id;

  cardsEl.innerHTML = accounts
    .map((acc) => {
      const isSelected = acc.account_id === activeAcc.account_id;
      const scopeLabel = acc.account_scope === "grupal" ? "Fondo Grupal" : "Fondo Personal";
      const bankBadge = acc.is_bank_linked
        ? `<span class="bank-status-pill linked">Banco vinculado</span>`
        : `<span class="bank-status-pill pending">Pendiente de banco</span>`;
      return `
        <div class="wallet-card-item card-swatch-${esc(acc.card_color || "jade")} ${
        isSelected ? "selected" : ""
      }" data-select-card="${acc.account_id}">
          <div class="wallet-card-top">
            <span class="wallet-scope-badge">${scopeLabel}</span>
            ${bankBadge}
          </div>
          <div>
            <strong style="display:block;font-size:0.95rem">${esc(acc.alias)}</strong>
            <div class="wallet-card-balance">${hidden ? "$••••" : fmtMXN(acc.saved_amount)}</div>
          </div>
          <div class="wallet-card-bottom">
            <span>${esc(acc.bank_name)}</span>
            <span>${esc(acc.masked_clabe)}</span>
          </div>
        </div>
      `;
    })
    .join("");

  const linkedSubs = state.subscriptions.filter(
    (sub) => sub.destination_account_id === activeAcc.account_id
  );
  const statusHuman = activeAcc.is_bank_linked
    ? "Cuenta bancaria conectada"
    : "Vincula tu banco para recibir ahorros";

  detailEl.innerHTML = `
    <div class="section-head-row" style="margin-bottom:4px">
      <div>
        <h3 class="section-subtitle">${esc(activeAcc.alias)}</h3>
        <span class="micro-muted">${esc(activeAcc.bank_name)} • ${statusHuman}</span>
      </div>
      ${getCardThreeShapesSvg(activeAcc.card_color)}
    </div>

    <div class="detail-kv-grid">
      <div><span>Tipo de fondo</span><strong>${
        activeAcc.account_scope === "grupal" ? "Fondo Grupal" : "Fondo Personal"
      }</strong></div>
      <div><span>Cuenta vinculada</span><strong>${esc(activeAcc.masked_clabe)}</strong></div>
      <div><span>Titular</span><strong>${esc(activeAcc.holder_name)}</strong></div>
      <div><span>Dinero guardado</span><strong>${hidden ? "$••••" : fmtMXN(activeAcc.saved_amount)}</strong></div>
    </div>

    <div class="pay-actions-row">
      ${
        activeAcc.is_bank_linked
          ? `
            <button type="button" class="btn-pay-qr-grupal" data-deposit-account="${
              activeAcc.account_id
            }" data-account-scope="${esc(activeAcc.account_scope)}">
              ${SVG_ICONS.qr}<span>Pagar con CoDi</span>
            </button>
            <button type="button" class="btn-pay-apartar" data-link-bank="${activeAcc.account_id}">
              <span>Cambiar banco</span>
            </button>
          `
          : `
            <button type="button" class="btn-pay-qr-grupal" data-link-bank="${activeAcc.account_id}">
              <span>Vincular cuenta bancaria</span>
            </button>
          `
      }
      <button type="button" class="btn-icon-sq danger" data-delete-acc="${
        activeAcc.account_id
      }" data-acc-alias="${esc(activeAcc.alias)}" aria-label="Eliminar tarjeta" title="Eliminar">
        ${SVG_ICONS.trash}
      </button>
    </div>
  `;

  const movList = document.getElementById("walletMovementsList");
  const contribs = state.recentContributions || [];
  document.getElementById("valMovementsCount").textContent = String(contribs.length);

  if (!contribs.length) {
    movList.innerHTML =
      "<p class='micro-muted' style='margin:6px 0'>Aún no hay movimientos registrados. Realiza un aporte vía CoDi para verlo aquí.</p>";
    return;
  }

  movList.innerHTML = contribs
    .map(
      (c) => `
      <div class="movement-row">
        <div class="pay-card-title-group">
          <div class="brand-monogram">${SVG_ICONS.arrowDownLeft}</div>
          <div>
            <strong style="display:block;font-size:0.9rem">${esc(c.subscription_name)}</strong>
            <span class="micro-muted">${esc(c.contributor_label)} • ${esc((c.paid_at || "").slice(0, 10))}</span>
          </div>
        </div>
        <strong class="movement-amt">+${fmtMXN(c.amount)}</strong>
      </div>
    `
    )
    .join("");
}

/* ==========================================================================
   MINI AVATARES ("EN CHIQUITA") PARA PAGOS GRUPALES + SECCIÓN AMIGOS
   ========================================================================== */
function renderGroupMembersMiniHtml(item, compact = false) {
  if (!item || item.subscription_group !== "grupal") return "";
  const members = Array.isArray(item.group_members) ? item.group_members : [];
  if (!members.length) return "";

  const maxVisible = compact ? 4 : 5;
  const shown = members.slice(0, maxVisible);
  const extraCount = Math.max(0, members.length - maxVisible);
  const pendingCount = members.filter((m) => m.invite_status === "INVITADO").length;

  const dotsHtml = shown
    .map((m) => {
      const isInv = m.invite_status === "INVITADO";
      const label = m.is_self
        ? `${m.member_name} (Tú)`
        : `${m.member_name} • ${isInv ? "Invitación enviada" : "En el grupo"}`;
      const clickAttr = !m.is_self && m.member_user_id ? `data-open-friend="${esc(m.member_user_id)}"` : "";
      return `
        <span class="mini-avatar-dot ${isInv ? "is-invited" : ""}" title="${esc(label)}" ${clickAttr}>
          ${getProfileAvatarHtml(m.avatar_emoji, m.avatar_custom_data || "")}
        </span>`;
    })
    .join("");

  const moreHtml = extraCount > 0 ? `<span class="mini-avatar-more">+${extraCount}</span>` : "";

  if (compact) {
    return `
      <div class="carousel-mini-members">
        <div class="mini-avatar-stack">${dotsHtml}${moreHtml}</div>
        <span class="mini-members-names">${members.length} en grupo</span>
      </div>`;
  }

  const namesList = members
    .map((m) => (m.is_self ? "Tú" : m.member_name.split(" ")[0]))
    .slice(0, 3)
    .join(", ");
  const extraNames = members.length > 3 ? ` +${members.length - 3}` : "";
  const pendingBadge = pendingCount > 0 ? ` <small>(${pendingCount} inv.)</small>` : "";
  const maxPeople = Math.max(2, Number(item.participants_count || 2));
  const isFull = members.length >= maxPeople;

  return `
    <div class="group-members-mini-row">
      <div class="group-members-mini-left">
        <div class="mini-avatar-stack">${dotsHtml}${moreHtml}</div>
        <span class="mini-members-names">${esc(namesList)}${esc(extraNames)}${pendingBadge}</span>
      </div>
      <div class="inline-controls" style="gap:6px;flex-shrink:0">
        <span class="mini-capacity-pill ${isFull ? "is-full" : ""}" title="Cupo actual del pago grupal">${members.length}/${maxPeople} pers.</span>
        <button type="button" class="btn-mini-invite-plus" data-invite-sub="${item.id}" aria-label="Invitar amigo a ${esc(
    item.name
  )}" title="${isFull ? "Cupo completo — gestionar o añadir más personas" : "Invitar amigo a este grupo"}">
          <svg viewBox="0 0 24 24" class="ico ico-xs" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round">
            <line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/>
          </svg>
        </button>
      </div>
    </div>`;
}

function renderSection3BFriends() {
  const uidText = document.getElementById("amigosMyUidText");
  if (uidText) {
    uidText.textContent = `Tu ID: ${state.profile.public_user_id || "KK-000000"}`;
  }

  const friends = state.friends || [];
  const countBadge = document.getElementById("valFriendsCountBadge");
  if (countBadge) {
    countBadge.textContent = `${friends.length} amigo${friends.length === 1 ? "" : "s"}`;
  }

  const grid = document.getElementById("friendsCardsGrid");
  if (!grid) return;

  if (!friends.length) {
    grid.innerHTML = `
      <div class="figma-card" style="grid-column:1/-1;text-align:center">
        <p class="micro-muted" style="margin:0">
          Aún no tienes amigos agregados. Usa el buscador de arriba con un ID (ej. KK-20419M) para agregar a tus compañeros.
        </p>
      </div>`;
    return;
  }

  grid.innerHTML = friends
    .map((f) => {
      const groups = f.shared_groups || [];
      const groupsHtml = groups.length
        ? `<div class="friend-groups-tags">${groups
            .map(
              (g) => `
              <span class="friend-group-tag ${g.invite_status === "INVITADO" ? "pending" : ""}">
                ${esc(g.subscription_name)} • ${g.invite_status === "INVITADO" ? "Invitado" : "En grupo"}
              </span>`
            )
            .join("")}</div>`
        : `<span class="micro-muted" style="font-size:0.74rem">Sin grupos compartidos todavía</span>`;

      return `
        <article class="friend-card" data-friend-uid="${esc(f.public_user_id)}">
          <div class="friend-card-top">
            <div class="friend-card-id">
              <div class="friend-avatar-md">
                ${getProfileAvatarHtml(f.avatar_emoji, f.avatar_custom_data || "")}
              </div>
              <div style="min-width:0">
                <h4 class="friend-name">${esc(f.display_name)}</h4>
                <span class="user-id-chip">${esc(f.public_user_id)}</span>
              </div>
            </div>
            <span class="friend-streak-pill">${f.streak_days}d racha</span>
          </div>

          <p class="micro-muted" style="margin:0;font-size:0.78rem">${esc(
            f.bio_goal || "Ahorro diario sin recargos"
          )}</p>

          <div>
            <div class="section-head-row" style="margin-bottom:4px;font-size:0.73rem">
              <span class="micro-muted">Cumplimiento del mes</span>
              <strong>${f.progress_percent}%</strong>
            </div>
            <div class="pay-progress-track">
              <div class="pay-progress-fill" style="width:${Math.min(100, Math.max(0, f.progress_percent))}%"></div>
            </div>
          </div>

          ${groupsHtml}

          <div class="friend-card-actions">
            <button type="button" class="btn-outline-pill" data-view-friend="${esc(f.public_user_id)}">
              Ver perfil
            </button>
            <button type="button" class="btn-emerald-md" data-invite-friend="${esc(f.public_user_id)}">
              Invitar a grupo
            </button>
          </div>
        </article>`;
    })
    .join("");
}

function renderFriendProfileModalBody(publicUserId) {
  const friend = (state.friends || []).find(
    (f) => f.public_user_id.toUpperCase() === String(publicUserId || "").toUpperCase()
  );
  const body = document.getElementById("friendProfileBody");
  const titleEl = document.getElementById("friendModalHeading");
  if (!friend || !body) return;

  if (titleEl) titleEl.textContent = `Perfil de ${friend.display_name}`;

  const weekHtml = (friend.week_strip || [])
    .map(
      (d) => `
      <div class="week-day-pill ${d.completed ? "done" : ""}">
        <div>${esc(d.day_name)}</div>
        <strong>${d.day_num}</strong>
      </div>`
    )
    .join("");

  const groups = friend.shared_groups || [];
  const groupsListHtml = groups.length
    ? groups
        .map(
          (g) => `
          <div class="user-search-card" style="margin-bottom:6px">
            <div class="leader-name-col">
              <strong style="font-size:0.84rem">${esc(g.subscription_name)}</strong>
              <span class="micro-muted">${fmtMXN(g.subscription_amount)} • ${
            g.invite_status === "INVITADO" ? "Invitación pendiente" : "Miembro activo"
          }</span>
            </div>
            <div class="inline-controls">
              ${
                g.invite_status === "INVITADO"
                  ? `<button type="button" class="btn-outline-pill" style="padding:5px 10px;font-size:0.72rem" data-accept-invite="${g.member_id}">Aceptar</button>`
                  : `<span class="friend-group-tag">En grupo</span>`
              }
              <button type="button" class="btn-icon-sq danger" style="width:30px;height:30px" data-remove-member="${g.member_id}" title="Quitar del grupo" aria-label="Quitar del grupo">
                ${SVG_ICONS.trash}
              </button>
            </div>
          </div>`
        )
        .join("")
    : `<p class="micro-muted" style="margin:0">Todavía no está en ninguno de tus pagos grupales.</p>`;

  const grupalSubs = (state.subscriptions || []).filter((s) => s.subscription_group === "grupal");
  const inviteQuickHtml = grupalSubs.length
    ? `
      <div class="inline-row">
        <select id="friendModalInviteSubSel" style="flex:1;padding:9px 11px;border-radius:10px;border:1.5px solid var(--border-card)">
          ${grupalSubs
            .map((s) => `<option value="${s.id}">${esc(s.name)} (${fmtMXN(s.total_amount)})</option>`)
            .join("")}
        </select>
        <button type="button" class="btn-pagar-cobalt btn-sm" data-quick-invite-uid="${esc(friend.public_user_id)}">
          Enviar invitación
        </button>
      </div>`
    : `<p class="micro-muted" style="margin:0">Crea primero un pago en modalidad «Suscripción grupal» para enviar invitaciones.</p>`;

  body.innerHTML = `
    <div class="friend-profile-banner">
      <div class="perfil-avatar-circle" style="width:72px;height:72px">
        ${getProfileAvatarHtml(friend.avatar_emoji, friend.avatar_custom_data || "")}
      </div>
      <div style="min-width:0;flex:1">
        <h3 style="margin:0 0 3px;font-family:var(--font-display);font-size:1.22rem">${esc(friend.display_name)}</h3>
        <p style="margin:0 0 8px;font-size:0.82rem;opacity:0.92">${esc(friend.bio_goal || "Ahorro diario sin recargos")}</p>
        <button type="button" class="perfil-uid-pill" data-copy-uid="${esc(friend.public_user_id)}">
          <span>ID: ${esc(friend.public_user_id)}</span>
        </button>
      </div>
    </div>

    <div class="friend-stats-strip">
      <div class="friend-stat-tile">
        <span>Racha actual</span>
        <strong>${friend.streak_days} días</strong>
      </div>
      <div class="friend-stat-tile">
        <span>Récord</span>
        <strong>${friend.best_streak_days}d</strong>
      </div>
      <div class="friend-stat-tile">
        <span>Avance del mes</span>
        <strong>${friend.progress_percent}%</strong>
      </div>
    </div>

    <div class="friend-modal-section">
      <h4>Constancia de los últimos 7 días</h4>
      <div class="week-grid">${weekHtml}</div>
    </div>

    <div class="friend-modal-section">
      <h4>Pagos grupales compartidos</h4>
      ${groupsListHtml}
    </div>

    <div class="friend-modal-section" style="margin-bottom:0">
      <h4>Invitar a un pago grupal</h4>
      ${inviteQuickHtml}
    </div>
  `;
}

function openFriendProfileModal(publicUserId) {
  const friend = (state.friends || []).find(
    (f) => f.public_user_id.toUpperCase() === String(publicUserId || "").toUpperCase()
  );
  if (!friend) {
    showToast("Agrega primero a esta persona en Amigos para ver su perfil completo.");
    return;
  }
  SoundEngine.open();
  state.activeFriendModalUid = friend.public_user_id;
  renderFriendProfileModalBody(friend.public_user_id);
  document.getElementById("modalFriendProfile").classList.remove("hidden");
}

function promptExpandGroupCapacity(sub, pendingFriendUid = null) {
  if (!sub) return;
  const maxP = Math.max(2, Number(sub.participants_count || 2));
  if (maxP >= 10) {
    showToast("Este grupo ya alcanzó el límite máximo de 10 personas.", true);
    return;
  }
  const nextP = maxP + 1;
  openConfirmDialog({
    title: "Añadir más personas al plan",
    message: `Este pago («${sub.name}») es para ${maxP} personas y ya está lleno. Si consideras que más personas deben estar en este plan (por ejemplo, si comparten la cuenta), dale en Aceptar para ampliarlo a ${nextP} personas.`,
    confirmLabel: "Aceptar",
    isDanger: false,
    onConfirm: async () => {
      try {
        if (pendingFriendUid) {
          await sendGroupInvitation(sub.id, pendingFriendUid, true);
        } else {
          const res = await apiFetch(`/api/subscriptions/${sub.id}/participants`, {
            method: "POST",
            body: JSON.stringify({ participants_count: nextP }),
          });
          applySnapshot(res);
          SoundEngine.success();
          showToast(`Cupo ampliado a ${nextP} personas en «${sub.name}».`);
        }
        renderInviteGroupModalContent();
      } catch (err) {
        showToast(err.message, true);
      }
    },
  });
}

function renderInviteGroupModalContent() {
  const subSel = document.getElementById("inviteGroupSubSelect");
  const subId = parseInt((subSel && subSel.value) || "0", 10);
  const sub = (state.subscriptions || []).find((s) => s.id === subId);

  const titleEl = document.getElementById("inviteGroupModalTitle");
  if (titleEl) {
    titleEl.textContent = sub ? `Invitar amigos a «${sub.name}»` : "Invitar amigos al grupo";
  }

  const members = sub && Array.isArray(sub.group_members) ? sub.group_members : [];
  const maxPeople = sub ? Math.max(2, Number(sub.participants_count || 2)) : 2;
  const spotsLeft = Math.max(0, maxPeople - members.length);
  const isFull = Boolean(sub) && spotsLeft === 0;

  const capBanner = document.getElementById("inviteCapacityBanner");
  if (capBanner) {
    if (!sub) {
      capBanner.className = "invite-capacity-banner";
      capBanner.innerHTML = "<span>Selecciona un pago grupal.</span>";
    } else if (isFull) {
      capBanner.className = "invite-capacity-banner is-full";
      capBanner.innerHTML = `
        <div class="invite-capacity-top">
          <strong>Cupo completo (${members.length} de ${maxPeople} personas)</strong>
          <span class="mini-capacity-pill is-full">${members.length}/${maxPeople}</span>
        </div>
        <span>Este pago es para ${maxPeople} personas. Si consideras que más personas deben estar en este plan, presiona «Añadir más personas».</span>
        ${
          maxPeople < 10
            ? `<button type="button" class="btn-expand-people" id="btnExpandGroupPeople" data-expand-sub="${sub.id}">+ Añadir más personas</button>`
            : `<span class="micro-muted">Límite máximo alcanzado (10 personas).</span>`
        }
      `;
    } else {
      capBanner.className = "invite-capacity-banner";
      capBanner.innerHTML = `
        <div class="invite-capacity-top">
          <strong>Cupo del plan: ${members.length} de ${maxPeople} personas</strong>
          <span class="mini-capacity-pill">${spotsLeft} lugar${spotsLeft === 1 ? "" : "es"} libre${spotsLeft === 1 ? "" : "s"}</span>
        </div>
      `;
    }
  }

  const listBox = document.getElementById("inviteFriendsChecklist");
  const memberByUid = {};
  members.forEach((m) => {
    if (m.member_user_id) memberByUid[m.member_user_id.toUpperCase()] = m;
  });

  if (listBox) {
    const friends = state.friends || [];
    if (!friends.length) {
      listBox.innerHTML = `
        <div class="micro-muted" style="padding:10px;text-align:center;background:#F7FAF8;border-radius:10px">
          Todavía no tienes amigos en tu lista. Toca «+ Agregar más amigos» para buscarlos por ID.
        </div>`;
    } else {
      const highlightUid = (state.inviteHighlightFriendUid || "").toUpperCase();
      listBox.innerHTML = friends
        .map((f) => {
          const uidUp = f.public_user_id.toUpperCase();
          const existing = memberByUid[uidUp];
          const isHL = highlightUid && uidUp === highlightUid;
          let actionHtml = isFull
            ? `<button type="button" class="btn-invite-friend-row expand-needed" data-send-invite-uid="${esc(
                f.public_user_id
              )}" title="Este plan está lleno; confirma para añadir más personas">
                Añadir más
              </button>`
            : `<button type="button" class="btn-invite-friend-row" data-send-invite-uid="${esc(f.public_user_id)}">
                Invitar
              </button>`;
          if (existing) {
            if (existing.invite_status === "INVITADO") {
              actionHtml = `
                <div class="inline-controls">
                  <span class="friend-group-tag pending">Invitado</span>
                  <button type="button" class="btn-icon-sq danger" style="width:28px;height:28px" data-cancel-invite-id="${existing.id}" title="Cancelar invitación" aria-label="Cancelar invitación">
                    ${SVG_ICONS.trash}
                  </button>
                </div>`;
            } else {
              actionHtml = `<span class="friend-group-tag">En grupo</span>`;
            }
          }

          return `
            <div class="invite-friend-item ${isHL ? "is-highlighted" : ""}">
              <div class="invite-friend-meta">
                <div class="user-search-avatar">
                  ${getProfileAvatarHtml(f.avatar_emoji, f.avatar_custom_data || "")}
                </div>
                <div class="leader-name-col">
                  <strong style="font-size:0.86rem;color:var(--ink-primary)">${esc(f.display_name)}</strong>
                  <span class="micro-muted" style="font-size:0.72rem">${esc(f.public_user_id)} • ${f.streak_days}d racha</span>
                </div>
              </div>
              ${actionHtml}
            </div>`;
        })
        .join("");
    }
  }

  const box = document.getElementById("inviteGroupCurrentMembers");
  if (!box) return;
  if (!sub) {
    box.innerHTML = "<span class='micro-muted'>No tienes pagos grupales activos todavía.</span>";
    return;
  }
  box.innerHTML = `
    <strong style="color:#06543E">En este grupo ahora (${members.length} de ${maxPeople} personas)</strong>
    ${members
      .map(
        (m) => `
        <div class="invite-member-row">
          <div class="inline-controls">
            <span class="mini-avatar-dot ${m.invite_status === "INVITADO" ? "is-invited" : ""}" style="margin:0">
              ${getProfileAvatarHtml(m.avatar_emoji, m.avatar_custom_data || "")}
            </span>
            <span>${esc(m.member_name)}${m.is_self ? " (Tú)" : ""}</span>
          </div>
          <span class="friend-group-tag ${m.invite_status === "INVITADO" ? "pending" : ""}">
            ${m.is_self ? "Titular" : m.invite_status === "INVITADO" ? "Invitado" : "En grupo"}
          </span>
        </div>`
      )
      .join("")}
  `;
}

async function openInviteGroupModal({ friendUid = "", subId = 0 } = {}) {
  const grupalSubs = (state.subscriptions || []).filter((s) => s.subscription_group === "grupal");
  if (!grupalSubs.length) {
    showToast("Primero crea un pago en modalidad «Suscripción grupal».", true);
    openAddPaymentModal();
    setPaymentGroupUI("grupal", 2);
    return;
  }

  // Asegurar que la lista de amigos esté cargada desde el servidor
  if (!(state.friends || []).length) {
    try {
      const fRes = await apiFetch("/api/friends");
      state.friends = fRes.friends || [];
      renderSection3BFriends();
    } catch (_) {}
  }

  SoundEngine.open();
  state.inviteHighlightFriendUid = friendUid || "";
  const subSel = document.getElementById("inviteGroupSubSelect");
  subSel.innerHTML = grupalSubs
    .map(
      (s) =>
        `<option value="${s.id}">${esc(s.name)} — ${fmtMXN(s.total_amount)} (${(s.group_members || []).length}/${Math.max(
          2,
          Number(s.participants_count || 2)
        )} pers.)</option>`
    )
    .join("");
  if (subId && grupalSubs.some((s) => s.id === subId)) {
    subSel.value = String(subId);
  }

  renderInviteGroupModalContent();
  document.getElementById("modalInviteGroup").classList.remove("hidden");
}

async function sendGroupInvitation(subscriptionId, friendUserId, allowExpand = false) {
  const subIdInt = parseInt(subscriptionId, 10);
  const sub = (state.subscriptions || []).find((s) => s.id === subIdInt);

  if (sub && !allowExpand) {
    const membersCount = (sub.group_members || []).length;
    const maxP = Math.max(2, Number(sub.participants_count || 2));
    if (membersCount >= maxP) {
      promptExpandGroupCapacity(sub, friendUserId);
      return false;
    }
  }

  try {
    const resp = await fetch("/api/group-invites", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        subscription_id: subIdInt,
        friend_user_id: friendUserId,
        allow_expand: Boolean(allowExpand),
      }),
    });
    const data = await resp.json();
    if (resp.status === 409 && data.limit_reached) {
      const targetSub = sub || {
        id: subIdInt,
        name: data.subscription_name || "este pago",
        participants_count: data.max_participants || 2,
      };
      promptExpandGroupCapacity(targetSub, friendUserId);
      return false;
    }
    if (!resp.ok || data.ok === false) {
      throw new Error(data.error || `Error HTTP ${resp.status}`);
    }
    applySnapshot(data);
    SoundEngine.success();
    showToast(
      allowExpand
        ? "Cupo ampliado e invitación enviada al grupo."
        : "Invitación enviada al grupo. Ya aparece en pequeño en tus pagos grupales."
    );
    return true;
  } catch (err) {
    showToast(err.message, true);
    SoundEngine.warn();
    return false;
  }
}

async function runFriendsAddSearch(rawQuery) {
  const box = document.getElementById("friendSearchResults");
  if (!box) return;
  const q = (rawQuery || "").trim();
  if (!q) {
    box.classList.add("hidden");
    box.innerHTML = "";
    return;
  }
  try {
    const res = await apiFetch(`/api/users/search?q=${encodeURIComponent(q)}`);
    const users = (res.users || []).filter((u) => !u.is_self);
    const friendUids = new Set((state.friends || []).map((f) => f.public_user_id.toUpperCase()));
    if (!users.length) {
      box.innerHTML = `<span class="micro-muted">No se encontró ningún otro usuario con «${esc(q)}». Prueba con KK-64728C o KK-79315G.</span>`;
      box.classList.remove("hidden");
      return;
    }
    box.innerHTML = users
      .map((u) => {
        const already = friendUids.has(u.public_user_id.toUpperCase());
        return `
          <div class="user-search-card">
            <div class="user-search-identity">
              <div class="user-search-avatar">
                ${getProfileAvatarHtml(u.avatar_emoji, u.avatar_custom_data || "")}
              </div>
              <div class="leader-name-col">
                <strong style="font-size:0.84rem">${esc(u.display_name)}</strong>
                <span class="user-id-chip">${esc(u.public_user_id)} • ${u.streak_days}d racha</span>
              </div>
            </div>
            ${
              already
                ? `<span class="friend-group-tag">Ya es tu amigo</span>`
                : `<button type="button" class="btn-emerald-md" style="padding:6px 12px;font-size:0.74rem" data-add-friend-uid="${esc(
                    u.public_user_id
                  )}">+ Agregar amigo</button>`
            }
          </div>`;
      })
      .join("");
    box.classList.remove("hidden");
  } catch (err) {
    showToast(err.message, true);
  }
}

/* ==========================================================================
   SECCIÓN 4: PERFIL, RACHA Y RANKING
   ========================================================================== */
function renderAvatarPickerUI(activeKey, customDataUrl) {
  const picker = document.getElementById("avatarPicker");
  if (!picker) return;
  const presetsHtml = Object.entries(PROFILE_AVATARS)
    .map(
      ([k, av]) => `
        <button type="button" class="emblem-choice ${k === activeKey ? "active" : ""}" data-emblem="${k}" aria-label="Foto ${esc(av.label)}">
          <span class="emblem-choice-thumb">
            <img src="${av.src}" alt="${esc(av.label)}" class="avatar-photo-img" />
          </span>
          <span class="emblem-choice-label">${esc(av.label)}</span>
        </button>`
    )
    .join("");

  const hasCustom = Boolean(customDataUrl);
  const uploadTile = `
    <button type="button" class="emblem-choice ${activeKey === "custom" && hasCustom ? "active" : ""}" data-upload-avatar="1" aria-label="Subir foto propia">
      ${
        hasCustom
          ? `<span class="emblem-choice-thumb"><img src="${esc(customDataUrl)}" alt="Tu foto" class="avatar-photo-img" /></span>
             <span class="emblem-choice-label">Cambiar foto</span>`
          : `<span class="emblem-upload-placeholder">
               <svg viewBox="0 0 24 24" class="ico ico-md" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                 <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>
                 <polyline points="17 8 12 3 7 8"/>
                 <line x1="12" y1="3" x2="12" y2="15"/>
               </svg>
             </span>
             <span class="emblem-choice-label">Subir foto</span>`
      }
    </button>
  `;
  picker.innerHTML = presetsHtml + uploadTile;
}

function renderSection4Profile() {
  const p = state.profile;
  const soc = state.social;
  const customData = p.avatar_custom_data || "";
  const avatarKey = getProfileAvatarKey(p.avatar_emoji, customData);

  state.pendingCustomAvatar = customData;
  state.pendingAvatarKey = avatarKey;

  document.getElementById("profAvatarBig").innerHTML = getProfileAvatarHtml(avatarKey, customData);
  document.getElementById("profDisplayName").textContent = p.display_name || "Usuario";
  document.getElementById("profBioGoal").textContent = p.bio_goal || "Ahorro diario sin recargos";

  const uidEl = document.getElementById("profUserIdText");
  if (uidEl) {
    uidEl.textContent = `ID: ${p.public_user_id || "KK-PENDIENTE"}`;
  }

  document.getElementById("inpProfName").value = p.display_name || "";
  document.getElementById("inpProfBio").value = p.bio_goal || "";
  document.getElementById("inpProfPhone").value = p.phone || "";

  renderAvatarPickerUI(avatarKey, customData);

  if (soc) {
    document.getElementById("profPercentileBadge").textContent = `Top ${soc.top_percentile}% en constancia`;
    document.getElementById("valProfileStreak").textContent = `${soc.streak_days} días seguidos`;
    document.getElementById("valBestStreak").textContent = `${soc.best_streak_days}d`;
    document.getElementById("valUserRankPos").textContent = `#${soc.user_rank} de ${soc.total_peers}`;

    document.getElementById("weekStripContainer").innerHTML = (soc.week_strip || [])
      .map(
        (d) => `
        <div class="week-day-pill ${d.completed ? "done" : ""}">
          <div>${esc(d.day_name)}</div>
          <strong>${d.day_num}</strong>
        </div>
      `
      )
      .join("");

    document.getElementById("leaderboardList").innerHTML = (soc.leaderboard || [])
      .map(
        (peer) => `
        <div class="leader-row ${peer.is_user ? "is-user" : ""}">
          <div class="inline-controls">
            <strong>#${peer.rank}</strong>
            <div class="leader-name-col">
              <span>${esc(peer.name)}</span>
              ${peer.public_user_id ? `<span class="leader-uid-sub">${esc(peer.public_user_id)}</span>` : ""}
            </div>
          </div>
          <span class="micro-muted">${peer.streak_days}d • ${peer.progress}%</span>
        </div>
      `
      )
      .join("");
  }
}

async function copyTextSafe(text, toastMsg) {
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(text);
    } else {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      document.body.removeChild(ta);
    }
    SoundEngine.success();
    showToast(toastMsg || `Copiado: ${text}`);
  } catch (_) {
    showToast(`ID: ${text}`);
  }
}

async function runUserSearch(rawQuery) {
  const box = document.getElementById("userSearchResults");
  if (!box) return;
  const q = (rawQuery || "").trim();
  if (!q) {
    box.classList.add("hidden");
    box.innerHTML = "";
    return;
  }
  try {
    const res = await apiFetch(`/api/users/search?q=${encodeURIComponent(q)}`);
    const users = res.users || [];
    if (!users.length) {
      box.innerHTML = `<span class="micro-muted">No se encontró ningún usuario con «${esc(q)}». Verifica el ID (ej. KK-20419M).</span>`;
      box.classList.remove("hidden");
      return;
    }
    box.innerHTML = users
      .map(
        (u) => `
        <div class="user-search-card">
          <div class="user-search-identity">
            <div class="user-search-avatar">
              ${getProfileAvatarHtml(u.avatar_emoji, u.avatar_custom_data || "")}
            </div>
            <div class="leader-name-col">
              <strong style="font-size:0.84rem">${esc(u.display_name)}${u.is_self ? " (Tú)" : ""}</strong>
              <span class="user-id-chip">${esc(u.public_user_id)}</span>
            </div>
          </div>
          <div class="inline-controls">
            <span class="micro-muted">${u.streak_days}d</span>
            <button type="button" class="btn-outline-pill" style="padding:5px 10px;font-size:0.72rem" data-copy-uid="${esc(u.public_user_id)}">
              Copiar ID
            </button>
          </div>
        </div>`
      )
      .join("");
    box.classList.remove("hidden");
  } catch (err) {
    showToast(err.message, true);
  }
}

/* ==========================================================================
   SECCIÓN 5: AJUSTES, CIFRADO EN REPOSO Y MARCO LEGAL
   ========================================================================== */
function renderSection5Settings() {
  const p = state.profile;
  document.getElementById("setPlanModeSelect").value = p.plan_mode === "serpiente" ? "serpiente" : "pluma";
  document.getElementById("setSeedLabel").textContent = `Combinación actual: #${p.serpiente_seed}`;
  document.getElementById("chkSettingSound").checked = Boolean(p.sound_enabled);
  document.getElementById("chkSettingPrivacy").checked = Boolean(p.hide_balance);

  const codiEl = document.getElementById("setCodiConnectionText");
  if (codiEl) {
    codiEl.textContent =
      state.peyStatus && state.peyStatus.configured
        ? "Conectado y listo"
        : "Pendiente de activación";
  }

  const sessEl = document.getElementById("setAccountSessionInfo");
  if (sessEl && state.currentUser) {
    sessEl.textContent = state.currentUser.is_demo
      ? `${state.currentUser.display_name} (Cuenta de prueba)`
      : `${state.currentUser.display_name} (${state.currentUser.email})`;
  }
}

/* ==========================================================================
   Plantillas de México y Revisión Previa
   ========================================================================== */
function populateAccountSelects() {
  const html = state.accounts
    .map((a) => {
      const scopeTag = a.account_scope === "grupal" ? "Grupal" : "Personal";
      const bankTag = a.is_bank_linked ? `${a.bank_name}` : "Sin banco vinculado";
      return `<option value="${a.id}" data-scope="${esc(a.account_scope || "individual")}">${esc(
        a.alias
      )} (${scopeTag} • ${esc(bankTag)})</option>`;
    })
    .join("");
  document.getElementById("payAccountSelect").innerHTML = html;
  document.getElementById("codiAccountSelect").innerHTML = html;

  const subsHtml = state.subscriptions
    .map(
      (s) =>
        `<option value="${s.id}">${esc(s.name)} (${
          s.is_shared ? `Tu parte hoy: ${fmtMXN(getMyDailyQuota(s))}` : `Hoy: ${fmtMXN(s.recommended_today)}`
        })</option>`
    )
    .join("");
  document.getElementById("codiSubSelect").innerHTML = subsHtml;
}

function selectDefaultAccountForGroup(groupScope) {
  const sel = document.getElementById("payAccountSelect");
  const match = state.accounts.find((a) => a.account_scope === groupScope);
  if (match) sel.value = String(match.id);
}

/* ==========================================================================
   Catálogo Simple de Categorías con Iconos Propios (frontend/assets/logos/)
   ========================================================================== */
const TEMPLATE_BRANDS = [
  {
    key: "streaming",
    label: "Streaming",
    bg: "#E11D48",
    logoSrc: "/assets/logos/streaming.svg",
    match: (t) => t.provider === "Streaming",
  },
  {
    key: "musica",
    label: "Música",
    bg: "#0F9D58",
    logoSrc: "/assets/logos/musica.svg",
    match: (t) => t.provider === "Música",
  },
  {
    key: "agua",
    label: "Agua",
    bg: "#0284C7",
    logoSrc: "/assets/logos/agua.svg",
    singleAutoFill: true,
    match: (t) => t.id === "srv_agua",
  },
  {
    key: "luz",
    label: "Luz",
    bg: "#D97706",
    logoSrc: "/assets/logos/luz.svg",
    singleAutoFill: true,
    match: (t) => t.id === "srv_luz",
  },
  {
    key: "internet",
    label: "Internet",
    bg: "#4F46E5",
    logoSrc: "/assets/logos/internet.svg",
    singleAutoFill: true,
    match: (t) => t.id === "srv_internet",
  },
  {
    key: "gas",
    label: "Gas",
    bg: "#EA580C",
    logoSrc: "/assets/logos/gas.svg",
    singleAutoFill: true,
    match: (t) => t.id === "srv_gas",
  },
  {
    key: "renta",
    label: "Renta",
    bg: "#06543E",
    logoSrc: "/assets/logos/renta.svg",
    singleAutoFill: true,
    match: (t) => t.id === "renta_mensual",
  },
  {
    key: "comida",
    label: "Comida",
    bg: "#B45309",
    logoSrc: "/assets/logos/comida.svg",
    singleAutoFill: true,
    match: (t) => t.id === "srv_comida",
  },
];

function setPaymentGroupUI(groupVal, suggestedParticipants = null) {
  const norm = groupVal === "grupal" ? "grupal" : "individual";
  document.getElementById("payGroupInput").value = norm;
  document.querySelectorAll("#payGroupSelector .seg-2-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.group === norm);
  });

  const partWrap = document.getElementById("payParticipantsWrap");
  const partSel = document.getElementById("payParticipantsInput");
  if (norm === "grupal") {
    if (partWrap) partWrap.classList.remove("hidden");
    const targetVal =
      suggestedParticipants !== null
        ? Math.max(2, Math.min(10, parseInt(suggestedParticipants, 10) || 2))
        : Math.max(2, Math.min(10, parseInt(partSel.value || "2", 10) || 2));
    partSel.value = String(targetVal);
  } else {
    if (partWrap) partWrap.classList.add("hidden");
  }

  selectDefaultAccountForGroup(norm);
  updatePaymentReviewPreview();
}

function renderBrandCarousel() {
  const container = document.getElementById("templateBrandCarousel");
  if (!container) return;
  container.innerHTML = TEMPLATE_BRANDS.map(
    (b) => `
      <button
        type="button"
        class="tpl-brand-tile ${state.activeTemplateBrand === b.key ? "active" : ""}"
        data-brand-key="${esc(b.key)}"
        role="listitem"
        aria-pressed="${state.activeTemplateBrand === b.key ? "true" : "false"}"
        title="Ver planes de ${esc(b.label)}"
      >
        <span class="tpl-brand-logo" style="background:${b.bg}">
          <img src="${b.logoSrc}" alt="${esc(b.label)}" loading="lazy" />
        </span>
        <span class="tpl-brand-name">${esc(b.label)}</span>
      </button>
    `
  ).join("");
}

function renderTemplatesRow() {
  const panel = document.getElementById("templatePlansPanel");
  const row = document.getElementById("templateCardsRow");
  const titleEl = document.getElementById("templatePlansTitle");
  if (!panel || !row) return;

  const brand = TEMPLATE_BRANDS.find((b) => b.key === state.activeTemplateBrand);
  if (!brand) {
    panel.classList.add("hidden");
    row.innerHTML = "";
    return;
  }

  const filtered = (state.templates || []).filter(brand.match);
  if (!filtered.length) {
    panel.classList.add("hidden");
    row.innerHTML = "";
    return;
  }

  if (titleEl) {
    titleEl.textContent =
      filtered.length > 1
        ? `Opciones de ${brand.label}`
        : `Plantilla de ${brand.label}`;
  }

  row.innerHTML = filtered
    .map(
      (t) => `
      <button type="button" class="tpl-chip-card ${state.selectedTemplateId === t.id ? "selected" : ""}" data-tpl-id="${esc(t.id)}">
        <strong style="display:block;font-size:0.84rem;color:#07100D">${esc(t.name)}</strong>
        <span class="micro-muted" style="font-size:0.76rem">${t.amount !== null ? `${fmtMXN(t.amount)}/mes` : "Ingresa tu monto"}</span>
        ${
          t.subscription_group === "grupal"
            ? `<small style="display:block;margin-top:3px;color:#06543E;font-weight:700;font-size:0.72rem">Grupal (${Math.min(
                10,
                Math.max(2, t.participants_count || 2)
              )} personas)</small>`
            : `<small style="display:block;margin-top:3px;color:#6E7D77;font-weight:600;font-size:0.72rem">Individual</small>`
        }
      </button>
    `
    )
    .join("");
  panel.classList.remove("hidden");
}

function clearSelectedTemplateForm() {
  state.selectedTemplateId = null;
  document.getElementById("payNameInput").value = "";
  document.getElementById("paySubtypeInput").value = "";
  document.getElementById("payCategoryInput").value = "suscripcion";
  document.querySelectorAll("#payTypeSelector .seg-3-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.type === "suscripcion");
  });
  document.getElementById("payCycleSelect").value = "mensual";
  setPaymentGroupUI("individual");
  updatePaymentReviewPreview();
}

function selectTemplateBrand(brandKey) {
  const brand = TEMPLATE_BRANDS.find((b) => b.key === brandKey);
  if (!brand) return;
  SoundEngine.tap();

  // Desclick sobre la misma categoría: limpia selección y nombre autocompletado
  if (state.activeTemplateBrand === brandKey) {
    state.activeTemplateBrand = null;
    clearSelectedTemplateForm();
    renderBrandCarousel();
    renderTemplatesRow();
    return;
  }

  // Al cambiar de categoría, limpiar la selección previa para que no se quede el nombre anterior
  if (state.selectedTemplateId) {
    clearSelectedTemplateForm();
  }

  state.activeTemplateBrand = brandKey;
  renderBrandCarousel();
  renderTemplatesRow();

  if (brand.singleAutoFill) {
    const match = (state.templates || []).find(brand.match);
    if (match) {
      applyTemplateById(match.id);
    }
  }
}

function applyTemplateById(tplId) {
  const tpl = (state.templates || []).find((t) => t.id === tplId);
  if (!tpl) return;

  // Desclick sobre la misma plantilla ya seleccionada: limpia el nombre y restablece
  if (state.selectedTemplateId === tpl.id) {
    SoundEngine.tap();
    clearSelectedTemplateForm();
    renderTemplatesRow();
    return;
  }

  SoundEngine.morph();
  state.selectedTemplateId = tpl.id;

  document.getElementById("payCategoryInput").value = tpl.category;
  document.querySelectorAll("#payTypeSelector .seg-3-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.type === tpl.category);
  });

  document.getElementById("payNameInput").value = tpl.name;
  document.getElementById("paySubtypeInput").value = tpl.service_subtype || "";
  document.getElementById("payCycleSelect").value = tpl.billing_cycle || "mensual";
  const amtInp = document.getElementById("payAmountInput");
  amtInp.value = tpl.amount !== null ? String(tpl.amount) : "";
  if (tpl.amount === null) amtInp.focus();

  setPaymentGroupUI(tpl.subscription_group, tpl.participants_count || 1);
  renderTemplatesRow();
}

function updatePaymentReviewPreview() {
  const box = document.getElementById("payReviewSummaryText");
  const amt = parseFloat(document.getElementById("payAmountInput").value || "0");
  const cycle = document.getElementById("payCycleSelect").value;
  const dueStr = document.getElementById("payDueDateInput").value;
  const groupVal = document.getElementById("payGroupInput").value;
  const parts =
    groupVal === "grupal"
      ? Math.max(2, Math.min(10, parseInt(document.getElementById("payParticipantsInput").value || "2", 10)))
      : 1;

  if (!amt || amt <= 0 || !dueStr) {
    box.textContent = "Elige una categoría arriba o ingresa el monto y la fecha.";
    return;
  }

  const monthlyImpact = amt * (CYCLE_MONTHLY_FACTORS[cycle] || 1.0);
  const currentMonthly = state.summary ? state.summary.total_monthly_equivalent : 0;
  const newMonthlyTotal = currentMonthly + monthlyImpact;

  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const due = new Date(`${dueStr}T00:00:00`);
  const effDays = Math.max(1, Math.round((due - today) / 86400000) - 1);
  const plumaDaily = amt / effDays;
  const maxDev = Math.min(plumaDaily * 0.22, 65);
  const serpLow = Math.max(1, plumaDaily - maxDev);
  const serpHigh = plumaDaily + maxDev;

  box.innerHTML = `
    Equivalente mensual: <strong>${fmtMXN(monthlyImpact)}/mes</strong> (nuevo total: <strong>${fmtMXN(
    newMonthlyTotal
  )}/mes</strong>)<br/>
    Cuenta asignada: <strong>${groupVal === "grupal" ? "Cuenta Grupal" : "Cuenta Individual"}</strong>${
    parts > 1 ? ` (${fmtMXN(amt / parts)} c/u entre ${parts} personas)` : ""
  }<br/>
    Días efectivos (-1d): <strong>${effDays}d</strong> • Pluma: <strong>${fmtMXN(
    plumaDaily
  )}/día</strong> • Serpiente: <strong>${fmtMXN(serpLow)}–${fmtMXN(serpHigh)}</strong>
  `;
}

function openAddPaymentModal() {
  SoundEngine.open();
  renderBrandCarousel();
  renderTemplatesRow();
  setPaymentGroupUI(document.getElementById("payGroupInput").value);
  document.getElementById("modalAddPayment").classList.remove("hidden");
  updatePaymentReviewPreview();
}

/* ==========================================================================
   Vincular Cuenta Bancaria a un Fondo Monetario
   ========================================================================== */
function openLinkBankModal(accountId, returnToCodi = false) {
  const acc = state.accounts.find((a) => a.id === accountId) || state.accounts[0];
  if (!acc) {
    document.getElementById("modalAddCard").classList.remove("hidden");
    return;
  }
  SoundEngine.open();
  state.pendingReturnToCodi = Boolean(returnToCodi);
  document.getElementById("linkBankAccountId").value = String(acc.id);
  document.getElementById("linkBankModalTitle").textContent = `Vincular banco a ${acc.alias}`;
  document.getElementById("linkBankAliasInput").value = acc.alias || "";
  const bankSel = document.getElementById("linkBankNameSelect");
  const hasOpt = Array.from(bankSel.options).some((o) => o.value === acc.bank_name);
  bankSel.value = hasOpt ? acc.bank_name : "BBVA México";
  document.getElementById("linkBankLast4Input").value = acc.card_last4 || "";
  document.getElementById("linkBankHolderInput").value =
    acc.holder_name && !acc.holder_name.startsWith("Sin titular")
      ? acc.holder_name
      : state.profile.display_name || "";
  const clabeInp = document.getElementById("linkBankClabeInput");
  clabeInp.value = "";
  clabeInp.placeholder = acc.has_clabe
    ? `CLABE guardada (${acc.clabe_masked || acc.masked_clabe || "••••"}) — déjala vacía para conservar`
    : "012180015678912345";
  document.getElementById("linkBankRegisterPeyChk").checked = false;
  document.getElementById("modalLinkBank").classList.remove("hidden");
}

function updateCodiBankAlert() {
  const selId = parseInt(document.getElementById("codiAccountSelect").value || "0", 10);
  const acc = state.accounts.find((a) => a.id === selId);
  const isLinked = Boolean(acc && acc.is_bank_linked);
  const alertBox = document.getElementById("codiBankMissingAlert");
  if (alertBox) {
    alertBox.classList.toggle("hidden", isLinked);
  }
  return { acc, isLinked };
}

/* ==========================================================================
   Pop-up CoDi (Plan Diario Completo / Pago Individual / QR Grupal)
   ========================================================================== */
function renderDailyPlanBreakdown(dueTodaySubs, payScope = "mine") {
  state.dailyPlanPayScope = payScope === "all" ? "all" : "mine";
  const isAll = state.dailyPlanPayScope === "all";
  const hasShared = dueTodaySubs.some((s) => Boolean(s.is_shared || s.subscription_group === "grupal"));

  state.pendingPlanAllocations = dueTodaySubs.map((s) => {
    const isShared = Boolean(s.is_shared || s.subscription_group === "grupal");
    const amt = isShared && !isAll ? getMyDailyQuota(s) : Number(s.recommended_today || 0);
    const payers = Math.max(2, Number(s.participants_count || 2));
    return {
      subscription_id: s.id,
      name: s.name,
      is_shared: isShared,
      payers,
      amount: Number(Number(amt).toFixed(2)),
    };
  });

  const totalToday = Number(
    state.pendingPlanAllocations.reduce((acc, a) => acc + Number(a.amount || 0), 0).toFixed(2)
  );

  const scopeToggleHtml = hasShared
    ? `
      <div class="plan-scope-toggle" role="group" aria-label="Elegir por quién pagas hoy">
        <button type="button" class="plan-scope-btn ${!isAll ? "active" : ""}" data-daily-pay-scope="mine">
          Pagar mi parte
        </button>
        <button type="button" class="plan-scope-btn ${isAll ? "active" : ""}" data-daily-pay-scope="all">
          Pagar la de todos
        </button>
      </div>
    `
    : "";

  const breakdownEl = document.getElementById("codiPlanBreakdown");
  breakdownEl.classList.remove("hidden");
  breakdownEl.innerHTML = `
    ${scopeToggleHtml}
    <strong>Desglose de tu Plan diario (${dueTodaySubs.length} pago${dueTodaySubs.length === 1 ? "" : "s"})</strong>
    ${state.pendingPlanAllocations
      .map(
        (a) => `
      <div class="plan-breakdown-row">
        <span>${esc(a.name)}${
          a.is_shared
            ? ` <em class="micro-muted">(${isAll ? `todos · ${a.payers} pers.` : `tu parte 1/${a.payers}`})</em>`
            : ""
        }</span>
        <strong>${fmtMXN(a.amount)}</strong>
      </div>`
      )
      .join("")}
    <div class="plan-breakdown-row" style="border-top:1px solid #C3DDD1;padding-top:6px;margin-top:2px">
      <strong>${isAll && hasShared ? "Total a pagar (todos)" : "Total a pagar (tu parte)"}</strong>
      <strong>${fmtMXN(totalToday)}</strong>
    </div>
  `;

  breakdownEl.querySelectorAll("[data-daily-pay-scope]").forEach((btn) => {
    btn.addEventListener("click", () => {
      SoundEngine.tap();
      renderDailyPlanBreakdown(dueTodaySubs, btn.dataset.dailyPayScope);
    });
  });

  document.getElementById("codiAmountInput").value = String(totalToday);
  document.getElementById("codiConceptInput").value = (
    isAll && hasShared
      ? `Plan diario grupo (${dueTodaySubs.length})`
      : `Mi parte hoy (${dueTodaySubs.length} pagos)`
  ).slice(0, 40);
}

function openDailyPlanCodiSheet() {
  if (!state.subscriptions.length) {
    showToast("Agrega primero un pago periódico para calcular tu plan diario.", true);
    openAddPaymentModal();
    return;
  }

  const scoped = getScopedStats();
  const dueTodaySubs = (scoped ? scoped.subs : state.subscriptions).filter(
    (s) => Number(s.recommended_today || 0) > 0
  );
  if (!dueTodaySubs.length) {
    showToast("Ya cubriste tus cuotas recomendadas de hoy.");
    return;
  }

  SoundEngine.open();
  stopQrPolling();

  document.getElementById("modalCodiPay").classList.remove("hidden");
  document.getElementById("formCodiRequest").classList.remove("hidden");
  document.getElementById("codiLiveView").classList.add("hidden");

  document.getElementById("codiModeInput").value = "PLAN_DIARIO";
  document.getElementById("codiSheetTitle").textContent = "Pagar con CoDi — Plan diario de hoy";
  document.getElementById("codiModeHint").textContent =
    "Por defecto pagas solo tu parte de los gastos grupales. Si deseas cubrir la cuota completa del grupo, cambia a «Pagar la de todos».";

  document.getElementById("codiSubSelectWrap").classList.add("hidden");
  document.getElementById("codiPresetWrap").classList.add("hidden");
  document.getElementById("codiSharedParamsWrap").classList.add("hidden");
  document.getElementById("codiMethodWrap").classList.remove("hidden");
  document.getElementById("codiMethodSelect").value = "QR";
  syncCodiMethodUI();

  document.getElementById("codiSubSelect").value = String(dueTodaySubs[0].id);
  renderDailyPlanBreakdown(dueTodaySubs, "mine");

  // Priorizar una cuenta ya vinculada por el usuario
  const linkedAcc = state.accounts.find((a) => a.is_bank_linked) || state.accounts[0];
  if (linkedAcc) {
    document.getElementById("codiAccountSelect").value = String(linkedAcc.id);
  }
  if (state.profile.phone) {
    document.getElementById("codiPhoneInput").value = state.profile.phone;
  }
  updateCodiBankAlert();
}

function openCodiSheet(subId, mode = "PERSONAL") {
  if (!state.subscriptions.length) {
    showToast("Agrega primero un pago periódico.", true);
    openAddPaymentModal();
    return;
  }
  const targetSub = state.subscriptions.find((s) => s.id === subId) || state.subscriptions[0];
  SoundEngine.open();
  stopQrPolling();
  state.pendingPlanAllocations = [];

  document.getElementById("modalCodiPay").classList.remove("hidden");
  document.getElementById("formCodiRequest").classList.remove("hidden");
  document.getElementById("codiLiveView").classList.add("hidden");
  document.getElementById("codiPlanBreakdown").classList.add("hidden");
  document.getElementById("codiSubSelectWrap").classList.remove("hidden");
  document.getElementById("codiPresetWrap").classList.remove("hidden");

  document.getElementById("codiModeInput").value = mode;
  document.getElementById("codiSubSelect").value = String(targetSub.id);
  document.getElementById("codiAccountSelect").value = String(targetSub.destination_account_id);
  if (state.profile.phone) {
    document.getElementById("codiPhoneInput").value = state.profile.phone;
  }
  populateCodiPresets(targetSub, mode);
  updateCodiBankAlert();
}

function populateCodiPresets(sub, mode) {
  const presetEl = document.getElementById("codiPresetSelect");
  const amtEl = document.getElementById("codiAmountInput");
  const hintEl = document.getElementById("codiModeHint");
  const sharedWrap = document.getElementById("codiSharedParamsWrap");
  const methodWrap = document.getElementById("codiMethodWrap");

  const quotaToday =
    sub.recommended_today > 0 ? sub.recommended_today : sub.ideal_periodic_contribution;
  const remainingVal = sub.remaining_amount > 0 ? sub.remaining_amount : sub.total_amount;
  const isShared = Boolean(sub.is_shared || sub.subscription_group === "grupal");
  const payers = Math.max(2, Number(sub.participants_count || 2));
  const perPersonTotal = Number((sub.total_amount / payers).toFixed(2));
  const perPersonToday = Number(getMyDailyQuota(sub).toFixed(2)) || Number((quotaToday / payers).toFixed(2));

  if (mode === "COMPARTIDO") {
    document.getElementById("codiSheetTitle").textContent = `QR Grupal CoDi — ${sub.name}`;
    hintEl.textContent = `Comparte este código QR para que cada integrante escanee y pague su parte directo a tu fondo (${payers} personas).`;
    methodWrap.classList.add("hidden");
    document.getElementById("codiPhoneWrap").classList.add("hidden");
    sharedWrap.classList.remove("hidden");

    document.getElementById("codiExpectedPayers").value = String(payers);

    presetEl.innerHTML = `
      <option value="${perPersonTotal}">Pagar mi parte — cuota total por persona (${fmtMXN(perPersonTotal)})</option>
      <option value="${perPersonToday}">Pagar mi parte — cuota de hoy por persona (${fmtMXN(perPersonToday)})</option>
      <option value="${remainingVal}">Pagar la de todos — restante completo (${fmtMXN(remainingVal)})</option>
      <option value="0">Monto abierto CoDi ($0 — cada quien escribe su parte)</option>
      <option value="custom">Otro monto</option>
    `;
    amtEl.value = String(perPersonTotal);
    document.getElementById("codiConceptInput").value = `Cuota ${sub.name}`.slice(0, 40);
  } else if (isShared) {
    document.getElementById("codiSheetTitle").textContent = `Pagar mi parte — ${sub.name}`;
    hintEl.textContent = `Pago grupal (${payers} personas). Por defecto pagas solo tu parte; también puedes elegir «Pagar la de todos».`;
    methodWrap.classList.remove("hidden");
    sharedWrap.classList.add("hidden");

    presetEl.innerHTML = `
      <option value="${perPersonToday}">Pagar mi parte de hoy (${fmtMXN(perPersonToday)})</option>
      <option value="${perPersonTotal}">Pagar mi parte total (${fmtMXN(perPersonTotal)})</option>
      <option value="${quotaToday}">Pagar la de todos hoy (${fmtMXN(quotaToday)})</option>
      <option value="${remainingVal}">Pagar la de todos — restante completo (${fmtMXN(remainingVal)})</option>
      <option value="custom">Otro monto</option>
    `;
    amtEl.value = String(perPersonToday);
    document.getElementById("codiConceptInput").value = `Mi parte ${sub.name}`.slice(0, 40);
    syncCodiMethodUI();
  } else {
    document.getElementById("codiSheetTitle").textContent = `Pagar con CoDi — ${sub.name}`;
    hintEl.textContent = `Guarda tu dinero directo en "${sub.account_alias}" sin comisiones mediante CoDi.`;
    methodWrap.classList.remove("hidden");
    sharedWrap.classList.add("hidden");

    presetEl.innerHTML = `
      <option value="${quotaToday}">Cuota de hoy de este pago (${fmtMXN(quotaToday)})</option>
      <option value="${remainingVal}">Restante completo (${fmtMXN(remainingVal)})</option>
      <option value="custom">Otro monto</option>
    `;
    amtEl.value = String(quotaToday);
    document.getElementById("codiConceptInput").value = `Aporte ${sub.name}`.slice(0, 40);
    syncCodiMethodUI();
  }
}

function syncCodiMethodUI() {
  const isPush = document.getElementById("codiMethodSelect").value === "PUSH";
  document.getElementById("codiPhoneWrap").classList.toggle("hidden", !isPush);
}

function displayCodiResult(req) {
  state.activeCodiRequest = req;
  document.getElementById("formCodiRequest").classList.add("hidden");
  document.getElementById("codiLiveView").classList.remove("hidden");

  const isPush = String(req.request_type || "").toUpperCase().startsWith("PUSH_");
  const qrCanvas = document.getElementById("codiQrCanvas");
  const shareInp = document.getElementById("codiShareUrl");
  const shareRow = shareInp ? shareInp.closest(".inline-row") : null;

  if (isPush) {
    qrCanvas.innerHTML = `<div class="codi-push-sent-badge"><strong>Notificación CoDi enviada</strong><span class="micro-muted">Ábrela en tu app bancaria para autorizar el pago${req.phone ? ` (${esc(req.phone)})` : ""}.</span></div>`;
    if (shareRow) shareRow.classList.add("hidden");
  } else {
    renderQrSvg(qrCanvas, req.qr_string);
    if (shareRow) shareRow.classList.remove("hidden");
  }

  const allocs = Array.isArray(req.allocations) ? req.allocations : [];
  const allocSummary =
    allocs.length > 1
      ? `<div class="micro-muted" style="margin-top:4px">Se repartirá en ${allocs.length} pagos de tu Plan diario.</div>`
      : "";
  const routingNotice = req.routing_note
    ? `<div class="codi-routing-note">${esc(req.routing_note)}</div>`
    : "";

  document.getElementById("codiLiveMeta").innerHTML = `
    <div><strong>Concepto:</strong> ${esc(req.concept)}</div>
    <div><strong>Monto:</strong> ${Number(req.amount) === 0 ? "Abierto ($0)" : fmtMXN(req.amount)}</div>
    <div><strong>Fondo destino:</strong> ${esc(req.account_alias || "")}</div>
    <div><strong>Pagos confirmados:</strong> ${req.paid_count} / ${req.expected_payers} (${fmtMXN(
    req.total_collected
  )})</div>
    <div class="micro-muted">Referencia CoDi: ${esc(req.num_ref)}</div>
    ${allocSummary}
    ${routingNotice}
  `;

  if (shareInp) shareInp.value = isPush ? "" : `${window.location.origin}/?qr=${req.id}`;
  document.getElementById("simAmountInput").value = Number(req.amount) > 0 ? req.amount : 50;

  const payments = req.payments || [];
  document.getElementById("codiPaymentsHistory").innerHTML = payments.length
    ? `<div class="movements-list" style="margin-top:10px">${payments
        .map(
          (p) =>
            `<div class="movement-row"><strong>${esc(
              p.contributor_label
            )}</strong><strong class="movement-amt">+${fmtMXN(p.amount)}</strong></div>`
        )
        .join("")}</div>`
    : `<p class='micro-muted' style='text-align:center;margin-top:8px'>${
        isPush
          ? "Revisa la notificación CoDi en tu app bancaria para autorizar el pago."
          : "Escanea el código desde tu app bancaria CoDi."
      }</p>`;

  startQrPolling(req.id);
}

function startQrPolling(reqId) {
  stopQrPolling();
  state.pollTimer = setInterval(async () => {
    try {
      const res = await apiFetch(`/api/codi/qr/${reqId}`);
      if (state.activeCodiRequest && res.codi_request.paid_count !== state.activeCodiRequest.paid_count) {
        displayCodiResult(res.codi_request);
        await loadDashboard();
        SoundEngine.success();
        showToast("Pago CoDi acreditado automáticamente.");
      }
    } catch (_) {}
  }, 5000);
}

function stopQrPolling() {
  if (state.pollTimer) {
    clearInterval(state.pollTimer);
    state.pollTimer = null;
  }
}

async function updateProfileField(partial) {
  try {
    const data = await apiFetch("/api/profile", {
      method: "POST",
      body: JSON.stringify(partial),
    });
    applySnapshot(data);
  } catch (err) {
    showToast(err.message, true);
  }
}

async function runSeedDemo() {
  try {
    const data = await apiFetch("/api/demo/seed", { method: "POST" });
    applySnapshot(data);
    SoundEngine.success();
    showToast("Plantillas de México cargadas correctamente.");
  } catch (err) {
    showToast(err.message, true);
  }
}

async function checkSharedLinkOnBoot() {
  const qrParam = new URLSearchParams(window.location.search).get("qr");
  if (!qrParam) return;
  try {
    const data = await apiFetch(`/api/codi/qr/${encodeURIComponent(qrParam)}`);
    const req = data.codi_request;
    document.getElementById("sharedQrOverlay").classList.remove("hidden");
    document.getElementById("sharedQrBody").innerHTML = `
      <div id="sharedOverlaySvg" class="qr-stage"></div>
      <div class="codi-meta-card">
        <div><strong>Pago compartido:</strong> ${esc(req.subscription_name)}</div>
        <div><strong>Concepto:</strong> ${esc(req.concept)}</div>
        <div><strong>Cuota:</strong> ${Number(req.amount) === 0 ? "Monto abierto" : fmtMXN(req.amount)}</div>
        <div><strong>Recibe:</strong> ${esc(req.account_alias)} (${esc(req.account_holder_name)})</div>
        <div><strong>Pagos recibidos:</strong> ${req.paid_count} / ${req.expected_payers} (${fmtMXN(
      req.total_collected
    )})</div>
      </div>
      <button type="button" class="btn-pagar-cobalt btn-full" id="btnVerifySharedOverlay">
        Ya pagué — Verificar cobro CoDi
      </button>
    `;
    renderQrSvg(document.getElementById("sharedOverlaySvg"), req.qr_string);
    document.getElementById("btnVerifySharedOverlay").addEventListener("click", async () => {
      const btn = document.getElementById("btnVerifySharedOverlay");
      if (btn) {
        btn.disabled = true;
        btn.textContent = "Verificando pago...";
      }
      try {
        const res = await apiFetch(`/api/codi/qr/${req.id}/sync`, { method: "POST" });
        await checkSharedLinkOnBoot();
        if (state.currentUser) {
          await loadDashboard();
        }
        SoundEngine.success();
        showToast(
          res.newly_recorded > 0
            ? "Pago CoDi verificado y acreditado."
            : "Aún no se refleja un pago nuevo en tu banco."
        );
      } catch (err) {
        if (btn) {
          btn.disabled = false;
          btn.textContent = "Ya pagué — Verificar cobro CoDi";
        }
        showToast(err.message, true);
      }
    });
  } catch (err) {
    showToast(`QR compartido no disponible: ${err.message}`, true);
  }
}

/* ==========================================================================
   Eventos y Delegación Segura (Sin inline onclick)
   ========================================================================== */
/* ==========================================================================
   Autenticación: Inicio de Sesión, Registro y Usuario de Prueba
   ========================================================================== */
function showAuthError(msg) {
  const box = document.getElementById("authErrorBox");
  if (!box) return;
  if (!msg) {
    box.classList.add("hidden");
    box.textContent = "";
    return;
  }
  box.textContent = msg;
  box.classList.remove("hidden");
}

function setAuthMode(mode) {
  state.authMode = mode === "register" ? "register" : "login";
  const isReg = state.authMode === "register";
  document.getElementById("btnAuthTabLogin").classList.toggle("active", !isReg);
  document.getElementById("btnAuthTabRegister").classList.toggle("active", isReg);
  document.getElementById("btnAuthTabLogin").setAttribute("aria-selected", String(!isReg));
  document.getElementById("btnAuthTabRegister").setAttribute("aria-selected", String(isReg));

  document.getElementById("authNameWrap").classList.toggle("hidden", !isReg);
  document.getElementById("authNameInput").required = isReg;
  document.getElementById("authPasswordInput").setAttribute(
    "autocomplete",
    isReg ? "new-password" : "current-password"
  );
  document.getElementById("authFormTitle").textContent = isReg
    ? "Crea tu cuenta"
    : "Bienvenido de nuevo";
  document.getElementById("authFormSub").textContent = isReg
    ? "Guarda tus suscripciones, metas diarias y cuentas vinculadas en un lugar."
    : "Ingresa con tu cuenta o entra al instante como usuario de prueba.";
  document.getElementById("btnAuthSubmit").textContent = isReg
    ? "Crear cuenta"
    : "Iniciar sesión";
  showAuthError("");
}

function showAuthScreen(errorMsg = "") {
  stopQrPolling();
  if (state.tour.active) {
    clearTourListeners();
    state.tour.active = false;
    document.getElementById("tourOverlay").classList.add("hidden");
  }
  state.currentUser = null;
  document.getElementById("appShell").classList.add("hidden");
  document.getElementById("authScreen").classList.remove("hidden");
  showAuthError(errorMsg);
}

async function enterAuthenticatedApp(user) {
  state.currentUser = user;
  document.getElementById("authScreen").classList.add("hidden");
  document.getElementById("appShell").classList.remove("hidden");
  showAuthError("");

  await loadDashboard();
  switchTab("tab-inicio", false);

  const hasQrParam = Boolean(new URLSearchParams(window.location.search).get("qr"));
  if (!user.onboarding_completed && !hasQrParam) {
    setTimeout(() => startGuidedTour(0), 260);
  }
}

async function handleLogout() {
  try {
    await apiFetch("/api/auth/logout", { method: "POST", body: JSON.stringify({}) });
  } catch (_) {}
  SoundEngine.close();
  showAuthScreen("");
  showToast("Sesión cerrada correctamente.");
}

/* ==========================================================================
   Tutorial Guiado Interactivo (Sin Solapamiento + Arrastrable con Drag)
   ========================================================================== */
const TOUR_STEPS = [
  {
    tab: "tab-inicio",
    selectors: [],
    title: "Bienvenido a Kukulcán",
    body: "Kukulcán divide tus suscripciones, rentas y servicios en cuotas diarias pequeñas hasta 1 día antes de la fecha límite, y genera cobros directos con CoDi hacia tu banco sin retener tu dinero.",
    hint: "Te mostraremos paso a paso cada sección. Puedes arrastrar esta ventana desde su barra superior si deseas moverla.",
  },
  {
    tab: "tab-inicio",
    selectors: ["#homeHeroBanner"],
    preferSide: "bottom",
    scrollBlock: "start",
    title: "Tu progreso y ahorro",
    body: "El semicírculo te muestra cuánto llevas reunido de tu meta actual, junto a tu total ahorrado, Tu Ritmo semanal, tu racha diaria y los filtros Todas, Individual o Grupal.",
  },
  {
    tab: "tab-inicio",
    selectors: ["#planMorphTrack"],
    preferSide: "top",
    scrollBlock: "center",
    title: "Personaliza: Pluma o Serpiente",
    body: "Elige «pluma» para apartar cuotas diarias iguales, o «serpiente» para variar el monto cada día sumando exactamente lo mismo. Abajo ves lo que toca los próximos días.",
  },
  {
    tab: "tab-inicio",
    selectors: [".plan-daily-box"],
    preferSide: "right",
    scrollBlock: "center",
    title: "Plan diario y Pagar con CoDi",
    body: "Aquí ves el total exacto recomendado para apartar hoy (con margen anticipado de -1 día). Al presionar «Pagar con CoDi» generas un solo cobro que se reparte entre tus pagos de hoy.",
  },
  {
    tab: "tab-inicio",
    selectors: [
      ".desktop-sidebar .sidebar-nav-btn[data-target='tab-pagos']",
      ".mobile-bottom-nav .nav-tab[data-target='tab-pagos']",
    ],
    preferSide: "right",
    scrollBlock: "nearest",
    title: "Entra a tus Pagos periódicos",
    body: "En la sección Pagos ves el total mensual separado entre tu Cuenta individual y tu Cuenta grupal, filtros por categoría y vista en Cuadrícula o Lista.",
  },
  {
    tab: "tab-pagos",
    selectors: ["#btnOpenAddPaymentModal"],
    preferSide: "bottom",
    scrollBlock: "start",
    title: "Agrega pagos con plantillas y QR Grupal",
    body: "Desde aquí agregas suscripciones y recibos usando plantillas simples (Streaming, Música, Agua, Luz, Internet, Gas, Renta y Comida). En pagos compartidos puedes crear un «QR Grupal CoDi».",
  },
  {
    tab: "tab-tarjetas",
    selectors: ["#btnQuickLinkFirstBank", "#btnOpenAddCardModal", "#cardsCascadeStack"],
    preferSide: "bottom",
    scrollBlock: "start",
    title: "Vincula tu banco o tarjeta",
    body: "Para guardar tu dinero, cada usuario vincula aquí su cuenta bancaria (CLABE de 18 dígitos o últimos 4 dígitos de tarjeta) al Fondo Personal o Fondo Grupal. Todo se cifra antes de guardarse.",
  },
  {
    tab: "tab-perfil",
    selectors: ["#btnToggleEditProfile"],
    preferSide: "bottom",
    scrollBlock: "start",
    title: "Personaliza tu perfil",
    body: "Aquí personalizas tu nombre, foto de perfil, meta y celular CoDi, y revisas tu racha y comparativa. En «Ajustes» puedes configurar sonidos, privacidad, cerrar sesión o repetir este tutorial.",
  },
];

function pickVisibleElement(selectors) {
  for (const sel of selectors || []) {
    const candidates = document.querySelectorAll(sel);
    for (const el of candidates) {
      const rect = el.getBoundingClientRect();
      if (rect.width > 0 && rect.height > 0) {
        return el;
      }
    }
  }
  return null;
}

function clearTourListeners() {
  if (typeof state.tour.cleanupFn === "function") {
    state.tour.cleanupFn();
    state.tour.cleanupFn = null;
  }
}

function rectOverlapArea(a, b) {
  const xOverlap = Math.max(0, Math.min(a.right, b.right) - Math.max(a.left, b.left));
  const yOverlap = Math.max(0, Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top));
  return xOverlap * yOverlap;
}

function computeNonOverlappingTourPos(spRect, popW, popH, vw, vh, preferSide) {
  const margin = 12;
  const gap = 18;
  const clampX = (x) => Math.max(margin, Math.min(vw - popW - margin, Math.round(x)));
  const clampY = (y) => Math.max(margin, Math.min(vh - popH - margin, Math.round(y)));

  const spRight = spRect.left + spRect.width;
  const spBottom = spRect.top + spRect.height;
  const spCx = spRect.left + spRect.width / 2;
  const spCy = spRect.top + spRect.height / 2;

  const paddedTarget = {
    left: spRect.left - 8,
    top: spRect.top - 8,
    right: spRight + 8,
    bottom: spBottom + 8,
  };

  const rawCandidates = [
    // Derecha (alineado arriba, centro y abajo)
    { side: "right", left: spRight + gap, top: spRect.top },
    { side: "right", left: spRight + gap, top: spCy - popH / 2 },
    { side: "right", left: spRight + gap, top: spBottom - popH },
    // Izquierda
    { side: "left", left: spRect.left - popW - gap, top: spRect.top },
    { side: "left", left: spRect.left - popW - gap, top: spCy - popH / 2 },
    { side: "left", left: spRect.left - popW - gap, top: spBottom - popH },
    // Abajo (centrado, izquierda, derecha)
    { side: "bottom", left: spCx - popW / 2, top: spBottom + gap },
    { side: "bottom", left: spRect.left, top: spBottom + gap },
    { side: "bottom", left: spRight - popW, top: spBottom + gap },
    // Arriba (centrado, izquierda, derecha)
    { side: "top", left: spCx - popW / 2, top: spRect.top - popH - gap },
    { side: "top", left: spRect.left, top: spRect.top - popH - gap },
    { side: "top", left: spRight - popW, top: spRect.top - popH - gap },
    // Esquinas libres del viewport como respaldo sin obstrucción
    { side: "corner", left: vw - popW - margin, top: vh - popH - margin },
    { side: "corner", left: margin, top: vh - popH - margin },
    { side: "corner", left: vw - popW - margin, top: margin },
    { side: "corner", left: margin, top: margin },
  ];

  const scored = rawCandidates.map((c) => {
    const left = clampX(c.left);
    const top = clampY(c.top);
    const box = { left, top, right: left + popW, bottom: top + popH };
    const overlap = rectOverlapArea(box, paddedTarget);
    const cx = left + popW / 2;
    const cy = top + popH / 2;
    const dist = Math.hypot(cx - spCx, cy - spCy);
    const prefPenalty = preferSide && c.side === preferSide ? 0 : c.side === "corner" ? 2 : 1;
    return { left, top, overlap, prefPenalty, dist };
  });

  scored.sort((a, b) => {
    const aHasOv = a.overlap > 0 ? 1 : 0;
    const bHasOv = b.overlap > 0 ? 1 : 0;
    if (aHasOv !== bHasOv) return aHasOv - bHasOv;
    if (a.overlap !== b.overlap) return a.overlap - b.overlap;
    if (a.prefPenalty !== b.prefPenalty) return a.prefPenalty - b.prefPenalty;
    return a.dist - b.dist;
  });

  return scored[0];
}

function positionTourElements() {
  if (!state.tour.active) return;
  const step = TOUR_STEPS[state.tour.stepIndex];
  const overlay = document.getElementById("tourOverlay");
  const dimmer = document.getElementById("tourDimmerCenter");
  const ring = document.getElementById("tourSpotlightRing");
  const popover = document.getElementById("tourPopover");
  if (!step || overlay.classList.contains("hidden")) return;

  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const popRect = popover.getBoundingClientRect();
  const popW = popRect.width || Math.min(364, vw - 24);
  const popH = popRect.height || 236;

  const target = pickVisibleElement(step.selectors);
  if (!target) {
    dimmer.classList.remove("hidden");
    ring.classList.add("hidden");
    if (!state.tour.userDragged) {
      popover.style.left = `${Math.max(12, Math.round((vw - popW) / 2))}px`;
      popover.style.top = `${Math.max(12, Math.round((vh - popH) / 2))}px`;
    } else {
      const curL = parseFloat(popover.style.left) || 12;
      const curT = parseFloat(popover.style.top) || 12;
      popover.style.left = `${Math.max(8, Math.min(vw - popW - 8, Math.round(curL)))}px`;
      popover.style.top = `${Math.max(8, Math.min(vh - popH - 8, Math.round(curT)))}px`;
    }
    return;
  }

  dimmer.classList.add("hidden");
  const rect = target.getBoundingClientRect();
  const pad = 6;
  const spTop = Math.max(4, rect.top - pad);
  const spLeft = Math.max(4, rect.left - pad);
  const spWidth = Math.min(vw - spLeft - 4, rect.width + pad * 2);
  const spHeight = Math.min(vh - spTop - 4, rect.height + pad * 2);

  const targetRadius = window.getComputedStyle(target).borderRadius || "16px";
  ring.classList.remove("hidden");
  ring.style.borderRadius = targetRadius;
  ring.style.top = `${Math.round(spTop)}px`;
  ring.style.left = `${Math.round(spLeft)}px`;
  ring.style.width = `${Math.round(spWidth)}px`;
  ring.style.height = `${Math.round(spHeight)}px`;

  if (state.tour.userDragged) {
    const curL = parseFloat(popover.style.left) || 12;
    const curT = parseFloat(popover.style.top) || 12;
    popover.style.left = `${Math.max(8, Math.min(vw - popW - 8, Math.round(curL)))}px`;
    popover.style.top = `${Math.max(8, Math.min(vh - popH - 8, Math.round(curT)))}px`;
    return;
  }

  const best = computeNonOverlappingTourPos(
    { left: spLeft, top: spTop, width: spWidth, height: spHeight },
    popW,
    popH,
    vw,
    vh,
    step.preferSide || null
  );
  popover.style.left = `${best.left}px`;
  popover.style.top = `${best.top}px`;
}

function initTourPopoverDrag() {
  const popover = document.getElementById("tourPopover");
  const handle = document.getElementById("tourDragHandle");
  if (!popover || !handle) return;

  let dragging = false;
  let pointerId = null;
  let startX = 0;
  let startY = 0;
  let origLeft = 0;
  let origTop = 0;

  handle.addEventListener("pointerdown", (e) => {
    if (e.target.closest("#btnTourSkip")) return;
    if (e.button !== undefined && e.button !== 0) return;

    dragging = true;
    pointerId = e.pointerId;
    const rect = popover.getBoundingClientRect();
    startX = e.clientX;
    startY = e.clientY;
    origLeft = rect.left;
    origTop = rect.top;

    popover.classList.add("is-dragging");
    state.tour.userDragged = true;
    try {
      handle.setPointerCapture(pointerId);
    } catch (_) {}
    e.preventDefault();
  });

  handle.addEventListener("pointermove", (e) => {
    if (!dragging || e.pointerId !== pointerId) return;
    const dx = e.clientX - startX;
    const dy = e.clientY - startY;
    const popRect = popover.getBoundingClientRect();
    const maxL = Math.max(8, window.innerWidth - popRect.width - 8);
    const maxT = Math.max(8, window.innerHeight - popRect.height - 8);
    const nextL = Math.max(8, Math.min(maxL, Math.round(origLeft + dx)));
    const nextT = Math.max(8, Math.min(maxT, Math.round(origTop + dy)));
    popover.style.left = `${nextL}px`;
    popover.style.top = `${nextT}px`;
  });

  const endDrag = (e) => {
    if (!dragging || (pointerId !== null && e.pointerId !== pointerId)) return;
    dragging = false;
    popover.classList.remove("is-dragging");
    try {
      if (pointerId !== null) handle.releasePointerCapture(pointerId);
    } catch (_) {}
    pointerId = null;
  };

  handle.addEventListener("pointerup", endDrag);
  handle.addEventListener("pointercancel", endDrag);
}

function renderTourStep(idx) {
  clearTourListeners();
  const total = TOUR_STEPS.length;
  const clamped = Math.max(0, Math.min(total - 1, idx));
  state.tour.stepIndex = clamped;
  state.tour.interactedCurrentStep = false;
  state.tour.userDragged = false;

  const step = TOUR_STEPS[clamped];
  if (step.tab) {
    switchTab(step.tab, false);
  }

  document.getElementById("tourStepBadge").textContent = `Paso ${clamped + 1} de ${total}`;
  document.getElementById("tourProgressFill").style.width = `${((clamped + 1) / total) * 100}%`;
  document.getElementById("tourTitle").textContent = step.title;
  document.getElementById("tourBody").textContent = step.body;

  const prevBtn = document.getElementById("btnTourPrev");
  const nextBtn = document.getElementById("btnTourNext");
  prevBtn.classList.toggle("hidden", clamped === 0);
  nextBtn.textContent = clamped === total - 1 ? "Empezar a usar Kukulcán" : "Siguiente";

  const overlay = document.getElementById("tourOverlay");
  overlay.classList.remove("hidden");

  requestAnimationFrame(() => {
    const target = pickVisibleElement(step.selectors);
    if (target) {
      target.scrollIntoView({ behavior: "auto", block: step.scrollBlock || "center" });
    }
    positionTourElements();
    setTimeout(() => positionTourElements(), 120);
  });
}

function startGuidedTour(startIdx = 0) {
  state.tour.active = true;
  SoundEngine.open();
  renderTourStep(startIdx);
}

async function finishGuidedTour() {
  clearTourListeners();
  state.tour.active = false;
  document.getElementById("tourOverlay").classList.add("hidden");
  document.getElementById("tourDimmerCenter").classList.add("hidden");
  document.getElementById("tourSpotlightRing").classList.add("hidden");
  SoundEngine.success();

  if (state.currentUser) {
    state.currentUser.onboarding_completed = true;
  }
  try {
    const res = await apiFetch("/api/onboarding/complete", {
      method: "POST",
      body: JSON.stringify({}),
    });
    if (res.user) state.currentUser = res.user;
  } catch (_) {}
}

/* ==========================================================================
   Cierre de Menús y Ventanas con la tecla Esc o Clic Fuera
   ========================================================================== */
function closeTopmostOverlayOnEscape() {
  const confirmModal = document.getElementById("modalConfirmAction");
  if (confirmModal && !confirmModal.classList.contains("hidden")) {
    SoundEngine.close();
    closeConfirmDialog();
    return true;
  }

  const sheetOrder = [
    { id: "modalInviteGroup" },
    { id: "modalFriendProfile", extra: () => { state.activeFriendModalUid = null; } },
    { id: "modalTermsLegal" },
    { id: "modalLinkBank", extra: () => { state.pendingReturnToCodi = false; } },
    { id: "modalAddCard" },
    { id: "modalAddPayment" },
    { id: "modalCodiPay", extra: () => stopQrPolling() },
    { id: "sharedQrOverlay", extra: () => window.history.replaceState({}, "", "/") },
  ];

  for (const item of sheetOrder) {
    const el = document.getElementById(item.id);
    if (el && !el.classList.contains("hidden")) {
      SoundEngine.close();
      if (typeof item.extra === "function") item.extra();
      el.classList.add("hidden");
      return true;
    }
  }

  const editProfileForm = document.getElementById("formEditProfile");
  if (editProfileForm && !editProfileForm.classList.contains("hidden")) {
    SoundEngine.close();
    editProfileForm.classList.add("hidden");
    return true;
  }

  if (state.tour.active) {
    finishGuidedTour();
    showToast("Tutorial cerrado. Puedes repetirlo cuando quieras desde Ajustes.");
    return true;
  }
  return false;
}

/* ==========================================================================
   Eventos y Delegación Segura (Sin inline onclick)
   ========================================================================== */
document.addEventListener("DOMContentLoaded", () => {
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  }

  // Atajo global con tecla Esc para salir de cualquier menú o ventana modal
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      if (closeTopmostOverlayOnEscape()) {
        e.preventDefault();
      }
    }
  });

  // Cerrar ventanas al hacer clic en el fondo oscuro
  document.querySelectorAll(".sheet-backdrop").forEach((backdrop) => {
    backdrop.addEventListener("click", (e) => {
      if (e.target !== backdrop) return;
      SoundEngine.close();
      if (backdrop.id === "modalCodiPay") stopQrPolling();
      if (backdrop.id === "modalLinkBank") state.pendingReturnToCodi = false;
      if (backdrop.id === "sharedQrOverlay") window.history.replaceState({}, "", "/");
      backdrop.classList.add("hidden");
    });
  });

  document.getElementById("modalConfirmAction").addEventListener("click", (e) => {
    if (e.target.id === "modalConfirmAction") {
      SoundEngine.close();
      closeConfirmDialog();
    }
  });

  // Reposicionar tutorial al redimensionar o hacer scroll
  window.addEventListener("resize", () => {
    if (state.tour.active) positionTourElements();
  });
  window.addEventListener(
    "scroll",
    () => {
      if (state.tour.active) positionTourElements();
    },
    true
  );

  // Controles de pantalla de inicio de sesión / registro / usuario de prueba
  document.querySelectorAll("#authModePill .auth-mode-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      SoundEngine.tap();
      setAuthMode(btn.dataset.authMode);
    });
  });

  document.getElementById("btnToggleAuthPw").addEventListener("click", () => {
    SoundEngine.tap();
    const pwInp = document.getElementById("authPasswordInput");
    pwInp.type = pwInp.type === "password" ? "text" : "password";
  });

  const openLegalDocModal = (title, sourceId, wrapOrdered) => {
    SoundEngine.open();
    const src = document.getElementById(sourceId);
    const dst = document.getElementById("modalTermsLegalBody");
    const heading = document.querySelector("#modalTermsLegal h3");
    if (heading) heading.textContent = title;
    if (src && dst) {
      dst.innerHTML = wrapOrdered
        ? `<ol class="terms-legal-ol">${src.innerHTML}</ol>`
        : `<div class="terms-legal-privacy">${src.innerHTML}</div>`;
    }
    document.getElementById("modalTermsLegal").classList.remove("hidden");
  };

  const btnAuthTerms = document.getElementById("btnOpenTermsFromAuth");
  if (btnAuthTerms) {
    btnAuthTerms.addEventListener("click", () =>
      openLegalDocModal("Términos y condiciones de uso", "termsLegalContent", true)
    );
  }

  const btnAuthPrivacy = document.getElementById("btnOpenPrivacyFromAuth");
  if (btnAuthPrivacy) {
    btnAuthPrivacy.addEventListener("click", () =>
      openLegalDocModal("Aviso de privacidad (LFPDPPP)", "privacyNoticeContent", false)
    );
  }

  document.getElementById("formAuth").addEventListener("submit", async (e) => {
    e.preventDefault();
    showAuthError("");
    const email = document.getElementById("authEmailInput").value.trim();
    const password = document.getElementById("authPasswordInput").value;
    const displayName = document.getElementById("authNameInput").value.trim();
    const isReg = state.authMode === "register";

    const submitBtn = document.getElementById("btnAuthSubmit");
    submitBtn.disabled = true;
    submitBtn.textContent = isReg ? "Creando cuenta..." : "Entrando...";

    try {
      const endpoint = isReg ? "/api/auth/register" : "/api/auth/login";
      const payload = isReg
        ? { display_name: displayName, email, password }
        : { email, password };
      const res = await apiFetch(endpoint, {
        method: "POST",
        body: JSON.stringify(payload),
      });
      SoundEngine.success();
      document.getElementById("authPasswordInput").value = "";
      await enterAuthenticatedApp(res.user);
    } catch (err) {
      showAuthError(err.message);
      SoundEngine.warn();
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = isReg ? "Crear cuenta" : "Iniciar sesión";
    }
  });

  document.getElementById("btnAuthDemo").addEventListener("click", async () => {
    const demoBtn = document.getElementById("btnAuthDemo");
    demoBtn.disabled = true;
    showAuthError("");
    try {
      const res = await apiFetch("/api/auth/demo", {
        method: "POST",
        body: JSON.stringify({}),
      });
      SoundEngine.success();
      await enterAuthenticatedApp(res.user);
    } catch (err) {
      showAuthError(err.message);
      SoundEngine.warn();
    } finally {
      demoBtn.disabled = false;
    }
  });

  // Botones y arrastre del tutorial interactivo
  initTourPopoverDrag();
  document.getElementById("btnTourNext").addEventListener("click", () => {
    SoundEngine.tap();
    if (state.tour.stepIndex >= TOUR_STEPS.length - 1) {
      finishGuidedTour();
      switchTab("tab-inicio", false);
      showToast("Tutorial completado. Ya puedes usar Kukulcán.");
    } else {
      renderTourStep(state.tour.stepIndex + 1);
    }
  });
  document.getElementById("btnTourPrev").addEventListener("click", () => {
    SoundEngine.tap();
    renderTourStep(state.tour.stepIndex - 1);
  });
  document.getElementById("btnTourSkip").addEventListener("click", () => {
    finishGuidedTour();
    showToast("Tutorial omitido. Puedes repetirlo desde Ajustes.");
  });

  // Cerrar sesión (Sidebar PC y Ajustes)
  document.getElementById("btnSidebarLogout").addEventListener("click", handleLogout);
  document.getElementById("btnSettingsLogout").addEventListener("click", handleLogout);

  // Repetir tutorial desde Ajustes
  document.getElementById("btnSettingsReplayTour").addEventListener("click", async () => {
    try {
      const res = await apiFetch("/api/onboarding/reset", {
        method: "POST",
        body: JSON.stringify({}),
      });
      if (res.user) state.currentUser = res.user;
    } catch (_) {}
    startGuidedTour(0);
  });

  // Navegación sincronizada (Sidebar 5 ítems PC + Barra inferior 5 ítems Móvil)
  document.querySelectorAll(".nav-tab, .sidebar-nav-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.target));
  });

  // Accesos rápidos globales
  document.getElementById("btnSidebarQuickAdd").addEventListener("click", openAddPaymentModal);
  document.getElementById("btnMobileQuickAdd").addEventListener("click", openAddPaymentModal);
  document.getElementById("btnMobileQuickQr").addEventListener("click", openDailyPlanCodiSheet);
  document.getElementById("btnHomeAvatar").addEventListener("click", () => switchTab("tab-perfil"));
  document.getElementById("btnHeroStreak").addEventListener("click", () => switchTab("tab-perfil"));

  // Filtro de cuenta en Hero (Todas | Individual | Grupal)
  document.querySelectorAll("#heroScopePill .scope-pill-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      SoundEngine.tap();
      state.activeScopeFilter = btn.dataset.scope;
      renderChromeStatus();
      renderSection1Home();
      renderSection2Payments();
    });
  });

  // Privacidad de saldos (Inicio y Pagos)
  const togglePrivacy = () => {
    SoundEngine.tap();
    updateProfileField({ hide_balance: !state.profile.hide_balance });
  };
  document.getElementById("btnToggleBalance").addEventListener("click", togglePrivacy);
  document.getElementById("btnToggleBalancePagos").addEventListener("click", togglePrivacy);

  // Links de Inicio a Pagos
  document.getElementById("btnGoToPeriodic").addEventListener("click", () => switchTab("tab-pagos"));
  document.getElementById("btnViewAllSubs").addEventListener("click", () => switchTab("tab-pagos"));

  // Tipo de pago (Pluma <-> Serpiente + Semilla)
  document.getElementById("btnPlanPluma").addEventListener("click", () => {
    if (state.profile.plan_mode !== "pluma") {
      SoundEngine.morph();
      updateProfileField({ plan_mode: "pluma" });
    }
  });
  document.getElementById("btnPlanSerpiente").addEventListener("click", () => {
    if (state.profile.plan_mode !== "serpiente") {
      SoundEngine.morph();
      updateProfileField({ plan_mode: "serpiente" });
    }
  });
  document.getElementById("btnChangeSeed").addEventListener("click", () => {
    SoundEngine.morph();
    updateProfileField({ regenerate_seed: true });
    showToast("Semilla aleatoria actualizada.");
  });

  document.getElementById("btnPayTodayCodi").addEventListener("click", openDailyPlanCodiSheet);

  document.getElementById("selectCarouselRank").addEventListener("change", (e) => {
    SoundEngine.tap();
    updateProfileField({ ranking_criterion: e.target.value });
  });

  // Sección 2: filtros Cuenta Individual/Grupal, categorías y vista Cuadrícula/Lista
  const toggleScopeFilter = (scope) => {
    SoundEngine.tap();
    state.activeScopeFilter = state.activeScopeFilter === scope ? "all" : scope;
    renderChromeStatus();
    renderSection1Home();
    renderSection2Payments();
  };
  document.getElementById("btnFilterScopeIndiv").addEventListener("click", () => toggleScopeFilter("individual"));
  document.getElementById("btnFilterScopeGroup").addEventListener("click", () => toggleScopeFilter("grupal"));

  document.querySelectorAll("#paymentFilterChips .filter-pill-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      SoundEngine.tap();
      document.querySelectorAll("#paymentFilterChips .filter-pill-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.activePaymentFilter = btn.dataset.cat;
      renderSection2Payments();
    });
  });

  document.getElementById("btnViewGrid").addEventListener("click", () => {
    SoundEngine.tap();
    state.pagosViewMode = "grid";
    renderSection2Payments();
  });
  document.getElementById("btnViewList").addEventListener("click", () => {
    SoundEngine.tap();
    state.pagosViewMode = "list";
    renderSection2Payments();
  });

  // Sección 5: Ajustes
  document.getElementById("setPlanModeSelect").addEventListener("change", (e) => {
    SoundEngine.morph();
    updateProfileField({ plan_mode: e.target.value });
  });
  document.getElementById("btnSettingsNewSeed").addEventListener("click", () => {
    SoundEngine.morph();
    updateProfileField({ regenerate_seed: true });
    showToast("Semilla aleatoria Serpiente regenerada.");
  });
  document.getElementById("chkSettingSound").addEventListener("change", (e) => {
    SoundEngine.enabled = e.target.checked;
    if (e.target.checked) SoundEngine.tap();
    updateProfileField({ sound_enabled: e.target.checked });
  });
  document.getElementById("chkSettingPrivacy").addEventListener("change", (e) => {
    SoundEngine.tap();
    updateProfileField({ hide_balance: e.target.checked });
  });
  document.getElementById("btnSettingsSeedDemo").addEventListener("click", runSeedDemo);

  // Pop-up Agregar Pago + Plantillas con carrusel de logos
  document.getElementById("payDueDateInput").value = new Date(Date.now() + 11 * 86400000)
    .toISOString()
    .slice(0, 10);
  document.getElementById("btnOpenAddPaymentModal").addEventListener("click", openAddPaymentModal);

  const btnToggleTemplates = document.getElementById("btnToggleTemplates");
  const templatesExplorer = document.getElementById("templatesExplorer");
  if (btnToggleTemplates && templatesExplorer) {
    btnToggleTemplates.addEventListener("click", () => {
      SoundEngine.tap();
      state.templatesExpanded = !state.templatesExpanded;
      templatesExplorer.classList.toggle("hidden", !state.templatesExpanded);
      btnToggleTemplates.classList.toggle("is-open", state.templatesExpanded);
      btnToggleTemplates.setAttribute("aria-expanded", String(state.templatesExpanded));
    });
  }

  const btnClosePlans = document.getElementById("btnCloseTemplatePlans");
  if (btnClosePlans) {
    btnClosePlans.addEventListener("click", () => {
      SoundEngine.tap();
      state.activeTemplateBrand = null;
      clearSelectedTemplateForm();
      renderBrandCarousel();
      renderTemplatesRow();
    });
  }

  document.getElementById("templateBrandCarousel").addEventListener("click", (e) => {
    const tile = e.target.closest("[data-brand-key]");
    if (tile) selectTemplateBrand(tile.dataset.brandKey);
  });

  document.getElementById("templateCardsRow").addEventListener("click", (e) => {
    const card = e.target.closest("[data-tpl-id]");
    if (card) applyTemplateById(card.dataset.tplId);
  });

  document.querySelectorAll("#payTypeSelector .seg-3-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      SoundEngine.tap();
      document.querySelectorAll("#payTypeSelector .seg-3-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      document.getElementById("payCategoryInput").value = btn.dataset.type;
      updatePaymentReviewPreview();
    });
  });

  document.querySelectorAll("#payGroupSelector .seg-2-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      SoundEngine.tap();
      setPaymentGroupUI(btn.dataset.group);
    });
  });

  ["payAmountInput", "payCycleSelect", "payDueDateInput", "payParticipantsInput"].forEach((id) => {
    document.getElementById(id).addEventListener("input", updatePaymentReviewPreview);
    document.getElementById(id).addEventListener("change", updatePaymentReviewPreview);
  });

  document.getElementById("formAddPayment").addEventListener("submit", async (e) => {
    e.preventDefault();
    const submitBtn = e.target.querySelector('button[type="submit"]');
    const origLabel = submitBtn ? submitBtn.textContent : "";
    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.textContent = "Guardando pago...";
    }
    try {
      const groupVal = document.getElementById("payGroupInput").value;
      const participantsCount =
        groupVal === "grupal"
          ? Math.max(2, Math.min(10, parseInt(document.getElementById("payParticipantsInput").value || "2", 10)))
          : 1;
      const payload = {
        name: document.getElementById("payNameInput").value,
        category: document.getElementById("payCategoryInput").value,
        subscription_group: groupVal,
        service_subtype: document.getElementById("paySubtypeInput").value,
        billing_cycle: document.getElementById("payCycleSelect").value,
        saving_frequency: "diario",
        total_amount: parseFloat(document.getElementById("payAmountInput").value),
        next_due_date: document.getElementById("payDueDateInput").value,
        participants_count: participantsCount,
        destination_account_id: parseInt(document.getElementById("payAccountSelect").value, 10),
        notes: document.getElementById("payNotesInput").value,
        review_status: "CONFIRMADO",
      };
      await apiFetch("/api/subscriptions", { method: "POST", body: JSON.stringify(payload) });
      document.getElementById("payNameInput").value = "";
      document.getElementById("payAmountInput").value = "";
      document.getElementById("payNotesInput").value = "";
      state.activeTemplateBrand = null;
      state.selectedTemplateId = null;
      document.getElementById("modalAddPayment").classList.add("hidden");
      await loadDashboard();
      SoundEngine.success();
      showToast("Pago agregado y sumado a tu cuenta.");
    } catch (err) {
      showToast(err.message, true);
    } finally {
      if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.textContent = origLabel;
      }
    }
  });

  // Pop-up Agregar Tarjeta / Fondo bancario
  document.getElementById("btnOpenAddCardModal").addEventListener("click", () => {
    SoundEngine.open();
    document.getElementById("modalAddCard").classList.remove("hidden");
  });

  const quickLinkBtn = document.getElementById("btnQuickLinkFirstBank");
  if (quickLinkBtn) {
    quickLinkBtn.addEventListener("click", () => {
      const target = state.accounts.find((a) => !a.is_bank_linked) || state.accounts[0];
      if (target) openLinkBankModal(target.id, false);
    });
  }

  document.querySelectorAll("#cardScopeSelector .seg-2-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      SoundEngine.tap();
      document.querySelectorAll("#cardScopeSelector .seg-2-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      document.getElementById("cardScopeInput").value = btn.dataset.scope;
    });
  });

  document.querySelectorAll("#cardColorPicker .swatch").forEach((sw) => {
    sw.addEventListener("click", () => {
      SoundEngine.tap();
      document.querySelectorAll("#cardColorPicker .swatch").forEach((s) => s.classList.remove("selected"));
      sw.classList.add("selected");
      document.getElementById("cardColorInput").value = sw.dataset.color;
    });
  });

  document.getElementById("formAddCard").addEventListener("submit", async (e) => {
    e.preventDefault();
    const clabeVal = document.getElementById("cardClabeInput").value.trim().replace(/\s+/g, "");
    const last4Val = document.getElementById("cardLast4Input").value.trim();
    if (!clabeVal && !/^\d{4}$/.test(last4Val)) {
      showToast("Ingresa tu CLABE de 18 dígitos o los últimos 4 dígitos de tu tarjeta.", true);
      return;
    }
    try {
      const payload = {
        account_scope: document.getElementById("cardScopeInput").value,
        alias: document.getElementById("cardAliasInput").value,
        bank_name: document.getElementById("cardBankSelect").value,
        card_type: "fondo_codi",
        holder_name: document.getElementById("cardHolderInput").value,
        card_last4: last4Val,
        clabe: clabeVal,
        card_color: document.getElementById("cardColorInput").value,
        register_in_pey: document.getElementById("cardRegisterPeyChk").checked,
      };
      const res = await apiFetch("/api/accounts", { method: "POST", body: JSON.stringify(payload) });
      if (res.account) state.selectedAccountId = res.account.id;
      e.target.reset();
      document.getElementById("modalAddCard").classList.add("hidden");
      await loadDashboard();
      SoundEngine.success();
      showToast("Tarjeta y cuenta bancaria guardadas de forma segura.");
    } catch (err) {
      showToast(err.message, true);
    }
  });

  // Pop-up Vincular Cuenta Bancaria a un Fondo existente
  document.getElementById("formLinkBank").addEventListener("submit", async (e) => {
    e.preventDefault();
    const accId = parseInt(document.getElementById("linkBankAccountId").value || "0", 10);
    const acc = state.accounts.find((a) => a.id === accId);
    const clabeVal = document.getElementById("linkBankClabeInput").value.trim().replace(/\s+/g, "");
    const last4Val = document.getElementById("linkBankLast4Input").value.trim();
    const keepExisting = Boolean(acc && (acc.has_clabe || acc.is_bank_linked));
    if (!clabeVal && !/^\d{4}$/.test(last4Val) && !keepExisting) {
      showToast("Ingresa tu CLABE de 18 dígitos o los últimos 4 dígitos de tu tarjeta.", true);
      return;
    }
    try {
      const payload = {
        alias: document.getElementById("linkBankAliasInput").value,
        bank_name: document.getElementById("linkBankNameSelect").value,
        holder_name: document.getElementById("linkBankHolderInput").value,
        card_last4: last4Val,
        clabe: clabeVal,
        register_in_pey: document.getElementById("linkBankRegisterPeyChk").checked,
      };
      const res = await apiFetch(`/api/accounts/${accId}/link-bank`, {
        method: "POST",
        body: JSON.stringify(payload),
      });
      document.getElementById("modalLinkBank").classList.add("hidden");
      await loadDashboard();
      if (state.pendingReturnToCodi) {
        state.pendingReturnToCodi = false;
        document.getElementById("codiAccountSelect").value = String(accId);
        updateCodiBankAlert();
      }
      SoundEngine.success();
      showToast(res.notice || "Cuenta bancaria vinculada a tu fondo.");
    } catch (err) {
      showToast(err.message, true);
    }
  });

  // Sección 4: Edición de Perfil, Foto Propia e ID de Usuario
  const btnCopyUid = document.getElementById("btnCopyUserId");
  if (btnCopyUid) {
    btnCopyUid.addEventListener("click", () => {
      const uid = state.profile.public_user_id || "";
      if (uid) copyTextSafe(uid, `Tu ID ${uid} fue copiado al portapapeles.`);
    });
  }

  const formSearchUsers = document.getElementById("formSearchUsers");
  const inpSearchUserId = document.getElementById("inpSearchUserId");
  if (formSearchUsers && inpSearchUserId) {
    formSearchUsers.addEventListener("submit", (e) => {
      e.preventDefault();
      SoundEngine.tap();
      runUserSearch(inpSearchUserId.value);
    });
    inpSearchUserId.addEventListener("input", () => {
      if (!inpSearchUserId.value.trim()) {
        runUserSearch("");
      }
    });
  }

  const searchResBox = document.getElementById("userSearchResults");
  if (searchResBox) {
    searchResBox.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-copy-uid]");
      if (btn) {
        copyTextSafe(btn.dataset.copyUid, `ID ${btn.dataset.copyUid} copiado.`);
      }
    });
  }

  document.getElementById("btnToggleEditProfile").addEventListener("click", () => {
    SoundEngine.tap();
    document.getElementById("formEditProfile").classList.toggle("hidden");
  });

  const fileInputAvatar = document.getElementById("inpProfAvatarFile");
  document.getElementById("avatarPicker").addEventListener("click", (e) => {
    const uploadBtn = e.target.closest("[data-upload-avatar]");
    if (uploadBtn && fileInputAvatar) {
      SoundEngine.tap();
      fileInputAvatar.click();
      return;
    }
    const btn = e.target.closest("[data-emblem]");
    if (!btn) return;
    SoundEngine.tap();
    state.pendingAvatarKey = btn.dataset.emblem;
    renderAvatarPickerUI(state.pendingAvatarKey, state.pendingCustomAvatar || "");
    document.getElementById("profAvatarBig").innerHTML = getProfileAvatarHtml(
      state.pendingAvatarKey,
      state.pendingAvatarKey === "custom" ? state.pendingCustomAvatar || "" : ""
    );
  });

  if (fileInputAvatar) {
    fileInputAvatar.addEventListener("change", async () => {
      const file = fileInputAvatar.files && fileInputAvatar.files[0];
      if (!file) return;
      try {
        const resizedDataUrl = await resizeAvatarImageFile(file);
        state.pendingCustomAvatar = resizedDataUrl;
        state.pendingAvatarKey = "custom";
        renderAvatarPickerUI("custom", resizedDataUrl);
        document.getElementById("profAvatarBig").innerHTML = getProfileAvatarHtml("custom", resizedDataUrl);
        SoundEngine.success();
        showToast("Foto cargada. Presiona «Guardar cambios» para aplicarla.");
      } catch (err) {
        showToast(err.message, true);
        SoundEngine.warn();
      } finally {
        fileInputAvatar.value = "";
      }
    });
  }

  document.getElementById("formEditProfile").addEventListener("submit", async (e) => {
    e.preventDefault();
    const chosenKey = state.pendingAvatarKey || "kukulcan";
    const payload = {
      avatar_emoji: chosenKey,
      avatar_custom_data: chosenKey === "custom" ? state.pendingCustomAvatar || "" : "",
      display_name: document.getElementById("inpProfName").value,
      bio_goal: document.getElementById("inpProfBio").value,
      phone: document.getElementById("inpProfPhone").value,
    };
    await updateProfileField(payload);
    document.getElementById("formEditProfile").classList.add("hidden");
    SoundEngine.success();
    showToast("Perfil actualizado.");
  });

  // Sección Amigos e Invitaciones a Grupos
  const btnAmigosCopyUid = document.getElementById("btnAmigosCopyUid");
  if (btnAmigosCopyUid) {
    btnAmigosCopyUid.addEventListener("click", () => {
      const uid = state.profile.public_user_id || "";
      if (uid) copyTextSafe(uid, `Tu ID ${uid} fue copiado al portapapeles.`);
    });
  }

  const formFriendsSearch = document.getElementById("formFriendsAddSearch");
  const inpFriendSearch = document.getElementById("inpFriendSearchQuery");
  if (formFriendsSearch && inpFriendSearch) {
    formFriendsSearch.addEventListener("submit", (e) => {
      e.preventDefault();
      SoundEngine.tap();
      runFriendsAddSearch(inpFriendSearch.value);
    });
    inpFriendSearch.addEventListener("input", () => {
      if (!inpFriendSearch.value.trim()) runFriendsAddSearch("");
    });
  }

  const friendSearchBox = document.getElementById("friendSearchResults");
  if (friendSearchBox) {
    friendSearchBox.addEventListener("click", async (e) => {
      const addBtn = e.target.closest("[data-add-friend-uid]");
      if (!addBtn) return;
      try {
        const res = await apiFetch("/api/friends", {
          method: "POST",
          body: JSON.stringify({ public_user_id: addBtn.dataset.addFriendUid }),
        });
        applySnapshot(res);
        SoundEngine.success();
        showToast("Amigo agregado correctamente.");
        runFriendsAddSearch(inpFriendSearch ? inpFriendSearch.value : "");
      } catch (err) {
        showToast(err.message, true);
      }
    });
  }

  const inviteSubSel = document.getElementById("inviteGroupSubSelect");
  if (inviteSubSel) {
    inviteSubSel.addEventListener("change", renderInviteGroupModalContent);
  }

  const btnGoToAmigos = document.getElementById("btnGoToAmigosFromInvite");
  if (btnGoToAmigos) {
    btnGoToAmigos.addEventListener("click", () => {
      SoundEngine.tap();
      document.getElementById("modalInviteGroup").classList.add("hidden");
      switchTab("tab-amigos");
    });
  }

  const capBannerEl = document.getElementById("inviteCapacityBanner");
  if (capBannerEl) {
    capBannerEl.addEventListener("click", (e) => {
      const expBtn = e.target.closest("[data-expand-sub]");
      if (!expBtn) return;
      const subId = parseInt(expBtn.dataset.expandSub, 10);
      const sub = (state.subscriptions || []).find((s) => s.id === subId);
      if (sub) promptExpandGroupCapacity(sub, null);
    });
  }

  const inviteChecklist = document.getElementById("inviteFriendsChecklist");
  if (inviteChecklist) {
    inviteChecklist.addEventListener("click", async (e) => {
      const invBtn = e.target.closest("[data-send-invite-uid]");
      if (invBtn) {
        const subId = parseInt(document.getElementById("inviteGroupSubSelect").value || "0", 10);
        await sendGroupInvitation(subId, invBtn.dataset.sendInviteUid, false);
        renderInviteGroupModalContent();
        return;
      }
      const cancelBtn = e.target.closest("[data-cancel-invite-id]");
      if (cancelBtn) {
        try {
          await apiFetch(`/api/group-invites/${cancelBtn.dataset.cancelInviteId}`, { method: "DELETE" });
          await loadDashboard();
          renderInviteGroupModalContent();
          SoundEngine.close();
          showToast("Invitación cancelada.");
        } catch (err) {
          showToast(err.message, true);
        }
      }
    });
  }

  const friendProfileBody = document.getElementById("friendProfileBody");
  if (friendProfileBody) {
    friendProfileBody.addEventListener("click", async (e) => {
      const copyBtn = e.target.closest("[data-copy-uid]");
      if (copyBtn) {
        copyTextSafe(copyBtn.dataset.copyUid, `ID ${copyBtn.dataset.copyUid} copiado.`);
        return;
      }
      const quickInvBtn = e.target.closest("[data-quick-invite-uid]");
      if (quickInvBtn) {
        const subSel = document.getElementById("friendModalInviteSubSel");
        if (subSel) {
          await sendGroupInvitation(parseInt(subSel.value, 10), quickInvBtn.dataset.quickInviteUid);
        }
        return;
      }
      const acceptBtn = e.target.closest("[data-accept-invite]");
      if (acceptBtn) {
        try {
          const res = await apiFetch(`/api/group-invites/${acceptBtn.dataset.acceptInvite}/accept`, {
            method: "POST",
            body: JSON.stringify({}),
          });
          applySnapshot(res);
          SoundEngine.success();
          showToast("Invitación confirmada en el grupo.");
        } catch (err) {
          showToast(err.message, true);
        }
        return;
      }
      const remBtn = e.target.closest("[data-remove-member]");
      if (remBtn) {
        try {
          await apiFetch(`/api/group-invites/${remBtn.dataset.removeMember}`, { method: "DELETE" });
          await loadDashboard();
          SoundEngine.close();
          showToast("Participante retirado del grupo.");
        } catch (err) {
          showToast(err.message, true);
        }
      }
    });
  }

  // Delegación global en #appViewport
  document.getElementById("appViewport").addEventListener("click", (e) => {
    const viewFriendBtn = e.target.closest("[data-view-friend], [data-open-friend]");
    if (viewFriendBtn) {
      const uid = viewFriendBtn.dataset.viewFriend || viewFriendBtn.dataset.openFriend;
      openFriendProfileModal(uid);
      return;
    }

    const inviteFriendBtn = e.target.closest("[data-invite-friend]");
    if (inviteFriendBtn) {
      openInviteGroupModal({ friendUid: inviteFriendBtn.dataset.inviteFriend });
      return;
    }

    const inviteSubBtn = e.target.closest("[data-invite-sub]");
    if (inviteSubBtn) {
      openInviteGroupModal({ subId: parseInt(inviteSubBtn.dataset.inviteSub, 10) });
      return;
    }

    const codiBtn = e.target.closest("[data-codi-sub]");
    if (codiBtn) {
      openCodiSheet(parseInt(codiBtn.dataset.codiSub, 10), codiBtn.dataset.codiMode);
      return;
    }

    const selectCard = e.target.closest("[data-select-card]");
    if (selectCard) {
      SoundEngine.morph();
      state.selectedAccountId = parseInt(selectCard.dataset.selectCard, 10);
      renderSection3Cards();
      return;
    }

    const actionBtn = e.target.closest("[data-action]");
    if (actionBtn) {
      if (actionBtn.dataset.action === "open-add-payment") openAddPaymentModal();
      if (actionBtn.dataset.action === "seed-demo") runSeedDemo();
      return;
    }

    const advBtn = e.target.closest("[data-advance-sub]");
    if (advBtn) {
      const id = parseInt(advBtn.dataset.advanceSub, 10);
      openConfirmDialog({
        title: "Siguiente ciclo",
        message: `¿Marcar "${advBtn.dataset.subName}" como liquidado y avanzar la fecha al próximo periodo?`,
        confirmLabel: "Avanzar ciclo",
        isDanger: false,
        onConfirm: async () => {
          await apiFetch(`/api/subscriptions/${id}/advance-cycle`, { method: "POST" });
          await loadDashboard();
          SoundEngine.success();
          showToast("Periodo avanzado correctamente.");
        },
      });
      return;
    }

    const delBtn = e.target.closest("[data-delete-sub]");
    if (delBtn) {
      const id = parseInt(delBtn.dataset.deleteSub, 10);
      openConfirmDialog({
        title: "Eliminar pago",
        message: `Se eliminará "${delBtn.dataset.subName}" y se ajustará tu total del mes.`,
        confirmLabel: "Eliminar",
        isDanger: true,
        onConfirm: async () => {
          await apiFetch(`/api/subscriptions/${id}`, { method: "DELETE" });
          await loadDashboard();
          SoundEngine.close();
          showToast("Pago eliminado.");
        },
      });
      return;
    }

    const linkBankBtn = e.target.closest("[data-link-bank]");
    if (linkBankBtn) {
      openLinkBankModal(parseInt(linkBankBtn.dataset.linkBank, 10), false);
      return;
    }

    const depAcc = e.target.closest("[data-deposit-account]");
    if (depAcc) {
      const accId = parseInt(depAcc.dataset.depositAccount, 10);
      const scope = depAcc.dataset.accountScope;
      const linkedSub =
        state.subscriptions.find((s) => s.destination_account_id === accId) ||
        state.subscriptions.find((s) => s.subscription_group === scope) ||
        state.subscriptions[0];
      if (!linkedSub) {
        showToast("Agrega primero un pago periódico para guardar dinero en este fondo.", true);
        switchTab("tab-pagos");
        return;
      }
      openCodiSheet(linkedSub.id, scope === "grupal" ? "COMPARTIDO" : "PERSONAL");
      document.getElementById("codiAccountSelect").value = String(accId);
      updateCodiBankAlert();
      return;
    }

    const refAcc = e.target.closest("[data-refresh-acc]");
    if (refAcc) {
      const id = parseInt(refAcc.dataset.refreshAcc, 10);
      SoundEngine.tap();
      apiFetch(`/api/accounts/${id}/refresh`, { method: "POST" })
        .then(async (res) => {
          await loadDashboard();
          showToast(res.message || `Estatus CoDi: ${res.account.codi_status}`);
        })
        .catch((err) => showToast(err.message, true));
      return;
    }

    const delAcc = e.target.closest("[data-delete-acc]");
    if (delAcc) {
      const id = parseInt(delAcc.dataset.deleteAcc, 10);
      openConfirmDialog({
        title: "Eliminar tarjeta",
        message: `¿Deseas eliminar "${delAcc.dataset.accAlias}"? Sus pagos se reasignarán a tu cuenta base del mismo tipo.`,
        confirmLabel: "Eliminar",
        isDanger: true,
        onConfirm: async () => {
          const res = await apiFetch(`/api/accounts/${id}`, { method: "DELETE" });
          if (state.selectedAccountId === id) state.selectedAccountId = null;
          await loadDashboard();
          SoundEngine.close();
          showToast(res.message || "Tarjeta eliminada.");
        },
      });
    }
  });

  // Diálogo de confirmación
  document.getElementById("btnConfirmCancel").addEventListener("click", () => {
    SoundEngine.close();
    closeConfirmDialog();
  });
  document.getElementById("btnConfirmProceed").addEventListener("click", async () => {
    const fn = state.pendingConfirmCallback;
    closeConfirmDialog();
    if (fn) {
      try {
        await fn();
      } catch (err) {
        showToast(err.message, true);
      }
    }
  });

  // Cierre de modales
  document.querySelectorAll("[data-close]").forEach((btn) => {
    btn.addEventListener("click", () => {
      SoundEngine.close();
      document.getElementById(btn.dataset.close).classList.add("hidden");
    });
  });

  // Pop-up CoDi handlers
  document.getElementById("btnCloseCodiModal").addEventListener("click", () => {
    SoundEngine.close();
    stopQrPolling();
    document.getElementById("modalCodiPay").classList.add("hidden");
  });
  document.getElementById("codiSubSelect").addEventListener("change", (e) => {
    const sub = state.subscriptions.find((s) => s.id === parseInt(e.target.value, 10));
    if (sub) populateCodiPresets(sub, document.getElementById("codiModeInput").value);
  });
  document.getElementById("codiMethodSelect").addEventListener("change", () => {
    SoundEngine.tap();
    syncCodiMethodUI();
  });
  document.getElementById("codiPresetSelect").addEventListener("change", (e) => {
    if (e.target.value !== "custom") {
      document.getElementById("codiAmountInput").value = e.target.value;
    }
  });
  document.getElementById("btnBackToCodiForm").addEventListener("click", () => {
    SoundEngine.tap();
    stopQrPolling();
    document.getElementById("codiLiveView").classList.add("hidden");
    document.getElementById("formCodiRequest").classList.remove("hidden");
  });

  document.getElementById("codiAccountSelect").addEventListener("change", updateCodiBankAlert);
  document.getElementById("btnCodiLinkBankNow").addEventListener("click", () => {
    const selId = parseInt(document.getElementById("codiAccountSelect").value || "0", 10);
    openLinkBankModal(selId, true);
  });

  document.getElementById("formCodiRequest").addEventListener("submit", async (e) => {
    e.preventDefault();
    const { acc, isLinked } = updateCodiBankAlert();
    if (!isLinked) {
      showToast("Primero vincula tu cuenta bancaria o tarjeta a este fondo para guardar tu dinero.", true);
      if (acc) openLinkBankModal(acc.id, true);
      return;
    }

    const btn = document.getElementById("btnSubmitCodiReq");
    btn.disabled = true;
    btn.textContent = "Generando cobro CoDi...";
    try {
      const subId = parseInt(document.getElementById("codiSubSelect").value || "0", 10);
      const mode = document.getElementById("codiModeInput").value;
      const method = document.getElementById("codiMethodSelect").value;
      const amount = parseFloat(document.getElementById("codiAmountInput").value || "0");
      const accountId = parseInt(document.getElementById("codiAccountSelect").value, 10);
      const concept = document.getElementById("codiConceptInput").value;
      const isPlanDaily = mode === "PLAN_DIARIO";

      if ((mode === "PERSONAL" || isPlanDaily) && method === "PUSH") {
        const res = await apiFetch("/api/codi/push", {
          method: "POST",
          body: JSON.stringify({
            subscription_id: subId,
            destination_account_id: accountId,
            request_type: isPlanDaily ? "PUSH_PLAN_DIARIO" : "PUSH_PERSONAL",
            allocations: isPlanDaily ? state.pendingPlanAllocations : [],
            phone: document.getElementById("codiPhoneInput").value,
            amount,
            concept,
          }),
        });
        displayCodiResult(res.codi_request);
        SoundEngine.success();
        showToast("Notificación CoDi enviada a tu celular.");
      } else {
        const reqType = isPlanDaily
          ? "QR_PLAN_DIARIO"
          : mode === "COMPARTIDO"
          ? "QR_COMPARTIDO"
          : "QR_PERSONAL";
        const res = await apiFetch("/api/codi/qr", {
          method: "POST",
          body: JSON.stringify({
            subscription_id: subId,
            destination_account_id: accountId,
            request_type: reqType,
            allocations: isPlanDaily ? state.pendingPlanAllocations : [],
            amount,
            concept,
            expected_payers:
              mode === "COMPARTIDO"
                ? parseInt(document.getElementById("codiExpectedPayers").value || "2", 10)
                : 1,
            expiration_seconds: parseInt(document.getElementById("codiExpirationSelect").value || "86400", 10),
          }),
        });
        displayCodiResult(res.codi_request);
        SoundEngine.success();
        showToast(
          isPlanDaily
            ? "Código QR CoDi del Plan diario completo generado."
            : "Código QR CoDi generado correctamente."
        );
      }
      await loadDashboard();
    } catch (err) {
      showToast(err.message, true);
    } finally {
      btn.disabled = false;
      btn.textContent = "Pagar con CoDi";
    }
  });

  document.getElementById("btnCopyQrLink").addEventListener("click", () => {
    SoundEngine.tap();
    const inp = document.getElementById("codiShareUrl");
    if (inp && inp.value) {
      copyTextSafe(inp.value, "Enlace copiado.");
    }
  });

  document.getElementById("btnVerifyPeyPayment").addEventListener("click", async () => {
    if (!state.activeCodiRequest) return;
    SoundEngine.tap();
    try {
      const res = await apiFetch(`/api/codi/qr/${state.activeCodiRequest.id}/sync`, { method: "POST" });
      displayCodiResult(res.codi_request);
      await loadDashboard();
      if (res.newly_recorded > 0) SoundEngine.success();
      showToast(
        res.newly_recorded > 0
          ? `${res.newly_recorded} pago(s) confirmado(s) con CoDi.`
          : "Aún no se refleja un pago nuevo en tu banco."
      );
    } catch (err) {
      showToast(err.message, true);
    }
  });

  document.getElementById("btnTriggerTestWebhook").addEventListener("click", async () => {
    if (!state.activeCodiRequest) return;
    try {
      const res = await apiFetch("/api/webhooks/test", {
        method: "POST",
        body: JSON.stringify({
          codi_request_id: state.activeCodiRequest.id,
          contributor_label: document.getElementById("simPayerInput").value,
          amount: parseFloat(document.getElementById("simAmountInput").value || "50"),
        }),
      });
      displayCodiResult(res.codi_request);
      await loadDashboard();
      SoundEngine.success();
      showToast("Pago acreditado. Ahorro y racha actualizados.");
    } catch (err) {
      showToast(err.message, true);
    }
  });

  document.getElementById("btnCloseSharedOverlay").addEventListener("click", () => {
    SoundEngine.close();
    window.history.replaceState({}, "", "/");
    document.getElementById("sharedQrOverlay").classList.add("hidden");
  });

  (async function initAuthAndBoot() {
    checkSharedLinkOnBoot();
    try {
      const auth = await apiFetch("/api/auth/me");
      if (auth.authenticated && auth.user) {
        await enterAuthenticatedApp(auth.user);
      } else {
        showAuthScreen("");
      }
    } catch (_) {
      showAuthScreen("");
    }
  })();
});
