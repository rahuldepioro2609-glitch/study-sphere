(() => {
  const savedTheme = localStorage.getItem("studysphere-theme");
  const savedSkin = localStorage.getItem("studysphere-skin") || "forest";
  document.documentElement.dataset.skin = savedSkin;
  if (savedTheme === "dark" || (!savedTheme && savedSkin === "midnight")) {
    document.documentElement.dataset.theme = "dark";
  }
  const themeToggle = document.getElementById("themeToggle");
  themeToggle?.addEventListener("click", () => {
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    localStorage.setItem("studysphere-theme", next);
  });

  const skinBtn = document.getElementById("skinToggle");
  const skinDrop = document.getElementById("skinDropdown");
  const syncSkinBtns = (skin) => {
    document.querySelectorAll("[data-skin-pick]").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.skinPick === skin);
    });
  };
  syncSkinBtns(savedSkin);
  skinBtn?.addEventListener("click", (e) => {
    e.stopPropagation();
    if (skinDrop) skinDrop.hidden = !skinDrop.hidden;
  });
  document.querySelectorAll("[data-skin-pick]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const skin = btn.dataset.skinPick;
      document.documentElement.dataset.skin = skin;
      localStorage.setItem("studysphere-skin", skin);
      const nextTheme = skin === "midnight" ? "dark" : "light";
      document.documentElement.dataset.theme = nextTheme;
      localStorage.setItem("studysphere-theme", nextTheme);
      syncSkinBtns(skin);
      if (skinDrop) skinDrop.hidden = true;
    });
  });
  document.addEventListener("click", (e) => {
    if (skinDrop && !skinDrop.hidden && !skinDrop.contains(e.target) && !skinBtn?.contains(e.target)) {
      skinDrop.hidden = true;
    }
  });

  // PWA Service Worker & 1-Tap Install App prompt
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("/sw.js").catch(() => {});
    });
  }
  let deferredInstallPrompt = null;
  const pwaInstallBtn = document.getElementById("pwaInstallBtn");
  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault();
    deferredInstallPrompt = e;
    if (pwaInstallBtn) pwaInstallBtn.hidden = false;
  });
  pwaInstallBtn?.addEventListener("click", async () => {
    if (!deferredInstallPrompt) return;
    deferredInstallPrompt.prompt();
    try { await deferredInstallPrompt.userChoice; } catch {}
    deferredInstallPrompt = null;
    pwaInstallBtn.hidden = true;
  });
  window.addEventListener("appinstalled", () => {
    if (pwaInstallBtn) pwaInstallBtn.hidden = true;
  });
  const sidebarEl = document.getElementById("sidebar");
  const sidebarBackdrop = document.getElementById("sidebarBackdrop");
  const toggleSidebar = (forceState) => {
    if (!sidebarEl) return;
    const isOpen = typeof forceState === "boolean" ? forceState : !sidebarEl.classList.contains("open");
    sidebarEl.classList.toggle("open", isOpen);
    sidebarBackdrop?.classList.toggle("open", isOpen);
  };
  document.getElementById("menuToggle")?.addEventListener("click", () => toggleSidebar());
  document.getElementById("mobileNavMore")?.addEventListener("click", () => toggleSidebar());
  sidebarBackdrop?.addEventListener("click", () => toggleSidebar(false));

  // Instant Nav Feedback + Touch-Start Prefetching for Fast App Switching
  const progressBar = document.getElementById("navProgressBar");
  const prefetchedUrls = new Set();
  const prefetchUrl = (url) => {
    if (!url || prefetchedUrls.has(url)) return;
    try {
      const parsed = new URL(url, window.location.origin);
      if (parsed.origin !== window.location.origin || parsed.pathname === window.location.pathname) return;
      prefetchedUrls.add(url);
      const link = document.createElement("link");
      link.rel = "prefetch";
      link.as = "document";
      link.href = parsed.href;
      document.head.appendChild(link);
    } catch {}
  };
  const triggerNavStart = (el) => {
    if (progressBar) {
      progressBar.classList.remove("done");
      progressBar.classList.add("active");
    }
    if (el && el.closest(".mobile-bottom-nav")) {
      document.querySelectorAll(".mobile-bottom-nav a").forEach((a) => a.classList.remove("active"));
      el.classList.add("active");
    }
    if (el && el.closest(".sidebar")) toggleSidebar(false);
  };
  document.querySelectorAll(".mobile-bottom-nav a, .side-nav a, .side-bottom a").forEach((a) => {
    const href = a.getAttribute("href");
    if (!href || href.startsWith("#")) return;
    a.addEventListener("touchstart", () => prefetchUrl(href), { passive: true });
    a.addEventListener("pointerenter", () => prefetchUrl(href), { passive: true });
    a.addEventListener("click", (e) => {
      if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || a.target === "_blank") return;
      triggerNavStart(a);
    });
  });
  window.addEventListener("pageshow", () => {
    if (progressBar) progressBar.classList.remove("active", "done");
  });
  document.querySelectorAll(".flash").forEach((item) => {
    window.setTimeout(() => item.classList.add("flash-out"), 5500);
  });

  const pwInput = document.getElementById("authPassword");
  const pwToggle = document.getElementById("togglePassword");
  pwToggle?.addEventListener("click", () => {
    if (!pwInput) return;
    const show = pwInput.type === "password";
    pwInput.type = show ? "text" : "password";
    pwToggle.setAttribute("aria-pressed", String(show));
  });
})();

function chartTextColor() {
  return document.documentElement.dataset.theme === "dark" ? "#a8b2ca" : "#7c8499";
}

function chartGridColor() {
  return document.documentElement.dataset.theme === "dark" ? "rgba(148,163,184,.13)" : "rgba(148,163,184,.17)";
}

function makeLineChart(id, labels, values, label, color, max) {
  const canvas = document.getElementById(id);
  if (!canvas || typeof Chart === "undefined") return;
  new Chart(canvas, {
    type: "line",
    data: { labels, datasets: [{ label, data: values, borderColor: color, backgroundColor: `${color}18`, fill: true, tension: .38, borderWidth: 2.5, pointRadius: 3, pointBackgroundColor: color }] },
    options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } }, scales: { x: { grid: { display: false }, ticks: { color: chartTextColor() } }, y: { beginAtZero: true, max, grid: { color: chartGridColor() }, ticks: { color: chartTextColor(), maxTicksLimit: 5 } } } }
  });
}

function makeBarChart(id, labels, values, color, max) {
  const canvas = document.getElementById(id);
  if (!canvas || typeof Chart === "undefined") return;
  new Chart(canvas, {
    type: "bar",
    data: { labels, datasets: [{ data: values, backgroundColor: `${color}c8`, borderRadius: 7, maxBarThickness: 38 }] },
    options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } }, scales: { x: { grid: { display: false }, ticks: { color: chartTextColor(), maxRotation: 35, minRotation: 0 } }, y: { beginAtZero: true, max, grid: { color: chartGridColor() }, ticks: { color: chartTextColor(), maxTicksLimit: 5 } } } }
  });
}

function makeDoughnutChart(id, values, labels, colors) {
  const canvas = document.getElementById(id);
  if (!canvas || typeof Chart === "undefined") return;
  new Chart(canvas, {
    type: "doughnut",
    data: { labels, datasets: [{ data: values, backgroundColor: colors, borderWidth: 0, hoverOffset: 4 }] },
    options: { responsive: true, maintainAspectRatio: false, cutout: "72%", plugins: { legend: { position: "bottom", labels: { color: chartTextColor(), usePointStyle: true, padding: 18 } } } }
  });
}

function initFocusTimer(config) {
  const display = document.getElementById("timerDisplay");
  if (!display) return;
  const modeSelect = document.getElementById("focusMode");
  const customWrap = document.getElementById("customMinutesWrap");
  const customMinutes = document.getElementById("customMinutes");
  const start = document.getElementById("timerStart");
  const pause = document.getElementById("timerPause");
  const resume = document.getElementById("timerResume");
  const reset = document.getElementById("timerReset");
  const caption = document.getElementById("timerCaption");
  const message = document.getElementById("timerMessage");
  const tree = document.getElementById("focusTree");
  const treeLabel = document.getElementById("treeStageLabel");
  const stageNames = ["Stage 1 · Sprout", "Stage 2 · Sapling", "Stage 3 · Young Tree", "Stage 4 · Full Canopy", "Stage 5 · Blooming"];
  const ring = document.getElementById("timerRing");
  const ringText = document.getElementById("ringProgressText");
  const modePills = document.querySelectorAll(".mode-pill[data-mode]");
  const circumference = 2 * Math.PI * 98;
  if (ring) {
    ring.style.strokeDasharray = `${circumference}`;
    ring.style.strokeDashoffset = `${circumference}`;
  }

  let interval = null;
  let remaining = 25 * 60;
  let total = remaining;
  let running = false;
  let activeMode = "Pomodoro";
  let isBreak = false;

  const selectedMinutes = () => modeSelect.value === "Pomodoro" ? 25 : modeSelect.value === "Deep Focus" ? 50 : Number(customMinutes.value);
  const syncPills = (modeName) => {
    document.querySelectorAll(".mode-pill").forEach((pill) => {
      pill.classList.toggle("active", pill.dataset.mode === modeName);
    });
  };
  const render = () => {
    display.textContent = `${String(Math.floor(remaining / 60)).padStart(2, "0")}:${String(remaining % 60).padStart(2, "0")}`;
    const elapsed = Math.max(0, total - remaining);
    const progress = total > 0 ? Math.min(1, elapsed / total) : 0;
    const stage = Math.min(4, Math.floor(progress * 4));
    tree.dataset.stage = String(stage);
    if (treeLabel) treeLabel.textContent = stageNames[stage] || stageNames[0];
    if (ring) {
      ring.style.strokeDashoffset = String(circumference * (1 - progress));
    }
    if (ringText) {
      ringText.textContent = `${Math.round(progress * 100)}% complete`;
    }
  };
  const idle = () => {
    clearInterval(interval);
    interval = null;
    running = false;
    start.hidden = false;
    pause.hidden = true;
    resume.hidden = true;
    reset.hidden = true;
  };
  const setMessage = (text, error = false) => {
    message.textContent = text;
    message.classList.toggle("error-text", error);
  };
  const finish = async () => {
    idle();
    remaining = 0;
    render();
    if (isBreak) {
      caption.textContent = "Break complete. Ready to focus again?";
      tree.dataset.stage = "0";
      setMessage("Nice reset. Your focus timer is ready when you are.");
      return;
    }
    caption.textContent = "Session complete — you grew a tree!";
    tree.dataset.stage = "4";
    setMessage("Saving your session…");
    const form = new URLSearchParams({
      mode: activeMode,
      duration_minutes: String(total / 60),
      subject_id: document.getElementById("focusSubject").value
    });
    try {
      const response = await fetch(config.completeUrl, {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded", "X-CSRF-Token": config.csrf },
        body: form
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "Could not save your session.");
      document.getElementById("focusMinutes").textContent = data.focus_today;
      document.getElementById("focusGoalBar").style.width = `${Math.min(100, data.focus_today * 100 / config.goal)}%`;
      setMessage("Session saved to your focus forest.");
    } catch (error) {
      setMessage(error.message || "Could not save your session.", true);
    }
  };
  const begin = (breakSession = false) => {
    if (running) return;
    isBreak = breakSession;
    activeMode = modeSelect.value;
    const minutes = breakSession ? 5 : selectedMinutes();
    if (!Number.isInteger(minutes) || minutes < 1 || minutes > 240) {
      setMessage("Choose a timer between 1 and 240 minutes.", true);
      return;
    }
    if (breakSession) {
      document.querySelectorAll(".mode-pill").forEach((p) => p.classList.remove("active"));
      document.getElementById("breakStart")?.classList.add("active");
    } else {
      syncPills(activeMode);
    }
    total = minutes * 60;
    remaining = total;
    running = true;
    start.hidden = true;
    pause.hidden = false;
    resume.hidden = true;
    reset.hidden = false;
    caption.textContent = breakSession ? "Take a breath. This time is yours." : `${activeMode} · Keep your attention here.`;
    setMessage("");
    render();
    interval = window.setInterval(() => {
      remaining -= 1;
      render();
      if (remaining <= 0) void finish();
    }, 1000);
  };
  modePills.forEach((pill) => {
    pill.addEventListener("click", () => {
      if (running) return;
      modeSelect.value = pill.dataset.mode;
      syncPills(pill.dataset.mode);
      customWrap.hidden = modeSelect.value !== "Custom";
      remaining = selectedMinutes() * 60;
      total = remaining;
      render();
    });
  });
  modeSelect.addEventListener("change", () => {
    customWrap.hidden = modeSelect.value !== "Custom";
    syncPills(modeSelect.value);
    if (!running) {
      remaining = selectedMinutes() * 60;
      total = remaining;
      render();
    }
  });
  customMinutes.addEventListener("input", () => {
    if (!running && modeSelect.value === "Custom") {
      remaining = selectedMinutes() * 60;
      total = remaining;
      render();
    }
  });
  start.addEventListener("click", () => begin());
  document.getElementById("breakStart").addEventListener("click", () => begin(true));
  pause.addEventListener("click", () => {
    clearInterval(interval);
    running = false;
    pause.hidden = true;
    resume.hidden = false;
    caption.textContent = "Paused. Your progress is saved here.";
  });
  resume.addEventListener("click", () => {
    running = true;
    resume.hidden = true;
    pause.hidden = false;
    interval = window.setInterval(() => {
      remaining -= 1;
      render();
      if (remaining <= 0) void finish();
    }, 1000);
  });
  reset.addEventListener("click", () => {
    idle();
    remaining = selectedMinutes() * 60;
    total = remaining;
    isBreak = false;
    syncPills(modeSelect.value);
    caption.textContent = "A focused session is waiting for you.";
    tree.dataset.stage = "0";
    setMessage("");
    render();
  });
  render();
}

(() => {
  const csrf = document.querySelector('meta[name="csrf-token"]')?.content || "";

  // Global Cmd/Ctrl + K Command Palette
  const backdrop = document.getElementById("cmdBackdrop");
  const openBtn = document.getElementById("cmdPaletteOpen");
  const closeBtn = document.getElementById("cmdClose");
  const cmdInput = document.getElementById("cmdInput");
  const cmdResults = document.getElementById("cmdResults");

  async function loadCmdResults(query) {
    if (!cmdResults) return;
    try {
      const res = await fetch(`/assistant/search?q=${encodeURIComponent(query || "")}`);
      if (!res.ok) return;
      const data = await res.json();
      const items = data.results || [];
      if (!items.length) {
        cmdResults.innerHTML = '<div class="cmd-empty">No matching pages, subjects, or topics.</div>';
        return;
      }
      cmdResults.innerHTML = items.map((item) => (
        `<a class="cmd-item" href="${item.url}"><span class="cmd-type">${item.type}</span><div><b>${item.title}</b><small>${item.subtitle}</small></div></a>`
      )).join("");
    } catch {
      cmdResults.innerHTML = "";
    }
  }

  function openCmd() {
    if (!backdrop) return;
    backdrop.hidden = false;
    cmdInput?.focus();
    loadCmdResults(cmdInput?.value || "");
  }
  function closeCmd() {
    if (backdrop) backdrop.hidden = true;
  }

  openBtn?.addEventListener("click", openCmd);
  closeBtn?.addEventListener("click", closeCmd);
  backdrop?.addEventListener("click", (e) => { if (e.target === backdrop) closeCmd(); });
  cmdInput?.addEventListener("input", () => loadCmdResults(cmdInput.value));
  document.addEventListener("keydown", (e) => {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      if (backdrop?.hidden) openCmd(); else closeCmd();
    } else if (e.key === "Escape" && backdrop && !backdrop.hidden) {
      closeCmd();
    }
  });

  // Floating Multi-Mentor AI Assistant Widget
  const widgetRoot = document.getElementById("depaliWidget");
  const fab = document.getElementById("depaliFab");
  const drawer = document.getElementById("depaliDrawer");
  const closeDepali = document.getElementById("depaliClose");
  const drawerBody = document.getElementById("depaliDrawerMessages");
  const drawerForm = document.getElementById("depaliDrawerForm");
  const drawerInput = document.getElementById("depaliDrawerInput");
  let activeKey = widgetRoot?.dataset.activeKey || "depali";
  let activeName = widgetRoot?.dataset.activeName || "Deepali";
  let loadedHistory = false;

  function formatChatText(raw) {
    const esc = String(raw || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;");
    return esc
      .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
      .replace(/`([^`]+)`/g, "<code>$1</code>");
  }

  function renderWidgetBubble(role, text) {
    if (!drawerBody) return null;
    const div = document.createElement("div");
    div.className = "depali-mini-bubble " + role;
    if (role === "assistant") {
      div.innerHTML = formatChatText(text);
    } else {
      div.textContent = text;
    }
    drawerBody.appendChild(div);
    drawerBody.scrollTop = drawerBody.scrollHeight;
    return div;
  }

  function applyWidgetMentor(m) {
    activeKey = m.key;
    activeName = m.name;
    document.querySelectorAll("[data-widget-mentor]").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.widgetMentor === m.key);
    });
    const fabImg = document.getElementById("depaliFabImg");
    const fabFb = document.getElementById("depaliFabFallback");
    const fabLabel = document.getElementById("depaliFabLabel");
    const dImg = document.getElementById("depaliDrawerImg");
    const dFb = document.getElementById("depaliDrawerFallback");
    const dTitle = document.getElementById("depaliDrawerTitle");
    const dRole = document.getElementById("depaliDrawerRole");
    const sideTag = document.getElementById("sideMentorTag");
    if (fabImg) { fabImg.style.display = "block"; fabImg.src = m.avatar; fabImg.alt = m.name; }
    if (fabFb) { fabFb.style.display = "none"; fabFb.textContent = m.name.slice(0, 1); fabFb.style.background = m.accent; }
    if (fabLabel) fabLabel.textContent = `Ask ${m.name}`;
    if (dImg) { dImg.style.display = "block"; dImg.src = m.avatar; dImg.alt = m.name; }
    if (dFb) { dFb.style.display = "none"; dFb.textContent = m.name.slice(0, 1); dFb.style.background = m.accent; }
    if (dTitle) dTitle.textContent = m.title;
    if (dRole) dRole.textContent = m.role;
    if (sideTag) sideTag.textContent = m.name;
    if (drawerInput) drawerInput.placeholder = `Ask ${m.name} a doubt...`;
  }

  document.querySelectorAll("[data-widget-mentor]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const key = btn.dataset.widgetMentor;
      if (!key || key === activeKey) return;
      try {
        const res = await fetch("/assistant/select", {
          method: "POST",
          headers: {"Content-Type": "application/json", "X-CSRF-Token": csrf},
          body: JSON.stringify({assistant_key: key}),
        });
        const data = await res.json();
        if (res.ok && data.assistant) {
          applyWidgetMentor(data.assistant);
          renderWidgetBubble("assistant", `Hi! Main **${data.assistant.name}** hoon (${data.assistant.role}). Ab poochhein apna sawal!`);
        }
      } catch {
        // Ignore transient network error
      }
    });
  });

  async function ensureHistory() {
    if (loadedHistory || !drawerBody) return;
    loadedHistory = true;
    try {
      const res = await fetch("/assistant/history");
      const data = await res.json();
      if (data.assistant) applyWidgetMentor(data.assistant);
      const msgs = data.messages || [];
      if (!msgs.length) {
        renderWidgetBubble("assistant", `Hi! Main **${activeName}** hoon, aapki Gemini AI study assistant. Aaj kis topic me help chahiye?`);
      } else {
        msgs.forEach((m) => renderWidgetBubble(m.role, m.content));
      }
    } catch {
      renderWidgetBubble("assistant", `Hi! Main **${activeName}** hoon. Apna sawal poochein!`);
    }
  }

  const depaliBackdrop = document.getElementById("depaliBackdrop");
  const setDrawerOpen = (open) => {
    if (!drawer) return;
    drawer.hidden = !open;
    if (depaliBackdrop) depaliBackdrop.hidden = !open;
    document.body.classList.toggle("chat-drawer-open", open && window.innerWidth <= 800);
    if (open) {
      ensureHistory();
      if (window.innerWidth > 800) drawerInput?.focus();
    }
  };
  fab?.addEventListener("click", () => setDrawerOpen(drawer ? drawer.hidden : false));
  closeDepali?.addEventListener("click", () => setDrawerOpen(false));
  depaliBackdrop?.addEventListener("click", () => setDrawerOpen(false));

  drawerForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const text = (drawerInput?.value || "").trim();
    if (!text) return;
    renderWidgetBubble("user", text);
    drawerInput.value = "";
    const typing = renderWidgetBubble("assistant", `${activeName} is thinking...`);
    try {
      const res = await fetch("/assistant/chat", {
        method: "POST",
        headers: {"Content-Type": "application/json", "X-CSRF-Token": csrf},
        body: JSON.stringify({message: text, assistant_key: activeKey}),
      });
      const data = await res.json();
      typing?.remove();
      renderWidgetBubble("assistant", res.ok ? data.reply : (data.error || "Could not get a reply."));
      if (res.status === 402 || data.upgrade_required) {
        openUpgrade();
      }
    } catch {
      typing?.remove();
      renderWidgetBubble("assistant", "Network error. Please try again.");
    }
  });

  // Live Notification Center dropdown
  const notifBtn = document.getElementById("notifToggle");
  const notifDrop = document.getElementById("notifDropdown");
  const notifList = document.getElementById("notifList");
  const notifDot = document.getElementById("notifDot");

  async function fetchNotifications() {
    if (!notifList) return;
    try {
      const res = await fetch("/notifications");
      if (!res.ok) return;
      const data = await res.json();
      const items = data.items || [];
      if (notifDot) notifDot.hidden = items.length === 0;
      if (!items.length) {
        notifList.innerHTML = '<div class="cmd-empty">No new notifications.</div>';
        return;
      }
      notifList.innerHTML = items.map((n) => (
        `<a class="notif-item" href="${n.url}"><b>${n.title}</b><small>${n.detail}</small></a>`
      )).join("");
    } catch {
      notifList.innerHTML = '<div class="cmd-empty">Unable to load notifications.</div>';
    }
  }
  if (notifBtn) {
    const lastNotifCheck = Number(sessionStorage.getItem("ss_notif_ts") || 0);
    if (Date.now() - lastNotifCheck > 60000) {
      window.setTimeout(() => {
        sessionStorage.setItem("ss_notif_ts", String(Date.now()));
        fetchNotifications();
      }, 1800);
    }
    notifBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      if (!notifDrop) return;
      notifDrop.hidden = !notifDrop.hidden;
      if (!notifDrop.hidden) {
        sessionStorage.setItem("ss_notif_ts", String(Date.now()));
        fetchNotifications();
      }
    });
    document.addEventListener("click", (e) => {
      if (notifDrop && !notifDrop.hidden && !notifDrop.contains(e.target) && e.target !== notifBtn) {
        notifDrop.hidden = true;
      }
    });
  }

  // Global Dismissible Premium Upgrade Modal
  const upgradeModal = document.getElementById("upgradeModal");
  const upgradeClose = document.getElementById("upgradeClose");
  function openUpgrade() { if (upgradeModal) upgradeModal.hidden = false; }
  function closeUpgrade() { if (upgradeModal) upgradeModal.hidden = true; }
  window.openStudySphereUpgrade = openUpgrade;
  upgradeClose?.addEventListener("click", closeUpgrade);
  upgradeModal?.addEventListener("click", (e) => { if (e.target === upgradeModal) closeUpgrade(); });
  document.querySelectorAll("[data-open-upgrade]").forEach((el) => el.addEventListener("click", openUpgrade));
  if (new URLSearchParams(window.location.search).get("upgrade") === "1") {
    openUpgrade();
  }
})();
