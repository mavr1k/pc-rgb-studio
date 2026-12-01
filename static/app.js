let appState = null;
let previewSocket = null;
let paramTimers = {};
let resizeTimers = {};
const openAdvDevices = new Set();
let lang = localStorage.getItem("pcrgb_lang") || "en";

const $ = (id) => document.getElementById(id);

const I18N = {
  en: {
    subtitle: "OpenRGB SDK · Hot-Reload Effect Engine",
    connOk: "OpenRGB: connected",
    connErr: "OpenRGB: disconnected",
    reloadBtn: "↻ Reload Effects",
    powerOn: "● Light ON",
    powerOff: "○ Light OFF",
    previewTitle: "Live Case Preview",
    loadingZones: "Loading zones…",
    presetsTitle: "Presets",
    presetPlaceholder: "New preset name…",
    savePreset: "+ Save Current",
    delPreset: "Delete preset",
    masterTitle: "Master Control",
    brightnessLabel: "Global Brightness",
    effectsTitle: "Effects",
    paramsTitlePrefix: "Parameters",
    devicesTitle: "Devices & Zones",
    reconnectBtn: "Reconnect",
    noDevices: "No OpenRGB devices detected",
    toggleDevice: "Enable / disable device",
    advSettings: "Advanced (mode / balance)",
    ctrlMode: "Controller Mode",
    directMode: "Direct (PC-RGB)",
    hwModePrefix: "HW",
    hwColorTitle: "Hardware mode color",
    colorBalPrefix: "Color balance",
    devBrightness: "Brightness",
    syncBtn: "Sync",
    syncTitle: "Reset to 100% (sync with Global Brightness)",
    zonesSummary: (z, l) => `${z} zones · ${l} active LEDs`,
    tipTitle: "Vibe-Coding Tip",
    tip1: 'All animations live in <code class="mono">effects/</code> — one Python file per effect. Changes are hot-reloaded automatically within a second (or click <strong>Reload Effects</strong>).',
    tip2: 'If fans light up partially or skip LEDs, adjust the <strong>D_LED</strong> zone size above and use the <strong>LED Calibrator</strong> effect.',
    langToggle: "UA",
  },
  ua: {
    subtitle: "OpenRGB SDK · Hot-Reload рушій ефектів",
    connOk: "OpenRGB: підключено",
    connErr: "OpenRGB: немає зв'язку",
    reloadBtn: "↻ Оновити ефекти",
    powerOn: "● Світло УВІМК",
    powerOff: "○ Світло ВИМК",
    previewTitle: "Живий передперегляд корпусу",
    loadingZones: "Завантаження зон…",
    presetsTitle: "Пресети",
    presetPlaceholder: "Назва нового пресету…",
    savePreset: "+ Зберегти поточний",
    delPreset: "Видалити пресет",
    masterTitle: "Майстер-контроль",
    brightnessLabel: "Загальна яскравість",
    effectsTitle: "Ефекти",
    paramsTitlePrefix: "Параметри",
    devicesTitle: "Пристрої та зони",
    reconnectBtn: "Перепідключити",
    noDevices: "Пристрої OpenRGB не знайдено",
    toggleDevice: "Увімкнути / вимкнути пристрій",
    advSettings: "Дод. налаштування (режим / баланс)",
    ctrlMode: "Режим контролера",
    directMode: "Direct (PC-RGB)",
    hwModePrefix: "HW",
    hwColorTitle: "Колір апаратного режиму",
    colorBalPrefix: "Баланс кольору",
    devBrightness: "Яскравість",
    syncBtn: "Sync",
    syncTitle: "Скинути до 100% (синхронізувати із загальною яскравістю)",
    zonesSummary: (z, l) => `${z} зон · ${l} активних LED`,
    tipTitle: "Підказка для вайбкодингу",
    tip1: 'Усі анімації лежать у <code class="mono">effects/</code> — по одному Python-файлу на ефект. Зміни підхоплюються автоматично за секунду (або кнопкою <strong>Оновити ефекти</strong>).',
    tip2: 'Якщо на кулерах світиться не вся стрічка чи є зайві діоди — змініть розмір зони <strong>D_LED</strong> вище та увімкніть <strong>Калібрування діодів</strong>.',
    langToggle: "EN",
  },
};

const UA_PRESETS = {
  cyberpunk: "Кіберпанк",
  aurora: "Північне сяйво",
  warm_amber: "Теплий затишок",
  ice_comet: "Крижана комета",
  telemetry: "Навантаження CPU/RAM",
  night_stars: "Нічний космос",
};

const UA_ZONES = {
  "D_LED1 (Case Fans)": "D_LED1 (Корпус / кулери)",
  "D_LED2 (CPU Cooler)": "D_LED2 (Кулер проца)",
};

function t(key) {
  return (I18N[lang] || I18N.en)[key];
}

function trZone(name) {
  if (lang === "ua" && UA_ZONES[name]) return UA_ZONES[name];
  return name;
}

function trEffect(eff) {
  const u = lang === "ua" ? eff.i18n?.ua : null;
  if (!u) return eff;
  return {
    ...eff,
    name: u.name || eff.name,
    description: u.description || eff.description,
    params: eff.params.map((p) => {
      const lbl = (u.params && u.params[p.key]) || p.label;
      const opts = p.options
        ? p.options.map((o) => ({
            value: o.value,
            label: (u.options && u.options[o.value]) || o.label,
          }))
        : undefined;
      return { ...p, label: lbl, options: opts };
    }),
  };
}

function applyStaticTranslations() {
  document.documentElement.lang = lang === "ua" ? "uk" : "en";
  $("subtitleText").textContent = t("subtitle");
  $("langBtn").textContent = t("langToggle");
  $("reloadBtn").textContent = t("reloadBtn");
  $("previewTitle").textContent = t("previewTitle");
  $("presetsTitle").textContent = t("presetsTitle");
  $("presetNameInput").placeholder = t("presetPlaceholder");
  $("savePresetBtn").textContent = t("savePreset");
  $("masterTitle").textContent = t("masterTitle");
  $("brightnessLabel").textContent = t("brightnessLabel");
  $("effectsTitle").textContent = t("effectsTitle");
  $("devicesTitle").textContent = t("devicesTitle");
  $("reconnectBtn").textContent = t("reconnectBtn");
  $("tipTitle").textContent = t("tipTitle");
  $("tipBody1").innerHTML = t("tip1");
  $("tipBody2").innerHTML = t("tip2");
}

async function api(path, method = "GET", body = null) {
  const opts = { method, headers: {} };
  if (body !== null) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const res = await fetch(path, opts);
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || res.statusText);
  }
  return res.json();
}

function renderHeader(s) {
  const pill = $("connPill");
  if (s.connected) {
    pill.textContent = t("connOk");
    pill.className = "pill ok";
  } else {
    pill.textContent = t("connErr");
    pill.className = "pill err";
  }

  $("cpuPill").textContent = `CPU ${s.cpu.toFixed(0)}%`;
  $("gpuPill").textContent = s.gpu_temp !== null && s.gpu_temp !== undefined ? `GPU ${Math.round(s.gpu_temp)}°C` : "GPU --°C";
  $("ramPill").textContent = `RAM ${s.ram.toFixed(0)}%`;
  $("fpsPill").textContent = `${s.actual_fps.toFixed(0)} FPS`;

  const pbtn = $("powerBtn");
  if (s.power) {
    pbtn.textContent = t("powerOn");
    pbtn.className = "btn power on";
  } else {
    pbtn.textContent = t("powerOff");
    pbtn.className = "btn power off";
  }

  const bPct = Math.round(s.brightness * 100);
  $("brightnessSlider").value = bPct;
  $("brightnessVal").textContent = `${bPct}%`;

  const banner = $("errorBanner");
  const errMsg = s.connection_error || s.effect_error;
  if (errMsg) {
    banner.textContent = errMsg;
    banner.classList.remove("hidden");
  } else {
    banner.classList.add("hidden");
  }
}

function renderPresets(s) {
  const bar = $("presetsBar");
  bar.innerHTML = "";
  for (const p of s.presets) {
    const chip = document.createElement("div");
    chip.className = "preset-chip";
    const pName = lang === "ua" && UA_PRESETS[p.id] ? UA_PRESETS[p.id] : p.name;
    chip.innerHTML = `<span>${escapeHtml(pName)}</span>`;
    chip.addEventListener("click", async () => {
      appState = await api(`/api/presets/${encodeURIComponent(p.id)}/apply`, "POST");
      renderAll();
    });

    const del = document.createElement("button");
    del.className = "preset-del";
    del.title = t("delPreset");
    del.textContent = "×";
    del.addEventListener("click", async (ev) => {
      ev.stopPropagation();
      appState = await api(`/api/presets/${encodeURIComponent(p.id)}`, "DELETE");
      renderAll();
    });
    chip.appendChild(del);
    bar.appendChild(chip);
  }
}

function renderEffects(s) {
  const grid = $("effectsGrid");
  grid.innerHTML = "";
  for (const rawEff of s.effects) {
    const eff = trEffect(rawEff);
    const card = document.createElement("div");
    card.className = "effect-card" + (eff.id === s.active_effect ? " active" : "");
    card.innerHTML = `
      <div class="effect-card-title">${escapeHtml(eff.name)}</div>
      <div class="effect-card-desc">${escapeHtml(eff.description)}</div>
    `;
    card.addEventListener("click", async () => {
      appState = await api("/api/effect", "POST", { effect_id: eff.id });
      renderAll();
    });
    grid.appendChild(card);
  }
}

function renderParams(s) {
  const rawEff = s.effects.find((e) => e.id === s.active_effect);
  const grid = $("paramsGrid");
  grid.innerHTML = "";
  if (!rawEff) return;
  const eff = trEffect(rawEff);

  $("paramsTitle").textContent = `${t("paramsTitlePrefix")}: ${eff.name}`;
  $("paramsDesc").textContent = eff.description || "";
  $("paramsFile").textContent = `effects/${eff.file}`;

  const vals = eff.values || {};
  for (const p of eff.params) {
    const item = document.createElement("div");
    item.className = "param-item";
    const curVal = vals[p.key] !== undefined ? vals[p.key] : p.default;

    if (p.type === "color") {
      item.innerHTML = `
        <div class="control-label"><span>${escapeHtml(p.label)}</span><strong class="mono">${escapeHtml(curVal)}</strong></div>
        <div class="color-input-wrap">
          <input type="color" value="${escapeHtml(curVal)}" />
          <input type="text" class="mono" value="${escapeHtml(curVal)}" style="width:96px" />
        </div>
      `;
      const colorIn = item.querySelector('input[type="color"]');
      const textIn = item.querySelector('input[type="text"]');
      const badge = item.querySelector("strong");
      const update = (v) => {
        badge.textContent = v;
        colorIn.value = v;
        textIn.value = v;
        rawEff.values[p.key] = v;
        pushParam(eff.id, p.key, v);
      };
      colorIn.addEventListener("input", () => update(colorIn.value));
      textIn.addEventListener("change", () => {
        if (/^#[0-9a-fA-F]{6}$/.test(textIn.value.trim())) update(textIn.value.trim());
      });
    } else if (p.type === "range") {
      item.innerHTML = `
        <div class="control-label"><span>${escapeHtml(p.label)}</span><strong class="mono">${curVal}</strong></div>
        <input type="range" min="${p.min}" max="${p.max}" step="${p.step || 0.05}" value="${curVal}" />
      `;
      const slider = item.querySelector('input[type="range"]');
      const badge = item.querySelector("strong");
      slider.addEventListener("input", () => {
        const num = Number(slider.value);
        badge.textContent = num;
        rawEff.values[p.key] = num;
        pushParam(eff.id, p.key, num);
      });
    } else if (p.type === "toggle") {
      item.innerHTML = `
        <label class="toggle-wrap">
          <span>${escapeHtml(p.label)}</span>
          <input type="checkbox" class="switch" ${curVal ? "checked" : ""} />
        </label>
      `;
      const chk = item.querySelector('input[type="checkbox"]');
      chk.addEventListener("change", () => {
        rawEff.values[p.key] = chk.checked;
        pushParam(eff.id, p.key, chk.checked, true);
      });
    } else if (p.type === "select") {
      const optionsHtml = (p.options || [])
        .map((opt) => {
          const val = typeof opt === "object" ? opt.value : opt;
          const lbl = typeof opt === "object" ? opt.label : opt;
          return `<option value="${escapeHtml(val)}" ${val === curVal ? "selected" : ""}>${escapeHtml(lbl)}</option>`;
        })
        .join("");
      item.innerHTML = `
        <div class="control-label"><span>${escapeHtml(p.label)}</span></div>
        <select>${optionsHtml}</select>
      `;
      const sel = item.querySelector("select");
      sel.addEventListener("change", () => {
        rawEff.values[p.key] = sel.value;
        pushParam(eff.id, p.key, sel.value, true);
      });
    }

    grid.appendChild(item);
  }
}

function renderDevices(s) {
  const list = $("devicesList");
  list.innerHTML = "";
  if (!s.devices.length) {
    list.innerHTML = `<div class="muted">${escapeHtml(t("noDevices"))}</div>`;
    return;
  }

  for (const dev of s.devices) {
    const box = document.createElement("div");
    box.className = "device-box";

    const head = document.createElement("div");
    head.className = "device-head";
    head.innerHTML = `
      <div>
        <div class="device-name">${escapeHtml(dev.name)}</div>
        <div class="device-meta">${escapeHtml(dev.type)} · ${dev.led_count} LED${dev.is_smbus ? " · SMBus" : " · HID"}</div>
      </div>
      <input type="checkbox" class="switch" ${dev.enabled ? "checked" : ""} title="${escapeHtml(t("toggleDevice"))}" />
    `;
    const metaEl = head.querySelector(".device-meta");
    head.querySelector("input").addEventListener("change", async (e) => {
      appState = await api("/api/device/toggle", "POST", {
        name: dev.name,
        enabled: e.target.checked,
      });
      renderAll();
    });
    box.appendChild(head);

    const isSynced = dev.brightness === null || dev.brightness === undefined;
    const devBriPct = Math.round((isSynced ? (s.brightness ?? 1.0) : dev.brightness) * 100);
    const briRow = document.createElement("div");
    briRow.className = "zone-row";
    briRow.innerHTML = `
      <div class="zone-row-top">
        <span>${escapeHtml(t("devBrightness"))}</span>
        <div style="display:flex;align-items:center;gap:6px;">
          <button class="quick-size-btn dev-bri-sync" title="${escapeHtml(t("syncTitle"))}" style="${isSynced ? "opacity:0.45;" : ""}">${escapeHtml(t("syncBtn"))}</button>
          <span class="mono muted dev-bri-val">${devBriPct}%</span>
        </div>
      </div>
      <input type="range" class="dev-bri-slider" data-dev="${escapeHtml(dev.name)}" min="0" max="100" step="2" value="${devBriPct}" />
    `;
    const devBriSlider = briRow.querySelector("input");
    const devBriVal = briRow.querySelector(".dev-bri-val");
    const devBriSync = briRow.querySelector(".dev-bri-sync");
    let devBriTimer = null;
    const applyDevBri = (valOrNull, immediate = false) => {
      const synced = valOrNull === null;
      const pct = synced ? Math.round((appState?.brightness ?? 1.0) * 100) : valOrNull;
      devBriSlider.value = pct;
      devBriVal.textContent = `${pct}%`;
      devBriSync.style.opacity = synced ? "0.45" : "1";
      dev.brightness = synced ? null : pct / 100.0;
      clearTimeout(devBriTimer);
      const send = () => api("/api/device/brightness", "POST", { name: dev.name, brightness: dev.brightness }).catch(console.error);
      if (immediate) send();
      else devBriTimer = setTimeout(send, 45);
    };
    devBriSlider.addEventListener("input", () => applyDevBri(Number(devBriSlider.value), false));
    devBriSync.addEventListener("click", () => applyDevBri(null, true));
    box.appendChild(briRow);

    const advItems = [];

    if (dev.modes && dev.modes.length > 1) {
      const mrow = document.createElement("div");
      mrow.className = "zone-row";
      const curMode = dev.active_hw_mode || "Direct";
      const curColor = dev.hw_color || "#00e5ff";
      const supportsColor = (dev.color_modes || []).includes(curMode);
      const opts = dev.modes
        .map((m) => {
          const lbl = m === "Direct" ? t("directMode") : `${t("hwModePrefix")}: ${m}`;
          return `<option value="${escapeHtml(m)}" ${m === curMode ? "selected" : ""}>${escapeHtml(lbl)}</option>`;
        })
        .join("");
      mrow.innerHTML = `
        <div class="zone-row-top">
          <span>${escapeHtml(t("ctrlMode"))}</span>
          <div style="display:flex;align-items:center;gap:6px;">
            <input type="color" class="hw-color-picker" value="${escapeHtml(curColor)}" title="${escapeHtml(t("hwColorTitle"))}" style="width:32px;height:26px;${supportsColor ? "" : "display:none;"}" />
            <select style="max-width:205px">${opts}</select>
          </div>
        </div>
      `;
      const selEl = mrow.querySelector("select");
      const colEl = mrow.querySelector(".hw-color-picker");
      let modeTimer = null;
      selEl.addEventListener("change", () => {
        const chosenMode = selEl.value;
        dev.active_hw_mode = chosenMode;
        const canColor = (dev.color_modes || []).includes(chosenMode);
        colEl.style.display = canColor ? "" : "none";
        clearTimeout(modeTimer);
        modeTimer = setTimeout(async () => {
          try {
            appState = await api("/api/device/mode", "POST", {
              name: dev.name,
              mode: chosenMode,
              color: colEl.value,
            });
          } catch (err) {
            console.error(err);
          }
        }, 120);
      });
      colEl.addEventListener("change", async () => {
        dev.hw_color = colEl.value;
        try {
          appState = await api("/api/device/mode", "POST", {
            name: dev.name,
            mode: selEl.value,
            color: colEl.value,
          });
        } catch (err) {
          console.error(err);
        }
      });
      advItems.push(mrow);
    }

    for (const z of dev.zones) {
      const zrow = document.createElement("div");
      zrow.className = "zone-row";
      zrow.innerHTML = `
        <div class="zone-row-top">
          <span>${escapeHtml(trZone(z.name))}</span>
          <span class="mono muted zone-led-badge">${z.leds_count} LED</span>
        </div>
      `;
      const badgeEl = zrow.querySelector(".zone-led-badge");

      if (z.resizable) {
        const ctrl = document.createElement("div");
        ctrl.className = "resize-controls";
        ctrl.innerHTML = `
          <input type="number" min="${z.leds_min}" max="${z.leds_max}" value="${z.leds_count}" />
          <div class="quick-sizes">
            ${[6, 8, 12, 16, 24, 32, 48]
              .map((n) => `<button class="quick-size-btn" data-n="${n}">${n}</button>`)
              .join("")}
          </div>
        `;
        const numIn = ctrl.querySelector("input");
        const timerKey = `${dev.index}:${z.index}`;

        const commitSize = async (rawVal) => {
          const parsed = parseInt(rawVal, 10);
          if (Number.isNaN(parsed)) return;
          const clamped = Math.max(z.leds_min, Math.min(z.leds_max, parsed));
          z.leds_count = clamped;
          badgeEl.textContent = `${clamped} LED`;
          try {
            appState = await api("/api/zone/resize", "POST", {
              dev_idx: dev.index,
              zone_idx: z.index,
              size: clamped,
            });
            const updatedDev = appState.devices.find((d) => d.index === dev.index);
            if (updatedDev) {
              metaEl.textContent = `${updatedDev.type} · ${updatedDev.led_count} LED${updatedDev.is_smbus ? " · SMBus" : " · HID"}`;
            }
          } catch (err) {
            console.error(err);
          }
        };

        const scheduleResize = (val, immediate = false) => {
          clearTimeout(resizeTimers[timerKey]);
          if (immediate) {
            commitSize(val);
          } else {
            resizeTimers[timerKey] = setTimeout(() => commitSize(val), 100);
          }
        };

        numIn.addEventListener("input", () => scheduleResize(numIn.value, false));
        numIn.addEventListener("keydown", (e) => {
          if (e.key === "ArrowUp" || e.key === "ArrowDown") {
            e.preventDefault();
            const cur = parseInt(numIn.value, 10) || z.leds_min;
            const next = Math.max(z.leds_min, Math.min(z.leds_max, cur + (e.key === "ArrowUp" ? 1 : -1)));
            numIn.value = next;
            scheduleResize(next, false);
          }
        });
        ctrl.querySelectorAll(".quick-size-btn").forEach((b) => {
          b.addEventListener("click", () => {
            numIn.value = b.dataset.n;
            scheduleResize(b.dataset.n, true);
          });
        });
        zrow.appendChild(ctrl);
      }

      if (z.balance && Array.isArray(z.balance)) {
        const balRow = document.createElement("div");
        balRow.className = "zone-row";
        balRow.innerHTML = `<div class="zone-row-top"><span>${escapeHtml(t("colorBalPrefix"))}: ${escapeHtml(z.name)}</span></div>`;
        const bWrap = document.createElement("div");
        bWrap.style.cssText = "display:grid;grid-template-columns:repeat(3,1fr);gap:6px;margin-top:4px;";
        const labels = ["R", "G", "B"];
        const colors = ["#ff5b7f", "#3be898", "#47a8ff"];
        let balTimer = null;
        labels.forEach((ch, ci) => {
          const pct = Math.round((z.balance[ci] ?? 1.0) * 100);
          const cell = document.createElement("div");
          cell.innerHTML = `
            <div style="display:flex;justify-content:space-between;font-size:0.72rem;color:${colors[ci]}">
              <span>${ch}</span><span class="mono">${pct}%</span>
            </div>
            <input type="range" min="20" max="100" step="2" value="${pct}" style="accent-color:${colors[ci]}" />
          `;
          const inp = cell.querySelector("input");
          const valSpan = cell.querySelector(".mono");
          inp.addEventListener("input", () => {
            const v = Number(inp.value);
            valSpan.textContent = `${v}%`;
            z.balance[ci] = v / 100.0;
            clearTimeout(balTimer);
            balTimer = setTimeout(() => {
              api("/api/ram/balance", "POST", { zone_name: z.name, rgb: z.balance }).catch(console.error);
            }, 60);
          });
          bWrap.appendChild(cell);
        });
        balRow.appendChild(bWrap);
        advItems.push(balRow);
      }

      box.appendChild(zrow);
    }

    if (advItems.length > 0) {
      const details = document.createElement("details");
      details.className = "adv-details";
      if (openAdvDevices.has(dev.name)) details.open = true;
      details.addEventListener("toggle", () => {
        if (details.open) openAdvDevices.add(dev.name);
        else openAdvDevices.delete(dev.name);
      });
      const sum = document.createElement("summary");
      sum.textContent = t("advSettings");
      details.appendChild(sum);
      advItems.forEach((el) => details.appendChild(el));
      box.appendChild(details);
    }

    list.appendChild(box);
  }
}

function pushParam(effectId, key, val, immediate = false) {
  const timerKey = `${effectId}:${key}`;
  clearTimeout(paramTimers[timerKey]);
  const send = () =>
    api(`/api/effect/${encodeURIComponent(effectId)}/params`, "POST", {
      params: { [key]: val },
    }).catch(console.error);

  if (immediate) {
    send();
  } else {
    paramTimers[timerKey] = setTimeout(send, 40);
  }
}

let cachedZoneKeys = "";

function updatePreview(frame) {
  const zones = frame.zones || [];
  if (typeof frame.cpu === "number") $("cpuPill").textContent = `CPU ${frame.cpu.toFixed(0)}%`;
  if (typeof frame.gpu_temp === "number") $("gpuPill").textContent = `GPU ${Math.round(frame.gpu_temp)}°C`;
  if (typeof frame.ram === "number") $("ramPill").textContent = `RAM ${frame.ram.toFixed(0)}%`;
  if (typeof frame.fps === "number") $("fpsPill").textContent = `${frame.fps.toFixed(0)} FPS`;

  const totalLeds = zones.reduce((acc, z) => acc + z.colors.length, 0);
  $("ledSummary").textContent = t("zonesSummary")(zones.length, totalLeds);

  const sig = zones.map((z) => `${z.key}:${z.colors.length}:${z.hw_mode || ""}`).join("|");
  const stage = $("previewStage");

  if (sig !== cachedZoneKeys) {
    cachedZoneKeys = sig;
    stage.innerHTML = "";
    for (const z of zones) {
      const box = document.createElement("div");
      const isWide = z.colors.length > 20;
      box.className = `zone-preview${isWide ? " wide" : ""}${z.role === "ram" ? " ram-zone" : ""}`;
      box.dataset.key = z.key;
      const hwTag = z.hw_mode ? ` · HW: ${escapeHtml(z.hw_mode)}` : "";
      box.innerHTML = `
        <div class="zone-preview-head">
          <strong>${escapeHtml(trZone(z.name))}</strong>
          <span class="mono">${z.colors.length} LED${hwTag}</span>
        </div>
        <div class="led-strip"></div>
      `;
      const strip = box.querySelector(".led-strip");
      for (let i = 0; i < z.colors.length; i++) {
        const dot = document.createElement("div");
        dot.className = "led-dot";
        dot.title = `${trZone(z.name)} #${i}`;
        strip.appendChild(dot);
      }
      stage.appendChild(box);
    }
  }

  const bri = Math.max(0.05, appState?.brightness ?? 1.0);
  // Keep browser preview clearly visible even at low hardware brightness (e.g. 5-20%)
  const previewBoost = bri < 0.55 ? (0.55 ** 1.6) / (bri ** 1.6) : 1.0;

  for (const z of zones) {
    const box = stage.querySelector(`.zone-preview[data-key="${z.key}"]`);
    if (!box) continue;
    const dots = box.querySelectorAll(".led-dot");
    for (let i = 0; i < z.colors.length && i < dots.length; i++) {
      const [r, g, b] = z.colors[i];
      const dot = dots[i];
      const pr = Math.min(255, Math.round(r * previewBoost));
      const pg = Math.min(255, Math.round(g * previewBoost));
      const pb = Math.min(255, Math.round(b * previewBoost));
      const lit = pr + pg + pb > 8;
      dot.style.backgroundColor = `rgb(${pr},${pg},${pb})`;
      dot.style.boxShadow = lit ? `0 0 10px rgba(${pr},${pg},${pb},0.75)` : "none";
    }
  }
}

function connectPreviewWS() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  previewSocket = new WebSocket(`${proto}://${location.host}/ws/preview`);
  previewSocket.onmessage = (ev) => {
    try {
      updatePreview(JSON.parse(ev.data));
    } catch {}
  };
  previewSocket.onclose = () => {
    setTimeout(connectPreviewWS, 1500);
  };
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function renderAll() {
  applyStaticTranslations();
  if (!appState) return;
  renderHeader(appState);
  renderPresets(appState);
  renderEffects(appState);
  renderParams(appState);
  renderDevices(appState);
}

$("langBtn").addEventListener("click", () => {
  lang = lang === "en" ? "ua" : "en";
  localStorage.setItem("pcrgb_lang", lang);
  cachedZoneKeys = "";
  renderAll();
});

$("powerBtn").addEventListener("click", async () => {
  if (!appState) return;
  appState = await api("/api/master", "POST", { power: !appState.power });
  renderAll();
});

let masterTimer = null;
$("brightnessSlider").addEventListener("input", (e) => {
  const pct = Number(e.target.value);
  $("brightnessVal").textContent = `${pct}%`;
  if (appState) {
    appState.brightness = pct / 100.0;
    for (const dev of appState.devices || []) {
      if (dev.brightness === null || dev.brightness === undefined) {
        const sl = document.querySelector(`.dev-bri-slider[data-dev="${CSS.escape(dev.name)}"]`);
        if (sl) {
          sl.value = pct;
          const lbl = sl.closest(".zone-row")?.querySelector(".dev-bri-val");
          if (lbl) lbl.textContent = `${pct}%`;
        }
      }
    }
  }
  clearTimeout(masterTimer);
  masterTimer = setTimeout(() => {
    api("/api/master", "POST", { brightness: pct / 100.0 }).catch(console.error);
  }, 35);
});

$("reloadBtn").addEventListener("click", async () => {
  appState = await api("/api/effects/reload", "POST");
  renderAll();
});

$("reconnectBtn").addEventListener("click", async () => {
  const res = await api("/api/reconnect", "POST");
  appState = res.state;
  renderAll();
});

$("savePresetBtn").addEventListener("click", async () => {
  const inp = $("presetNameInput");
  const name = inp.value.trim();
  if (!name) {
    inp.focus();
    return;
  }
  const res = await api("/api/presets", "POST", { name });
  inp.value = "";
  appState = res.state;
  renderAll();
});

async function boot() {
  applyStaticTranslations();
  appState = await api("/api/state");
  renderAll();
  connectPreviewWS();
  setInterval(async () => {
    try {
      const fresh = await api("/api/state");
      const oldEffSig = (appState?.effects || []).map((e) => `${e.id}:${e.params.length}:${e.error}`).join("|");
      const newEffSig = (fresh.effects || []).map((e) => `${e.id}:${e.params.length}:${e.error}`).join("|");
      const connChanged = appState?.connected !== fresh.connected;
      appState = fresh;
      renderHeader(fresh);
      if (oldEffSig !== newEffSig || connChanged) {
        renderEffects(fresh);
        renderParams(fresh);
        if (!$("devicesList").contains(document.activeElement)) {
          renderDevices(fresh);
        }
      }
    } catch {}
  }, 3000);
}

boot();
