/* SmartWidget */
(() => {
'use strict';

// ═══ ЗАЩИТА ОТ ДВОЙНОЙ ВСТАВКИ ═══
window.__SW_MOUNTED__ = window.__SW_MOUNTED__ || {};

// ═══ КОНФИГ из data-* атрибутов ═══
const sc = document.currentScript;
const widgetId     = (sc?.dataset?.widgetId     || '').trim();
const _guessBackendFromScript = () => {
  try {
    const src = sc?.getAttribute('src') || sc?.src || '';
    if (!src) return '';
    const u = new URL(src, window.location.href);
    // /smartwidget/static/widget.js -> /smartwidget
    const p = u.pathname.replace(/\/static\/widget\.js(?:\/)?$/i, '');
    const basePath = p || '';
    return `${u.origin}${basePath}`.replace(/\/+$/, '');
  } catch (_) { return ''; }
};
const backend      = ((sc?.dataset?.backend || '') || _guessBackendFromScript()).replace(/\/+$/, '');
const title        = sc?.dataset?.title         || 'SmartWidget';
const subtitle     = sc?.dataset?.subtitle      || '';
const logo         = sc?.dataset?.logo          || '';
const phone        = sc?.dataset?.phone         || '';
const _initPrimary = sc?.dataset?.primaryColor  || '';
const _initBtn     = sc?.dataset?.btnColor      || _initPrimary || '';

const _swMountSource = sc?.dataset?.source || widgetId || '';
const _swKey = backend + '|' + _swMountSource;
if (window.__SW_MOUNTED__[_swKey]) { console.warn('[SW] already mounted for', _swKey, '— skipping'); return; }
window.__SW_MOUNTED__[_swKey] = true;

if (!backend) {
  console.warn('[SW] backend not resolved. Pass data-backend or use script src like https://host/smartwidget/static/widget.js');
  return;
}

// Доп. защита: если на странице уже есть корни виджета — убираем их,
// чтобы не было двух инстансов (панель/launcher "разъезжаются").
try {
  const existingRoots = document.querySelectorAll('.gcw-root');
  if (existingRoots.length > 0) {
    existingRoots.forEach((n) => { try { n.remove(); } catch (_) {} });
  }
} catch (_) {}

// Критический стабилизатор layout: защищает от внешних CSS/инжектов,
// которые сдвигают внутренние блоки панели.
try {
  if (!document.getElementById('gcw-critical-layout-fix')) {
    const st = document.createElement('style');
    st.id = 'gcw-critical-layout-fix';
    st.textContent = `
      .gcw-root{direction:ltr!important}
      .gcw-panel{overflow:hidden!important;align-items:stretch!important}
      .gcw-file-input{display:none!important}
      .gcw-header,.gcw-body,.gcw-chips-wrap,.gcw-callback-bar,.gcw-footer{
        position:relative!important;left:0!important;right:auto!important;
        margin:0!important;transform:translateX(0)!important;
        width:100%!important;max-width:100%!important;box-sizing:border-box!important
      }
      .gcw-brand{justify-content:flex-start!important;overflow:visible!important}
      .gcw-brand-text{align-items:flex-start!important;overflow:visible!important}
    `;
    document.head.appendChild(st);
  }
} catch (_) {}

// Иконки соцсетей
const LINKS = [
  { key:'telegram',    bg:'#229ED9', url: sc?.dataset?.telegram     ,          svg:'<svg viewBox="0 0 24 24" fill="currentColor"><path d="M12 0C5.373 0 0 5.373 0 12s5.373 12 12 12 12-5.373 12-12S18.627 0 12 0zm5.562 8.248-1.97 9.289c-.145.658-.537.818-1.084.508l-3-2.21-1.447 1.394c-.16.16-.295.295-.605.295l.213-3.053 5.56-5.023c.242-.213-.054-.333-.373-.12L7.26 14.4l-2.95-.924c-.64-.203-.654-.64.136-.95l11.526-4.443c.537-.194 1.006.131.59.165z"/></svg>' },
  { key:'whatsapp',    bg:'#25D366', url: sc?.dataset?.whatsapp     , svg:'<svg viewBox="0 0 24 24" fill="currentColor"><path d="M17.472 14.382c-.297-.149-1.758-.867-2.03-.967-.273-.099-.471-.148-.67.15-.197.297-.767.966-.94 1.164-.173.199-.347.223-.644.075-.297-.15-1.255-.463-2.39-1.475-.883-.788-1.48-1.761-1.653-2.059-.173-.297-.018-.458.13-.606.134-.133.298-.347.446-.52.149-.174.198-.298.298-.497.099-.198.05-.371-.025-.52-.075-.149-.669-1.612-.916-2.207-.242-.579-.487-.5-.669-.51-.173-.008-.371-.01-.57-.01-.198 0-.52.074-.792.372-.272.297-1.04 1.016-1.04 2.479 0 1.462 1.065 2.875 1.213 3.074.149.198 2.096 3.2 5.077 4.487.709.306 1.262.489 1.694.625.712.227 1.36.195 1.871.118.571-.085 1.758-.719 2.006-1.413.248-.694.248-1.289.173-1.413-.074-.124-.272-.198-.57-.347m-5.421 7.403h-.004a9.87 9.87 0 01-5.031-1.378l-.361-.214-3.741.982.998-3.648-.235-.374a9.86 9.86 0 01-1.51-5.26c.001-5.45 4.436-9.884 9.888-9.884 2.64 0 5.122 1.03 6.988 2.898a9.825 9.825 0 012.893 6.994c-.003 5.45-4.437 9.884-9.885 9.884m8.413-18.297A11.815 11.815 0 0012.05 0C5.495 0 .16 5.335.157 11.892c0 2.096.547 4.142 1.588 5.945L.057 24l6.305-1.654a11.882 11.882 0 005.683 1.448h.005c6.554 0 11.89-5.335 11.893-11.893a11.821 11.821 0 00-3.48-8.413z"/></svg>' },
  { key:'viber',       bg:'#7360F2', url: sc?.dataset?.viber        ,        svg:'<svg viewBox="0 0 512 512" fill="currentColor"><path d="M444 49.9C431.3 38.2 379.9.9 265.3.4c0 0-135.1-8.1-200.9 52.3C27.8 89.3 14.9 143 13.5 209.5c-1.4 66.5-3.1 191.1 117 224.9h.1l-.1 51.6s-.8 20.8 13 25c16.6 5.2 26.4-10.7 42.3-27.8 8.7-9.4 20.7-23.2 29.8-33.7 82.2 6.9 145.3-8.9 152.5-11.2 16.6-5.4 110.5-17.4 125.7-142 15.8-128.6-7.6-209.8-49.8-246.4zM457.9 289c-12.9 104-89 110.6-103.2 115.1-6 1.9-61.9 15.7-131.2 11.2 0 0-52 62.7-68.2 79-5 5.1-10.5 4.6-10.4-5.5 0-6.4.4-79.7.4-79.7C34.3 378.1 36.1 271.8 37.3 216c1.2-55.8 12.1-101.7 43.2-131.8C124.7 48 244.9 54.9 244.9 54.9c96.6.4 143.2 29.4 153.9 39.3 36.5 31.6 55.4 103.7 59.1 194.8z"/><path d="M326.2 164.8c-3.7-25.7-16.7-41.6-42.9-45.3M281.6 153.9c-1.7-14-9.2-20.8-22.8-22.2M231.2 159.6c-4.1-68 58.1-70.8 99.8-34.7 20.5 18.2 29.7 46.8 32.5 76.7M247.7 197.7s-3.4-38.4-20.9-26.5c-8.2 5.6-8 17.7-5.9 26.5 2.9 11.3 8.3 22.1 14.6 31.6 8.4 12.8 17.8 24.9 28.1 36.2 14.8 16.2 31.5 30.6 49.9 42.8 9.5 6.3 20.3 11.7 31.6 14.6 8.8 2.1 20.9 2.3 26.5-5.9 11.9-17.5-26.5-20.9-26.5-20.9"/></svg>' },
  { key:'vk',          bg:'#4680C2', url: sc?.dataset?.vk           ,   svg:'<svg viewBox="0 0 24 24" fill="currentColor"><path d="M15.684 0H8.316C1.592 0 0 1.592 0 8.316v7.368C0 22.408 1.592 24 8.316 24h7.368C22.408 24 24 22.408 24 15.684V8.316C24 1.592 22.408 0 15.684 0zm3.692 17.123h-1.744c-.66 0-.864-.525-2.05-1.727-1.033-1-1.49-1.135-1.744-1.135-.356 0-.458.102-.458.593v1.575c0 .424-.135.678-1.253.678-1.846 0-3.896-1.118-5.335-3.202C4.624 10.857 4.03 8.57 4.03 8.096c0-.254.102-.491.593-.491h1.744c.44 0 .61.203.78.677.864 2.49 2.303 4.675 2.896 4.675.22 0 .322-.102.322-.66V9.721c-.068-1.186-.695-1.287-.695-1.71 0-.204.17-.407.44-.407h2.743c.373 0 .508.203.508.643v3.473c0 .372.17.508.271.508.22 0 .407-.136.813-.542 1.254-1.406 2.151-3.574 2.151-3.574.119-.254.322-.491.762-.491h1.744c.525 0 .644.27.525.643-.22 1.017-2.354 4.031-2.354 4.031-.186.305-.254.44 0 .78.186.254.796.779 1.203 1.253.745.847 1.32 1.558 1.473 2.05.17.49-.085.745-.576.745z"/></svg>' },
  { key:'max',         bg:'#1a7fe8', url: sc?.dataset?.max, svg:'<svg viewBox="0 0 24 24" fill="currentColor"><circle cx="12" cy="12" r="10" fill="white" opacity="0.25"/><ellipse cx="12" cy="11" rx="7" ry="6" fill="white" opacity="0.9"/><text x="8.5" y="14" font-size="5.5" font-weight="900" font-family="Arial,sans-serif" fill="#1a7fe8">Max</text><path d="M9 17 Q12 19 15 17" stroke="white" stroke-width="1" fill="white" opacity="0.9"/></svg>' },
  { key:'maps_google', bg:'#4285F4', url: sc?.dataset?.maps_google  , svg:'<svg viewBox="0 0 24 24" fill="currentColor"><path d="M12 2C8.13 2 5 5.13 5 9c0 5.25 7 13 7 13s7-7.75 7-13c0-3.87-3.13-7-7-7zm0 9.5c-1.38 0-2.5-1.12-2.5-2.5s1.12-2.5 2.5-2.5 2.5 1.12 2.5 2.5-1.12 2.5-2.5 2.5z"/></svg><text x="7" y="23" font-size="5" fill="white" font-family="Arial">G</text>' },
  { key:'maps_yandex', bg:'#FC3F1D', url: sc?.dataset?.maps_yandex , svg:'<svg viewBox="0 0 24 24" fill="currentColor"><path d="M12 1.5C8.41 1.5 5.5 4.41 5.5 8c0 5.25 6.5 14.5 6.5 14.5S18.5 13.25 18.5 8c0-3.59-2.91-6.5-6.5-6.5zm0 9c-1.38 0-2.5-1.12-2.5-2.5S10.62 5.5 12 5.5s2.5 1.12 2.5 2.5S13.38 10.5 12 10.5z"/><text x="9" y="10" font-size="6" fill="white" font-weight="bold" font-family="Arial">Я</text></svg>' },
];  // Все мессенджеры рендерятся, скрываются если нет URL


const DEFAULT_CHIPS = ['Перезвоните мне'];

// Новые data-* атрибуты
const btnColor    = sc?.dataset?.btnColor   || sc?.dataset?.primaryColor || '';
const edgeOffset  = sc?.dataset?.edgeOffset || '20';
const welcomeMsg  = sc?.dataset?.welcome    || '';
const widgetIcon  = sc?.dataset?.icon       || 'car';  // car|chat|support|url
const widgetPos   = sc?.dataset?.position    || 'right';
const msngTg      = sc?.dataset?.msngTg    !== 'false';
const msngWa      = sc?.dataset?.msngWa    !== 'false';
const widgetSource = sc?.dataset?.source || widgetId || '';  // #8 мультисайт / widget-id
const widgetVariant = widgetId || widgetSource || '';
const _cfgQuery = () => {
  if (!widgetVariant) return '';
  const v = encodeURIComponent(widgetVariant);
  return `widget_id=${v}&source=${v}`;
};

let ACTIVE_CHIPS = [...DEFAULT_CHIPS];
let _swCfg = {
  primary_color: _initPrimary,
  btn_color:     _initBtn,
};
(async () => {
    try {
        const q = _cfgQuery();
        const r = await fetch(`${backend}/api/widget-config?${q ? (q + '&') : ''}t=` + Date.now());
        if (r.ok) {
            const d = await r.json();
            if (d.chips && d.chips.length) ACTIVE_CHIPS = d.chips.map(c => c.text);
            if (d.settings) {
                _swCfg = { ..._swCfg, ...d.settings };
                // Применяем цвета из настроек
                _applyColors(_swCfg);
                // Скрыть кнопку прикрепления файла если запрещено
                if (d.settings.allow_file_upload === false) {
                    attachBtn.style.display = 'none';
                    fileInput.style.setProperty("display", "none", "important");
                }
            }
        }
    } catch {
        // fallback to separate endpoints
        try {
            const src = encodeURIComponent(widgetVariant || 'widget');
            const r = await fetch(`${backend}/chips?source=${src}`);
            if (r.ok) { const d = await r.json(); if (d.chips?.length) ACTIVE_CHIPS = d.chips.map(c => c.text); }
        } catch {}
    }
})();

// ═══ УТИЛИТЫ ═══
const mk = (tag, cls) => { const el = document.createElement(tag); if (cls) el.className = cls; return el; };

// ═══ СОСТОЯНИЕ (localStorage) ═══
const LS_KEY = 'sw_state_v1_' + backend;
const LS_TTL_MS = 30 * 24 * 3600 * 1000;
const getOrCreateUID = () => {
  const UID_KEY = 'sw_uid_' + backend;
  let uid = localStorage.getItem(UID_KEY);
  if (!uid) {
    const arr = new Uint8Array(16);
    crypto.getRandomValues(arr);
    uid = 'u_' + Array.from(arr, b => b.toString(16).padStart(2, '0')).join('');
    localStorage.setItem(UID_KEY, uid);
  }
  return uid;
};
const loadSt = () => {
  try {
    const raw = JSON.parse(localStorage.getItem(LS_KEY) || 'null');
    if (!raw || typeof raw !== 'object' || typeof raw.ts !== 'number') return raw; // совместимость со старым форматом
    if (Date.now() - raw.ts > LS_TTL_MS) { localStorage.removeItem(LS_KEY); return null; }
    return raw.data;
  } catch { return null; }
};
const saveSt = s => { try { localStorage.setItem(LS_KEY, JSON.stringify({ data: s, ts: Date.now() })); } catch {} };

let state = loadSt();
if (!state) {
  state = { session_id: getOrCreateUID(), messages: [], userName: null };
  saveSt(state);
}

// ═══ CSS ═══
const lnk = mk('link'); lnk.rel = 'stylesheet';
lnk.href = `${backend}/static/widget.css?v=9.1`;
document.head.appendChild(lnk);

// ═══ ROOT ═══
// ═══ ПРИМЕНЕНИЕ ЦВЕТОВ ═══
function _applyColors(cfg) {
  if (!cfg) return;
  const r = root || document.querySelector('.gcw-root');
  if (!r) return;
  const primary = cfg.primary_color || cfg.primaryColor || '';
  const btn     = cfg.btn_color     || cfg.btnColor     || primary || '';
  if (primary) {
    r.style.setProperty('--gcw-primary', primary);
    r.style.setProperty('--gcw-accent', primary);
    // Шапка
    const hdr = r.querySelector('.gcw-header');
    if (hdr) hdr.style.background = primary;
    // Кнопка отправки
    const sendBtn = r.querySelector('.gcw-send');
    if (sendBtn) sendBtn.style.background = primary;
  }
  if (btn) {
    r.style.setProperty('--gcw-btn', btn);
    // FAB кнопка
    const fab = r.querySelector('.gcw-launcher');
    if (fab) fab.style.background = btn;
  }
  // Позиция
  if (cfg.position) {
    r.setAttribute('data-pos', cfg.position);
    r.style.setProperty('--gcw-side', cfg.position === 'left' ? '0' : 'auto');
  }
  // Отступ от края
  if (cfg.edge_offset !== undefined) {
    r.style.setProperty('--gcw-edge', cfg.edge_offset + 'px');
  }
  // Заголовок и подзаголовок
  if (cfg.title) {
    const t = r.querySelector('.gcw-title');
    if (t) t.textContent = cfg.title;
  }
  if (cfg.subtitle !== undefined) {
    const s = r.querySelector('.gcw-subtitle');
    if (s) s.textContent = cfg.subtitle;
  }
  // Телефон — показываем в subtitle если subtitle пустой
  if (cfg.phone !== undefined) {
    const s = r.querySelector('.gcw-subtitle');
    if (s && (!cfg.subtitle)) s.textContent = cfg.phone || '';
  }
  // Приветственное сообщение — обновляем первое сообщение бота если оно приветствие
  if (cfg.welcome !== undefined && cfg.welcome !== '') {
    const firstMsg = r.querySelector('.gcw-messages .gcw-msg-bot:first-child .gcw-bubble, .gcw-messages .gcw-msg.gcw-bot:first-child');
    if (firstMsg) firstMsg.textContent = cfg.welcome;
  }
  // Мессенджеры — показать/скрыть кнопки
  // Иконка FAB
  if (cfg.icon && typeof _setFabIcon === 'function') _setFabIcon(cfg.icon);
  // Позиция виджета — panel и launcherWrap
  if (cfg.position) {
    const isLeft = cfg.position === 'left';
    const panelEl = r.querySelector('.gcw-panel');
    const launchWrap = r.querySelector('.gcw-launcher-wrap');
    const sidebarEl = r.querySelector('.gcw-sidebar');
    if (panelEl) {
      if (isLeft) { panelEl.style.left = 'calc(20px + env(safe-area-inset-left,0px))'; panelEl.style.right = 'auto'; }
      else { panelEl.style.right = 'calc(20px + env(safe-area-inset-right,0px))'; panelEl.style.left = 'auto'; }
    }
    if (launchWrap) {
      launchWrap.style.right = isLeft ? 'auto' : (cfg.edge_offset || 20) + 'px';
      launchWrap.style.left  = isLeft ? (cfg.edge_offset || 20) + 'px' : 'auto';
    }
  }
  // Мессенджеры: показываем/скрываем + обновляем URL
  const msngUrlMap = {
    'telegram':  'telegram_url',
    'whatsapp':  'whatsapp_url',
    'viber':     'viber_url',
    'vk':        'vk_url',
    'max':       'max_url',
  };
  const msngEnMap = {
    'msng_tg':    'telegram',
    'msng_wa':    'whatsapp',
    'msng_viber': 'viber',
    'msng_vk':    'vk',
    'msng_max':   'max',
  };
  // Обновляем URL мессенджеров
  Object.entries(msngUrlMap).forEach(([ariaVal, cfgKey]) => {
    const url = cfg[cfgKey];
    if (url !== undefined) {
      r.querySelectorAll(`[aria-label="${ariaVal}"]`).forEach(el => {
        if (url) { el.href = url; el.style.display = ''; }
        else { el.style.display = 'none'; }
      });
    }
  });
  // Показываем/скрываем по галочке
  Object.entries(msngEnMap).forEach(([cfgKey, ariaVal]) => {
    if (cfg[cfgKey] !== undefined) {
      const url = cfg[msngUrlMap[ariaVal]];
      const show = !!cfg[cfgKey] && !!url;
      r.querySelectorAll(`[aria-label="${ariaVal}"]`).forEach(el => {
        el.style.display = show ? '' : 'none';
      });
    }
  });
  // Офлайн-баннер
  if (cfg.offline_enabled !== undefined) {
    const ob = r.querySelector('.gcw-offline-banner');
    if (ob) ob.style.display = cfg.offline_enabled ? '' : 'none';
  }
  if (cfg.offline_message !== undefined) {
    const ob = r.querySelector('.gcw-offline-banner');
    if (ob) ob.textContent = cfg.offline_message;
  }
  // Быстрые кнопки (chips) — обновляем если переданы
  if (cfg.chips && Array.isArray(cfg.chips)) {
    ACTIVE_CHIPS = cfg.chips;
    if (typeof renderChips === 'function') renderChips(ACTIVE_CHIPS);
  }
  // Прикрепление файлов
  if (cfg.allow_file_upload !== undefined) {
    const ab = r.querySelector('.gcw-attach-btn');
    const fi = r.querySelector('.gcw-file-input');
    if (ab) ab.style.display = cfg.allow_file_upload ? '' : 'none';
    if (fi) fi.style.setProperty("display", "none", "important");
  }
}

// Экспортируем _applyColors для demo.html preview
window._gcwApplyColors = _applyColors;

const root = mk('div', 'gcw-root');
root.id = 'gcw-root';
document.body.appendChild(root);
// Применяем цвета из data-атрибутов сразу (до загрузки API)
if (_initPrimary || _initBtn) _applyColors(_swCfg);

// ═══ LAUNCHER ═══
const launcherWrap = mk('div', 'gcw-launcher-wrap');
const launcher = mk('button', 'gcw-launcher');
launcher.setAttribute('aria-label', 'Открыть чат');
launcher.setAttribute('aria-expanded', 'false');
// ═══ ИКОНКА FAB ═══
const FAB_ICONS = {
  chat: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>',
  support: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 18v-6a9 9 0 0 1 18 0v6"/><path d="M21 19a2 2 0 0 1-2 2h-1a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2h3z"/><path d="M3 19a2 2 0 0 0 2 2h1a2 2 0 0 0 2-2v-3a2 2 0 0 0-2-2H3z"/></svg>',
};
function _setFabIcon(iconKey) {
  const svg = (iconKey === 'car') ? '🚗' : (FAB_ICONS[iconKey] || FAB_ICONS.support || FAB_ICONS.chat || '💬');
  launcher.innerHTML = '<span class="gcw-launcher-icon">' + svg + '</span>';
}
_setFabIcon(widgetIcon);
// Позиция при инициализации
if (widgetPos) _applyColors({position: widgetPos});
const onlineDot = mk('div', 'gcw-online-dot');
launcherWrap.append(launcher, onlineDot);
root.appendChild(launcherWrap);

// ═══ PANEL ═══
const panel = mk('div', 'gcw-panel gcw-hidden');
panel.setAttribute('role', 'dialog');
panel.setAttribute('aria-label', 'Чат поддержки');
root.appendChild(panel);

// ═══ ШАПКА ═══
const header = mk('div', 'gcw-header');

const brand = mk('div', 'gcw-brand');
const imgEl = mk('img', 'gcw-logo');
imgEl.src = logo; imgEl.alt = title;
if (!logo) {
  imgEl.style.display = 'none';
}
imgEl.onerror = () => {
  imgEl.style.display = 'none';
  const fb = mk('div', 'gcw-logo-fallback');
  fb.textContent = (title || 'GC').slice(0,2).toUpperCase();
  fb.style.cssText = 'width:42px;height:42px;border-radius:12px;background:rgba(255,255,255,.25);color:#fff;font-weight:900;font-size:16px;display:flex;align-items:center;justify-content:center;flex-shrink:0;';
  brand.insertBefore(fb, brandText);
};
const brandText = mk('div', 'gcw-brand-text');
const titleEl = mk('div', 'gcw-title'); titleEl.textContent = title;
const subtitleEl = mk('div', 'gcw-subtitle'); subtitleEl.textContent = subtitle;
brandText.append(titleEl, subtitleEl);
brand.append(imgEl, brandText);

const headerRight = mk('div', 'gcw-header-right');

// Верхняя строка: иконки + крестик
const topRow = mk('div', 'gcw-hico-row');
const headerLinks = mk('div', 'gcw-header-links');

LINKS.forEach(({ bg, url, svg, key }) => {
  const a = mk('a', 'gcw-hico');
  a.href = url || '#'; a.target = '_blank'; a.rel = 'noopener noreferrer';
  a.setAttribute('aria-label', key);
  a.style.background = bg; a.style.color = '#fff';
  if (!url) a.style.display = 'none';
  a.innerHTML = svg;
  headerLinks.appendChild(a);
});

const closeBtn = mk('button', 'gcw-close');
closeBtn.setAttribute('aria-label', 'Закрыть чат');
closeBtn.textContent = '✕';

// Нижняя строка: кнопка новый диалог — в cbBar, не в шапке
const newChatBtn = mk('button', 'gcw-new-chat');
newChatBtn.setAttribute('aria-label', 'Начать новый диалог');
newChatBtn.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-.08-8.49"/></svg> Новый диалог';

topRow.append(closeBtn);
headerRight.append(topRow);
header.append(brand, headerRight);

// ═══ SIDEBAR — боковые иконки ═══
const updateSidebarPos = () => {
  const r = panel.getBoundingClientRect();
  sidebar.style.left = '';
  sidebar.style.right = '';
  sidebar.style.left = Math.max(8, r.left - 34 - 8) + 'px';
  const safeBottom = parseInt(getComputedStyle(document.documentElement).getPropertyValue('--gcw-safe-bottom') || '0');
  sidebar.style.bottom = (window.innerHeight - r.bottom + safeBottom) + 'px';
  sidebar.style.top = 'auto';
};
window.addEventListener('resize', updateSidebarPos);
window.addEventListener('orientationchange', updateSidebarPos);
window.visualViewport?.addEventListener('resize', updateSidebarPos);

// ═══ МОБИЛЬНАЯ ВЫСОТА (Visual Viewport) ═══
// Фиксирует баг «пустой экран сверху» когда браузерный chrome скрывается/появляется
const updateVVH = () => {
  const h = window.visualViewport?.height || window.innerHeight;
  document.documentElement.style.setProperty('--gcw-vvh', h + 'px');
};
updateVVH();
window.visualViewport?.addEventListener('resize', updateVVH);
window.addEventListener('resize', updateVVH);
window.addEventListener('orientationchange', updateVVH);
const sidebar = mk('div', 'gcw-sidebar gcw-hidden');
LINKS.forEach(({ bg, url, svg, key }) => {
  const a = mk('a', 'gcw-sidebar-ico');
  a.href = url || '#'; a.target = '_blank'; a.rel = 'noopener noreferrer';
  a.setAttribute('aria-label', key);
  a.style.background = bg;
  if (!url) a.style.display = 'none';
  a.innerHTML = svg;
  sidebar.appendChild(a);
});
root.appendChild(sidebar);

// ═══ BODY ═══
const body = mk('div', 'gcw-body');
const msgs = mk('div', 'gcw-messages');
body.appendChild(msgs);

// Scroll-down кнопка
const scrollDownBtn = mk('button', 'gcw-scroll-down');
scrollDownBtn.setAttribute('aria-label', 'Прокрутить вниз');
scrollDownBtn.textContent = '↓';
body.appendChild(scrollDownBtn);

// ═══ ЧИПСЫ ═══
const chipsWrap = mk('div', 'gcw-chips-wrap');
const chips = mk('div', 'gcw-chips');
chipsWrap.appendChild(chips);

// ═══ КНОПКА ЗВОНКА ═══
const cbBar = mk('div', 'gcw-callback-bar');
let cbBtn = null;
if (phone) {
  cbBtn = mk('button', 'gcw-callback-style');
  cbBtn.innerHTML = '📞 Перезвоните мне';
  cbBar.appendChild(cbBtn);
}
const newChatBtn2 = mk('button', 'gcw-callback-style');
newChatBtn2.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" width="13" height="13"><polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-.08-8.49"/></svg> Новый диалог';
newChatBtn2.onclick = () => newChatBtn.click();
cbBar.appendChild(newChatBtn2);

// ═══ ФУТЕР ═══
const footer = mk('div', 'gcw-footer');
const inp = mk('input', 'gcw-input');
inp.type = 'text'; inp.placeholder = 'Напишите ваш вопрос...';
inp.setAttribute('aria-label', 'Введите сообщение');
inp.setAttribute('inputmode', 'text');
inp.setAttribute('enterkeyhint', 'send');
inp.setAttribute('autocomplete', 'off');

const attachBtn = mk('button', 'gcw-attach-btn');
attachBtn.type = 'button';
attachBtn.setAttribute('aria-label', 'Прикрепить файл');
attachBtn.classList.add('gcw-attach-btn');
attachBtn.innerHTML = '📎';
attachBtn.style.cssText = 'background:none;border:none;cursor:pointer;font-size:18px;padding:4px 6px;color:#888;flex-shrink:0;line-height:1;';

const fileInput = mk('input', 'gcw-file-input');
fileInput.type = 'file';
fileInput.multiple = true;
fileInput.style.setProperty("display", "none", "important");

const sndBtn = mk('button', 'gcw-send');
sndBtn.textContent = 'Отправить';
sndBtn.addEventListener('click', () => {
  if (_pendingFiles.length) { uploadPendingFiles(); }
  if (inp.value.trim()) send();
});
footer.append(attachBtn, fileInput, inp, sndBtn);

// ═══ ПРЕВЬЮ ФАЙЛОВ ═══
const filePreviewBar = mk('div', 'gcw-file-preview-bar');
filePreviewBar.style.cssText = 'display:none;padding:6px 10px;background:rgba(59,130,246,.08);border-top:1px solid rgba(59,130,246,.2);font-size:12px;flex-wrap:wrap;gap:6px;';

let _pendingFiles = [];
const MAX_FILE_SIZE = 10 * 1024 * 1024;
const MAX_FILES_PER_BATCH = 8;
const ALLOWED_FILE_EXT = new Set([
  'pdf','png','jpg','jpeg','webp','gif',
  'doc','docx','xls','xlsx','txt','csv','zip','rar',
  'mp3','ogg','wav','m4a','mp4','webm'
]);

const _extOf = (name = '') => {
  const p = String(name).toLowerCase().split('.');
  return p.length > 1 ? p[p.length - 1] : '';
};

const validateIncomingFiles = (files) => {
  const accepted = [];
  const rejected = [];
  files.forEach((f) => {
    const ext = _extOf(f.name);
    if (!ext || !ALLOWED_FILE_EXT.has(ext)) {
      rejected.push(`${f.name}: недопустимый формат`);
      return;
    }
    if (f.size > MAX_FILE_SIZE) {
      rejected.push(`${f.name}: больше 10MB`);
      return;
    }
    accepted.push(f);
  });
  return { accepted, rejected };
};

const addPendingFiles = (incoming) => {
  const room = Math.max(0, MAX_FILES_PER_BATCH - _pendingFiles.length);
  const sliced = incoming.slice(0, room);
  _pendingFiles = [..._pendingFiles, ...sliced];
  renderFilePreview();
  return incoming.length - sliced.length;
};

const renderFilePreview = () => {
  if (!_pendingFiles.length) { filePreviewBar.style.display = 'none'; return; }
  filePreviewBar.style.display = 'flex';
  filePreviewBar.innerHTML = _pendingFiles.map((f, i) => {
    const kb = (f.size / 1024).toFixed(0);
    return `<span style="background:var(--gcw-accent,#3b82f6,#3b82f6);background:rgba(59,130,246,.15);border:1px solid rgba(59,130,246,.3);border-radius:6px;padding:2px 8px;display:flex;align-items:center;gap:5px;">
      📄 ${f.name} <span style="color:#888">(${kb}KB)</span>
      <button onclick="gcwRemoveFile(${i})" style="background:none;border:none;cursor:pointer;color:#e53e3e;font-size:14px;line-height:1;padding:0 2px;">×</button>
    </span>`;
  }).join('');
};

window.gcwRemoveFile = (i) => {
  _pendingFiles.splice(i, 1);
  renderFilePreview();
};

attachBtn.onclick = () => fileInput.click();
fileInput.onchange = (e) => {
  const incoming = Array.from(e.target.files || []);
  const { accepted, rejected } = validateIncomingFiles(incoming);
  const droppedByLimit = addPendingFiles(accepted);
  if (rejected.length || droppedByLimit > 0) {
    let text = '';
    if (rejected.length) text += `Некоторые файлы пропущены:\n${rejected.slice(0,4).join('\n')}`;
    if (droppedByLimit > 0) text += `${text ? '\n' : ''}Превышен лимит: максимум ${MAX_FILES_PER_BATCH} файлов за раз.`;
    state.messages.push({ role: 'bot', text });
    saveSt(state);
    renderMsgs();
  }
  fileInput.value = '';
};

// ═══ RESIZE HANDLES ═══
['nw','ne','sw','se'].forEach(dir => {
  const h = mk('div', `gcw-rh gcw-rh-${dir}`);
  panel.appendChild(h);
});

panel.append(header, body, chipsWrap, cbBar, filePreviewBar, footer);

console.log('[SW] DOM построен');

// ═══ КОНФИГ ИЗ БЭКЕНДА — ссылки мессенджеров + расширенные настройки ═══
const _CFG_LINK_MAP = {
  telegram:    'telegram_url',
  whatsapp:    'whatsapp_url',
  viber:       'viber_url',
  vk:          'vk_url',
  maps_google: 'maps_url',
  maps_yandex: 'maps_url',
};

// Звук уведомления (Web Audio API — без внешних файлов)
const _playNotifSound = () => {
  try {
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.connect(gain); gain.connect(ctx.destination);
    osc.frequency.setValueAtTime(880, ctx.currentTime);
    osc.frequency.setValueAtTime(660, ctx.currentTime + 0.1);
    gain.gain.setValueAtTime(0.3, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.4);
    osc.start(ctx.currentTime);
    osc.stop(ctx.currentTime + 0.4);
  } catch {}
};

// Красная точка на лаунчере
const _notifDot = mk('div', 'gcw-notif-dot');
_notifDot.style.cssText = 'display:none;position:absolute;top:-3px;right:-3px;width:12px;height:12px;background:#e53e3e;border-radius:50%;border:2px solid #fff;pointer-events:none;';
launcher.style.position = 'relative';
launcher.appendChild(_notifDot);

(async () => {
  try {
    const q = _cfgQuery();
    const r = await fetch(`${backend}/widget/settings${q ? ('?' + q) : ''}`);
    if (!r.ok) return;
    _swCfg = await r.json();
    const cfg = _swCfg;

    // Ссылки мессенджеров
    [sidebar, headerLinks].forEach(container => {
      container.querySelectorAll('a[aria-label]').forEach(a => {
        const field = _CFG_LINK_MAP[a.getAttribute('aria-label')];
        if (field === undefined) return;
        const url = (cfg[field] || '').trim();
        if (!url || url === '#') { a.style.display = 'none'; }
        else { a.href = url; a.style.display = ''; }
      });
    });

    // Аватар в шапке (изображение/видео)
    const avatarMode = (cfg.avatar_display_mode || 'image').toLowerCase();
    if (avatarMode === 'video' && cfg.video_url) {
      const avatarVideo = mk('video', 'gcw-logo');
      avatarVideo.src = cfg.video_url;
      avatarVideo.muted = cfg.video_muted !== false;
      avatarVideo.autoplay = cfg.video_autoplay !== false;
      avatarVideo.loop = cfg.video_loop !== false;
      avatarVideo.playsInline = true;
      avatarVideo.preload = 'metadata';
      avatarVideo.style.cssText = 'width:42px;height:42px;border-radius:50%;object-fit:cover;flex-shrink:0;background:#111;';
      avatarVideo.onerror = () => avatarVideo.style.display = 'none';
      imgEl.style.display = 'none';
      brand.insertBefore(avatarVideo, brandText);
      if (avatarVideo.autoplay) {
        avatarVideo.play().catch(() => {});
      }
    } else if (cfg.avatar_url) {
      const avatarImg = mk('img', 'gcw-logo');
      avatarImg.src = cfg.avatar_url;
      avatarImg.alt = title;
      avatarImg.style.cssText = 'width:42px;height:42px;border-radius:50%;object-fit:cover;flex-shrink:0;';
      avatarImg.onerror = () => avatarImg.style.display = 'none';
      imgEl.style.display = 'none';
      brand.insertBefore(avatarImg, brandText);
    }

    // Офлайн баннер
    if (cfg.offline_enabled) {
      const offBanner = mk('div', 'gcw-offline-banner');
      offBanner.style.cssText = 'background:rgba(245,158,11,.12);border-bottom:1px solid rgba(245,158,11,.3);padding:8px 14px;font-size:12px;color:#d97706;text-align:center;';
      offBanner.textContent = cfg.offline_message || 'Мы сейчас не работаем. Оставьте заявку — ответим утром.';
      panel.insertBefore(offBanner, body);
    }

    // Автооткрытие
    const autoOpenSec = cfg.auto_open || 0;
    if (autoOpenSec > 0) {
      setTimeout(() => {
        if (panel.classList.contains('gcw-hidden')) launcher.click();
      }, autoOpenSec * 1000);
    }

    // Exit intent
    if (cfg.exit_intent) {
      let _exitFired = false;
      document.addEventListener('mouseleave', (e) => {
        if (e.clientY > 10 || _exitFired) return;
        _exitFired = true;
        if (panel.classList.contains('gcw-hidden')) launcher.click();
      });
    }

    // Голосовое приветствие при открытии (видео-аватар обычно сам содержит звук)
    if (cfg.audio_url && (cfg.avatar_display_mode || 'image') !== 'video') {
      const _origOnclick = launcher.onclick;
      let _audioPlayed = false;
      launcher.addEventListener('click', () => {
        if (!_audioPlayed && panel.classList.contains('gcw-hidden')) {
          _audioPlayed = true;
          try {
            const audio = new Audio(cfg.audio_url);
            audio.volume = 0.7;
            audio.play().catch(() => {});
          } catch {}
        }
      }, { capture: false });
    }

  } catch {}
})();

// ═══ МОДАЛКА ЗАЯВКИ ═══
const mbd = mk('div', 'gcw-modal-backdrop gcw-hidden');
const modal = mk('div', 'gcw-modal');
modal.setAttribute('role', 'dialog');
modal.setAttribute('aria-label', 'Форма заявки');
modal.innerHTML = `

  <div class="gcw-modal-head">
    <button class="gcw-modal-x" type="button" aria-label="Закрыть">✕</button>
    <img class="gcw-modal-logo" src="${logo}" onerror="this.style.display='none'"/>
    <div class="gcw-modal-title">📋 Оставить заявку</div>
    <div class="gcw-modal-subtitle">Заполните форму — менеджер свяжется с вами</div>
  </div>
  <div class="gcw-form gcw-form-1col">
    <div class="gcw-field gcw-wide"><label>Ваше имя <span class="gcw-req">*</span></label><input name="name" required placeholder="Иван Петров" inputmode="text" autocomplete="name"/></div>
    <div class="gcw-field gcw-wide"><label>Телефон <span class="gcw-req">*</span></label><input name="phone" required placeholder="+7 или +..." type="tel" inputmode="tel" autocomplete="tel"/></div>
    <div class="gcw-field gcw-wide"><label>Ваш вопрос</label>
      <textarea name="comment" placeholder="Опишите, чем можем помочь"></textarea>
    </div>
    <div class="gcw-form-hint">* Имя и телефон обязательны для заполнения</div>
  </div>
  <div class="gcw-modal-footer">
    <button class="gcw-btn-ghost" type="button" data-cancel>Отмена</button>
    <button class="gcw-btn-primary" type="submit">✅ Отправить заявку</button>
  </div>`;

mbd.appendChild(modal);
document.body.appendChild(mbd);

// ═══ МОДАЛКА ЗВОНКА ═══
const cbd = mk('div', 'gcw-modal-backdrop gcw-hidden');
const cbModal = mk('div', 'gcw-modal');
cbModal.setAttribute('role', 'dialog');
cbModal.setAttribute('aria-label', 'Форма обратного звонка');
cbModal.innerHTML = `
  <div class="gcw-modal-head">
    <button class="gcw-modal-x" type="button" aria-label="Закрыть">✕</button>
    <img class="gcw-modal-logo" src="${logo}" onerror="this.style.display='none'"/>
    <div class="gcw-modal-title">📞 Перезвоните мне</div>
    <div class="gcw-modal-subtitle">Оставьте номер — перезвоним в течение 15 минут</div>

  </div>
  <div class="gcw-form gcw-form-1col">
    <div class="gcw-field gcw-wide">
      <label>Ваше имя <span class="gcw-req">*</span></label>
      <input name="name" required placeholder="Как к вам обращаться?" inputmode="text" autocomplete="name"/>
    </div>
    <div class="gcw-field gcw-wide">
      <label>Телефон <span class="gcw-req">*</span></label>
      <input name="phone" required placeholder="+7 или +..." type="tel" inputmode="tel" autocomplete="tel"/>
    </div>
    <div class="gcw-field gcw-wide">
      <label>Когда удобно позвонить?</label>
      <input name="comment" placeholder="Например: после 15:00"/>
    </div>
  </div>
  <div class="gcw-modal-footer">
    <button class="gcw-btn-ghost" type="button" data-cancel>Отмена</button>
    <button class="gcw-btn-primary" type="submit">📞 Заказать звонок</button>
  </div>`;
cbd.appendChild(cbModal);
document.body.appendChild(cbd);

// ═══ ЛОГИКА МОДАЛОК ═══
let _gcwDatesInited = false;
const openM  = () => {
  mbd.classList.remove('gcw-hidden');
  setTimeout(() => { const f = modal.querySelector('input,select,textarea'); if (f) f.focus(); }, 50);
  if(!_gcwDatesInited){_gcwDatesInited=true;setTimeout(gcwSetMinDates,50);} else { const ds=document.getElementById('gcw-date-start'); if(ds){ds.min=localISODate();} } };
const closeM = () => mbd.classList.add('gcw-hidden');
const openCb  = () => {
  cbd.classList.remove('gcw-hidden');
  // Предзаполняем из контекста сессии
  const ctx = state.context || {};
  const nameInp = cbModal.querySelector('[name=name]');
  const phoneInp = cbModal.querySelector('[name=phone]');
  if (nameInp && !nameInp.value && ctx.name) nameInp.value = ctx.name;
  if (phoneInp && !phoneInp.value && ctx.phone) phoneInp.value = ctx.phone;
};
const closeCb = () => cbd.classList.add('gcw-hidden');
mbd.addEventListener('click', e => { if (e.target === mbd) closeM(); });
modal.querySelector('.gcw-modal-x').onclick = closeM;
mbd.querySelector('[data-cancel]').onclick = closeM;
cbd.addEventListener('click', e => { if (e.target === cbd) closeCb(); });
cbModal.querySelector('.gcw-modal-x').onclick = closeCb;
cbd.querySelector('[data-cancel]').onclick = closeCb;
if (cbBtn) cbBtn.onclick = openCb;

// ═══ РАСЧЁТ ЦЕНЫ ═══
async function gcwCalcPrice() {
  const model = document.getElementById('gcw-sel-model')?.value;
  const d1 = document.getElementById('gcw-date-start')?.value;
  const d2 = document.getElementById('gcw-date-end')?.value;
  const block = document.getElementById('gcw-price-block');
  const val = document.getElementById('gcw-price-val');
  if (!model || !d1 || !d2 || !block || !val) { if (block) block.style.display = 'none'; return; }
  const start = new Date(d1), end = new Date(d2);
  if (end <= start) { block.style.display = 'none'; return; }
  const days = Math.round((end - start) / 86400000);
  try {
    const r = await fetch(`${backend}/price?model=${encodeURIComponent(model)}&days=${days}`);
    const data = await r.json();
    if (data.total) { val.textContent = `${data.rate}€/день × ${days} дн. = ${data.total}€`; block.style.display = 'block'; }
    else block.style.display = 'none';
  } catch { block.style.display = 'none'; }
}

// Возвращает YYYY-MM-DD в локальной таймзоне (без смещения UTC)
const localISODate = () => {
  const d = new Date();
  d.setMinutes(d.getMinutes() - d.getTimezoneOffset());
  return d.toISOString().split('T')[0];
};

function gcwSetMinDates() {
  const today = localISODate();
  const ds = document.getElementById('gcw-date-start');
  const de = document.getElementById('gcw-date-end');
  if (ds) { ds.min = today; ds.addEventListener('change', function() { if (de) { de.min = this.value; if (de.value && de.value < this.value) de.value = this.value; } gcwCalcPrice(); }); }
  if (de) { de.min = today; de.addEventListener('change', gcwCalcPrice); }
  const sm = document.getElementById('gcw-sel-model');
  if (sm) sm.addEventListener('change', gcwCalcPrice);
}

// ═══ РЕНДЕР СООБЩЕНИЙ ═══
const scrollToBottom = (force = false) => {
  const atBottom = body.scrollHeight - body.scrollTop - body.clientHeight < 80;
  if (force || atBottom) setTimeout(() => { body.scrollTop = body.scrollHeight; }, 50);
};


// ═══ MARKDOWN RENDERER (bot messages only) ═══
const sanitizeHref = (href) => {
  const raw = String(href || '').trim();
  if (/^(https?:\/\/|mailto:|tel:)/i.test(raw)) {
    return raw.replace(/"/g, '%22').replace(/'/g, '%27');
  }
  return '#';
};
const renderMd = (text) => {
  if (!text) return '';
  return text
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
    .replace(/\*(.+?)\*/g, '<em>$1</em>')
    .replace(/`(.+?)`/g, '<code>$1</code>')
    .replace(/\[([^\]]+)\]\(([^)]+)\)/g, (_, label, href) => `<a href="${sanitizeHref(href)}" target="_blank" rel="noopener noreferrer">${label}</a>`)
    .replace(/\n/g, '<br>');
};

const renderMsgs = () => {
  msgs.innerHTML = '';
  const totalMsgs = state.messages.length;
  state.messages.forEach((m, idx) => {
    const d = mk('div', 'gcw-msg ' + (m.role === 'user' ? 'gcw-user' : 'gcw-bot'));
    if (m.fileUrl) {
      d.textContent = '';
      const link = mk('a');
      link.href = m.fileUrl;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      link.textContent = `📥 ${m.fileName || 'Файл от менеджера'}`;
      link.style.cssText = 'color:#3b82f6;text-decoration:underline;word-break:break-all;';
      d.appendChild(link);
    } else if (m.text === '__PHONE_FORM__') {
      d.innerHTML = `<div style="font-size:13px;margin-bottom:6px">Оставьте ваш телефон, менеджер свяжется:</div>
        <div style="display:flex;gap:6px;align-items:center">
          <input type="tel" id="sw-inline-phone" placeholder="+7 (___) ___-__-__"
            style="flex:1;padding:6px 8px;border:1px solid #ddd;border-radius:6px;font-size:13px"/>
          <button id="sw-inline-phone-btn"
            style="padding:6px 10px;background:#2d6be4;color:#fff;border:none;border-radius:6px;cursor:pointer;font-size:13px">OK</button>
        </div>`;
      const pbtn = d.querySelector('#sw-inline-phone-btn');
      if (pbtn) pbtn.addEventListener('click', () => {
        const v = d.querySelector('#sw-inline-phone')?.value || '';
        if (!v) return;
        fetch(`${backend}/lead`, { method:'POST', headers:{'Content-Type':'application/json'},
          body: JSON.stringify({ session_id: state.session_id, name: (state.context && state.context.name) || '', phone: v, comment: (state.context && state.context.comment) || '' })
        }).catch(()=>{});
        d.innerHTML = '<span style="color:green">✓ Телефон принят! Менеджер свяжется с вами.</span>';
      });
    } else if (m.role === 'bot' || m.role === 'assistant') {
      d.innerHTML = renderMd(m.text);
    } else {
      d.textContent = m.text;
    }
    if (m.role === 'manager') {
      const badge = mk('span', 'gcw-manager-badge');
      badge.textContent = '👤 менеджер';
      d.appendChild(badge);
    }
    // Кнопки подтверждения заявки
    if (m.confirm) {
      const btnWrap = mk('div', 'gcw-confirm-btns');
      const yesBtn = mk('button', 'gcw-confirm-yes'); yesBtn.textContent = '✅ Верно, отправить';
      const editBtn = mk('button', 'gcw-confirm-edit'); editBtn.textContent = '✏️ Изменить';
      yesBtn.onclick = () => sendConfirm('да');
      editBtn.onclick = () => sendConfirm('нет');
      btnWrap.append(yesBtn, editBtn);
      d.appendChild(btnWrap);
    }
    // Статус доставки (✓✓) для сообщений пользователя
    if (m.role === 'user') {
      // Есть ли ответ бота/менеджера после этого сообщения?
      const hasReply = state.messages.slice(idx + 1).some(x => x.role === 'bot' || x.role === 'manager');
      const tick = mk('span', 'gcw-tick');
      tick.style.cssText = 'font-size:10px;opacity:.7;margin-left:4px;vertical-align:middle;';
      tick.textContent = hasReply ? '✓✓' : '✓';
      tick.style.color = hasReply ? '#60a5fa' : '#aaa';
      d.appendChild(tick);
    }
    msgs.appendChild(d);
  });
  // Оценка диалога
  if (_swCfg.rating_enabled && state._showRating && !state._rated) {
    const rWrap = mk('div', 'gcw-rating-wrap');
    rWrap.style.cssText = 'text-align:center;padding:12px;';
    rWrap.innerHTML = '<div style="font-size:13px;color:#8b91a8;margin-bottom:8px">Оцените диалог:</div>';
    const up = mk('button'); up.textContent = '👍'; up.className = 'gcw-rating-btn';
    up.style.cssText = 'font-size:24px;background:none;border:none;cursor:pointer;margin:0 8px;';
    const dn = mk('button'); dn.textContent = '👎'; dn.className = 'gcw-rating-btn';
    dn.style.cssText = up.style.cssText;
    const sendRating = async (val) => {
      state._rated = val; state._showRating = false; saveSt(state);
      try { await fetch(`${backend}/chat/rating`, { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({ session_id: state.session_id, rating: val }) }); } catch {}
      renderMsgs();
    };
    up.onclick = () => sendRating(1);
    dn.onclick = () => sendRating(-1);
    rWrap.append(up, dn);
    msgs.appendChild(rWrap);
  }
  scrollToBottom(true);
};

const renderChips = (arr) => {
  // Quick Replies — inline bubble buttons under last bot message
  chips.innerHTML = '';
  // Remove any existing quick-reply bubbles
  msgs.querySelectorAll('.gcw-quick-replies').forEach(el => el.remove());
  let list = (arr && arr.length > 0) ? arr : DEFAULT_CHIPS;
  if (!list.includes('Оставить заявку')) list = [...list.slice(0, 4), 'Оставить заявку'];
  list = list.slice(0, 5);
  // Render as inline bubble under last message
  const qr = mk('div', 'gcw-quick-replies');
  qr.style.cssText = 'display:flex;flex-wrap:wrap;gap:6px;padding:4px 8px 8px;';
  list.forEach(txt => {
    const b = mk('button', 'gcw-chip'); b.type = 'button'; b.textContent = txt;
    b.style.cssText = 'border-radius:16px;padding:5px 12px;font-size:12px;border:1px solid var(--accent,#2d6be4);background:#fff;color:var(--accent,#2d6be4);cursor:pointer;white-space:nowrap;';
    b.onclick = txt === 'Оставить заявку' ? () => { qr.remove(); openM(); }
              : txt === 'Перезвоните мне'  ? () => { qr.remove(); openCb(); }
              : () => { qr.remove(); send(txt); };
    qr.appendChild(b);
  });
  msgs.appendChild(qr);
  scrollToBottom();
};

// ═══ SCROLL DOWN КНОПКА ═══
body.addEventListener('scroll', () => {
  const atBottom = body.scrollHeight - body.scrollTop - body.clientHeight < 80;
  scrollDownBtn.classList.toggle('gcw-visible', !atBottom);
});
scrollDownBtn.onclick = () => { body.scrollTop = body.scrollHeight; };

// ═══ HTTP ═══
const post = async (url, data) => {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 25000);
  try {
    const r = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data), signal: ctrl.signal });
    clearTimeout(timer);
    const txt = await r.text();
    let j = null; try { j = JSON.parse(txt); } catch {}
    if (!r.ok) {
      const err = new Error(j?.detail || txt || `HTTP ${r.status}`);
      err.status = r.status;
      throw err;
    }
    return j;
  } catch (e) { clearTimeout(timer); throw e; }
};

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const shouldRetryChatError = (err) => {
  if (!err) return false;
  if (err.name === 'AbortError') return true;
  const s = Number(err.status || 0);
  if (s === 429 || s >= 500) return true;
  const msg = String(err.message || '').toLowerCase();
  return msg.includes('failed to fetch') || msg.includes('network') || msg.includes('timeout');
};

const postChatWithRetry = async (url, data, attempts = 2) => {
  let lastErr;
  for (let i = 0; i < attempts; i++) {
    try {
      return await post(url, data);
    } catch (err) {
      lastErr = err;
      if (!shouldRetryChatError(err) || i === attempts - 1) break;
      await sleep(700 * (i + 1));
    }
  }
  throw lastErr;
};

// ═══ DRAG & DROP ═══
body.addEventListener('dragover', e => { e.preventDefault(); body.style.outline = '2px dashed #3b82f6'; });
body.addEventListener('dragleave', () => { body.style.outline = ''; });
body.addEventListener('drop', e => {
  e.preventDefault();
  body.style.outline = '';
  const incoming = Array.from(e.dataTransfer.files || []);
  if (incoming.length) {
    const { accepted, rejected } = validateIncomingFiles(incoming);
    const droppedByLimit = addPendingFiles(accepted);
    if (rejected.length || droppedByLimit > 0) {
      let text = '';
      if (rejected.length) text += `Некоторые файлы пропущены:\n${rejected.slice(0,4).join('\n')}`;
      if (droppedByLimit > 0) text += `${text ? '\n' : ''}Превышен лимит: максимум ${MAX_FILES_PER_BATCH} файлов за раз.`;
      state.messages.push({ role: 'bot', text });
      saveSt(state);
      renderMsgs();
    }
  }
});

// ═══ ЗАГРУЗКА ФАЙЛОВ ═══
const uploadPendingFiles = async () => {
  if (!_pendingFiles.length) return;
  const files = [..._pendingFiles];
  _pendingFiles = [];
  renderFilePreview();

  const fd = new FormData();
  fd.append('session_id', state.session_id);
  files.forEach(f => fd.append('files', f));

  const uploadMsg = mk('div', 'gcw-msg gcw-bot');
  uploadMsg.innerHTML = '<div class="gcw-typing" aria-label="Загрузка..."><span></span><span></span><span></span></div>';
  msgs.appendChild(uploadMsg); scrollToBottom(true);

  try {
    const ctrl = new AbortController();
    const tid = setTimeout(() => ctrl.abort(), 60000);
    const r = await fetch(`${backend}/chat/upload`, { method: 'POST', body: fd, signal: ctrl.signal });
    clearTimeout(tid);
    try { msgs.removeChild(uploadMsg); } catch {}
    if (r.ok) {
      const data = await r.json();
      const ok = (data.files || []).filter(f => f.ok).length;
      const fail = (data.files || []).filter(f => !f.ok);
      let txt = `Файлы отправлены менеджеру (${ok} шт.)`;
      if (fail.length) txt += '\nОшибка: ' + fail.map(f => f.filename).join(', ');
      state.messages.push({ role: 'bot', text: txt });
      // Inline phone form trigger
      if (!state._phoneFormShown && state.messages.filter(m=>m.role==='user').length >= 2 && !(state.context && state.context.phone)) {
        state._phoneFormShown = true;
        state.messages.push({ role: 'bot', text: '__PHONE_FORM__' });
      }
    } else {
      state.messages.push({ role: 'bot', text: 'Не удалось загрузить файлы. Проверьте интернет и попробуйте снова.' });
    }
  } catch {
    try { msgs.removeChild(uploadMsg); } catch {}
    state.messages.push({ role: 'bot', text: 'Сеть недоступна. Файлы не отправлены, попробуйте ещё раз.' });
  }
  saveSt(state); renderMsgs();
};

// ═══ POLLING ═══
let pollActive = false, pollTimer = null, _pollDelay = 10000;
const startPolling = () => {
  if (pollActive) return; pollActive = true; _pollDelay = 10000;
  const poll = async () => {
    if (!pollActive) return;
    // пауза если вкладка скрыта
    if (document.hidden) { pollTimer = setTimeout(poll, 30000); return; }
    const ctrl = new AbortController();
    const tid = setTimeout(() => ctrl.abort(), 12000);
    try {
      const r = await fetch(`${backend}/chat/poll`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ session_id: state.session_id }),
        signal: ctrl.signal
      });
      clearTimeout(tid);
      if (r.ok) {
        const data = await r.json();
        _pollDelay = 10000; // сбрасываем backoff при успехе
        let hasNew = false;
        if (data.replies?.length > 0) {
          data.replies.forEach(msg => state.messages.push({ role: 'manager', text: msg }));
          hasNew = true;
        }
        if (data.files?.length > 0) {
          data.files.forEach(fi => {
            const fileUrl = backend + fi.url;
            state.messages.push({ role: 'manager', text: `Менеджер отправил файл: ${fi.filename}`, fileUrl, fileName: fi.filename });
          });
          hasNew = true;
        }
        // Typing indicator
        let typingEl = msgs.querySelector('.gcw-typing-bubble');
        if (data.is_manager_typing) {
          if (!typingEl) {
            typingEl = document.createElement('div');
            typingEl.className = 'gcw-typing-bubble gcw-msg gcw-msg-bot';
            typingEl.innerHTML = '<span class="gcw-typing-dots"><span>.</span><span>.</span><span>.</span></span>';
            msgs.appendChild(typingEl);
            scrollToBottom();
          }
        } else {
          if (typingEl) typingEl.remove();
        }
        if (hasNew) {
          saveSt(state); renderMsgs();
          if (panel.classList.contains('gcw-hidden')) {
            state._unread = (state._unread || 0) + (data.replies?.length || 0) + (data.files?.length || 0);
            let badge = launcher.querySelector('.gcw-unread-badge');
            if (!badge) {
              badge = document.createElement('span');
              badge.className = 'gcw-unread-badge';
              badge.style.cssText = 'position:absolute;top:-4px;right:-4px;background:#e53e3e;color:#fff;border-radius:50%;width:18px;height:18px;font-size:11px;font-weight:700;display:flex;align-items:center;justify-content:center;pointer-events:none;';
              launcher.style.position = 'relative';
              launcher.appendChild(badge);
            }
            badge.textContent = state._unread;
            // Красная точка (notification dot)
            if (_swCfg.notification_dot_enabled !== false) _notifDot.style.display = 'block';
            // Звук уведомления
            if (_swCfg.sound_enabled !== false) _playNotifSound();
          } else {
            state._unread = 0;
            const badge = launcher.querySelector('.gcw-unread-badge');
            if (badge) badge.remove();
            _notifDot.style.display = 'none';
            scrollToBottom(true);
          }
        }
      }
    } catch {
      clearTimeout(tid);
      _pollDelay = Math.min(_pollDelay * 2, 120000); // backoff до 2 минут
    }
    if (pollActive) pollTimer = setTimeout(poll, _pollDelay);
  };
  poll();
};
const stopPolling = () => { pollActive = false; if (pollTimer) { clearTimeout(pollTimer); pollTimer = null; } };

// ═══ ПРИВЕТСТВИЕ ═══
const greet = async () => {
  if (state.messages.length > 0) return;
  const text = welcomeMsg
    || (state.userName ? `Здравствуйте, ${state.userName}! Чем могу помочь?` : 'Здравствуйте! Чем могу помочь?');
  state.messages.push({ role: 'bot', text }); saveSt(state); renderMsgs();
  renderChips(ACTIVE_CHIPS);
};

// ═══ ОТПРАВКА ═══
let _sendLocked = false;
const send = async (text) => {
  if (_sendLocked) return;
  const msg = (text || inp.value || '').trim(); if (!msg) return;
  _sendLocked = true;
  state.messages.push({ role: 'user', text: msg }); saveSt(state); renderMsgs(); inp.value = '';

  const typing = mk('div', 'gcw-msg gcw-bot');
  typing.innerHTML = '<div class="gcw-typing" aria-label="Печатает..."><span></span><span></span><span></span></div>';
  msgs.appendChild(typing); scrollToBottom(true);

  try {
    const out = await postChatWithRetry(`${backend}/chat`, { session_id: state.session_id, message: msg, current_url: window.location.href, ..._utmParams }, 2);
    const reply = (out?.reply || '').trim() || 'Уточните запрос.';
    const msgObj = { role: 'bot', text: reply };
    // Если бот ждёт подтверждения — добавляем кнопки
    if (out?.awaiting_confirm) msgObj.confirm = true;
    state.messages.push(msgObj);
    if (!state.userName) {
      const nm = reply.match(/Привет,?\s+([А-ЯЁа-яёA-Za-z]+)[!,]/);
      if (nm) state.userName = nm[1];
    }
    saveSt(state);
    try { msgs.removeChild(typing); } catch {}
    renderMsgs();
    renderChips(out?.suggestions);
    if (out?.need_handoff) openM();
  } catch (err) {
    const isTimeout = err.name === 'AbortError';
    state.messages.push({ role: 'bot', text: isTimeout
      ? 'Извините, оператор сейчас занят — ответим в ближайшее время! Воспользуйтесь мессенджерами (иконки выше).'
      : 'Извините, что-то пошло не так с нашей стороны. Менеджер уже в курсе! Воспользуйтесь мессенджерами (иконки выше).' });
    saveSt(state);
    try { msgs.removeChild(typing); } catch {}
    renderMsgs(); renderChips(ACTIVE_CHIPS);
  } finally {
    try { msgs.removeChild(typing); } catch {}
    _sendLocked = false;
  }
};

const sendConfirm = (text) => send(text);

// ═══ ФОРМЫ ═══
modal.querySelector('[type=submit]').addEventListener('click', async e => {
  const _fd = new FormData();
  modal.querySelectorAll('input,select,textarea').forEach(i => { if(i.name) _fd.append(i.name, i.value); });
  const fd = _fd;
  const phone = fd.get('phone')?.toString().trim() || '';
  const name  = fd.get('name')?.toString().trim()  || '';
  // Валидация с подсветкой полей
  const _showErr = (inp, msg) => {
    inp.style.borderColor = '#e53e3e';
    inp.style.boxShadow = '0 0 0 2px rgba(229,62,62,.25)';
    inp.placeholder = msg;
    inp.focus();
    setTimeout(() => { inp.style.borderColor = ''; inp.style.boxShadow = ''; }, 3000);
  };
  const nameInp  = modal.querySelector('[name=name]');
  const phoneInp = modal.querySelector('[name=phone]');
  if (!name)  { _showErr(nameInp,  'Обязательное поле!'); return; }
  if (!phone) { _showErr(phoneInp, 'Обязательное поле!'); return; }
  const btn = modal.querySelector('[type=submit]');
  btn.textContent = 'Отправляем…'; btn.disabled = true;
  try {
    const res = await post(`${backend}/lead`, {
      session_id: state.session_id,
      name: fd.get('name')?.toString().trim() || '',
      phone: fd.get('phone')?.toString().trim() || '',
      comment: fd.get('comment')?.toString().trim() || '',
    });
    closeM();
    state.messages.push({ role: 'bot', text: `Заявка принята! Номер: #${res.booking_id || '—'}\n\nМенеджер свяжется с вами в ближайшее время.` });
    if (_swCfg.rating_enabled && !state._rated) state._showRating = true;
    saveSt(state); renderMsgs(); modal.querySelectorAll('input,select,textarea').forEach(i=>i.value=''); renderChips(ACTIVE_CHIPS);
  } catch {
    btn.textContent = 'Отправить заявку →'; btn.disabled = false;
    state.messages.push({ role: 'bot', text: 'Не удалось отправить заявку. Напишите в мессенджер (иконки в шапке).' });
    saveSt(state); renderMsgs();
  }
});

cbModal.querySelector('[type=submit]').addEventListener('click', async e => {
  const cbForm = cbModal.querySelector('.gcw-form');
  const fd = new FormData();
  cbForm.querySelectorAll('input,select,textarea').forEach(inp => { if(inp.name) fd.append(inp.name, inp.value); });
  const cbName = (fd.get('name')||'').trim();
  const cbPhone = (fd.get('phone')||'').trim();
  const _showCbErr = (inp, msg) => {
    inp.style.borderColor = '#e53e3e';
    inp.style.boxShadow = '0 0 0 2px rgba(229,62,62,.25)';
    inp.placeholder = msg;
    inp.focus();
    setTimeout(() => { inp.style.borderColor = ''; inp.style.boxShadow = ''; }, 3000);
  };
  const cbNameInp  = cbForm.querySelector('[name=name]');
  const cbPhoneInp = cbForm.querySelector('[name=phone]');
  if (!cbName)  { _showCbErr(cbNameInp,  'Обязательное поле!'); return; }
  if (!cbPhone) { _showCbErr(cbPhoneInp, 'Обязательное поле!'); return; }
  if (!/^[+]?[0-9]{7,15}$/.test(cbPhone.replace(/[\s\-\(\)]/g,''))) { _showCbErr(cbPhoneInp, 'Укажите корректный номер'); return; }
  try {
    await post(`${backend}/callback`, { session_id: state.session_id, name: fd.get('name')?.toString().trim() || '', phone: fd.get('phone')?.toString().trim() || '', comment: fd.get('comment')?.toString().trim() || '' });
    closeCb();
    state.messages.push({ role: 'bot', text: 'Заявка на звонок принята! Менеджер перезвонит вам в ближайшее время.' });
    saveSt(state); renderMsgs(); renderChips(ACTIVE_CHIPS);
  } catch {
    state.messages.push({ role: 'bot', text: `Не удалось отправить. Напишите в мессенджер (иконки в шапке).` });
    saveSt(state); renderMsgs();
  }
});

// Обёртка для confirm() — в кросс-доменном iframe window.confirm блокируется браузером
// и молча возвращает false, не давая пользователю начать новый диалог.
// Проверяем контекст: если iframe — пропускаем confirm.
const gcwConfirm = (msg) => {
  try {
    if (window.self !== window.top) return true; // cross-origin iframe
    return window.confirm(msg);
  } catch (_) {
    return true; // SecurityError при доступе к window.top из кросс-доменного iframe
  }
};

// ═══ НОВЫЙ ДИАЛОГ ═══
newChatBtn.onclick = async () => {
  if (!gcwConfirm('Начать новый диалог? История будет очищена.')) return;
  // Показать оценку перед сбросом, если включено и ещё не оценено
  if (_swCfg.rating_enabled && !state._rated && state.messages.length > 1) {
    state._showRating = true; saveSt(state); renderMsgs();
    setTimeout(async () => {
      const oldSid = state.session_id;
      try { await fetch(`${backend}/chat/reset`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ session_id: oldSid }) }); } catch {}
      const _newArr = new Uint8Array(12);
      crypto.getRandomValues(_newArr);
      state = { session_id: 's_' + Array.from(_newArr, b => b.toString(16).padStart(2, '0')).join(''), messages: [], userName: null };
      saveSt(state); renderMsgs(); renderChips(ACTIVE_CHIPS); await greet();
    }, 3000);
    return;
  }
  const oldSid = state.session_id;
  try { await fetch(`${backend}/chat/reset`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ session_id: oldSid }) }); } catch {}
  const _newArr = new Uint8Array(12);
  crypto.getRandomValues(_newArr);
  state = { session_id: 's_' + Array.from(_newArr, b => b.toString(16).padStart(2, '0')).join(''), messages: [], userName: null };
  saveSt(state); renderMsgs(); renderChips(ACTIVE_CHIPS); await greet();
};

// ═══ ОТКРЫТИЕ / ЗАКРЫТИЕ ═══
const resetPanelPos = () => {
  panel.style.left = 'auto'; panel.style.top = 'auto';
  panel.style.right = 'calc(20px + env(safe-area-inset-right, 0px))';
  panel.style.bottom = 'calc(90px + env(safe-area-inset-bottom, 0px))';
  panel.style.width = ''; panel.style.height = '';
};

launcher.onclick = async () => {
  const isOpen = !panel.classList.contains('gcw-hidden');
  if (isOpen) {
    panel.classList.add('gcw-hidden');
    panel.classList.remove('gcw-open');
    sidebar.classList.add('gcw-hidden');
    launcher.setAttribute('aria-expanded', 'false');
    stopPolling();
  } else {
    resetPanelPos();
    panel.classList.remove('gcw-hidden');
    panel.classList.add('gcw-open');
    state._unread = 0;
    const _badge = launcher.querySelector('.gcw-unread-badge');
    if (_badge) _badge.remove();
    _notifDot.style.display = 'none';
    sidebar.classList.remove('gcw-hidden');
    setTimeout(updateSidebarPos, 30);
    setTimeout(updateSidebarPos, 200);
    launcher.setAttribute('aria-expanded', 'true');
    await greet(); renderMsgs(); scrollToBottom(true);
    if (chips.children.length === 0) renderChips(ACTIVE_CHIPS);
    setTimeout(() => inp.focus(), 100);
    startPolling();
    onlineDot.style.background = '#22c55e';
  }
};

closeBtn.onclick = () => {
  // CSAT: show star rating on close if session has messages
  if (_swCfg.rating_enabled !== false && state.messages.length > 0 && !state._csat_rated) {
    const csatEl = document.createElement('div');
    csatEl.className = 'gcw-csat-bubble';
    csatEl.innerHTML = `<div class="gcw-bubble gcw-bubble-bot" style="text-align:center">
      <div style="margin-bottom:4px;font-size:13px">Оцените разговор:</div>
      <div class="gcw-csat-stars">${[1,2,3,4,5].map(i=>`<span data-r="${i}" style="font-size:22px;cursor:pointer">☆</span>`).join("")}</div>
    </div>`;
    csatEl.querySelectorAll('[data-r]').forEach(s => {
      s.addEventListener('click', () => {
        const r = parseInt(s.dataset.r);
        state._csat_rated = true; saveSt(state);
        fetch(`${backend}/api/csat`, { method:'POST', headers:{'Content-Type':'application/json'},
          body: JSON.stringify({ session_id: state.session_id, rating: r }) }).catch(()=>{});
        csatEl.innerHTML = `<div class="gcw-bubble gcw-bubble-bot" style="text-align:center">Спасибо за оценку! ${r >= 4 ? '😊' : '🙏'}</div>`;
        setTimeout(() => {
          panel.classList.add('gcw-hidden');
          sidebar.classList.add('gcw-hidden');
          launcher.setAttribute('aria-expanded', 'false');
          stopPolling();
        }, 1500);
      });
    });
    msgs.appendChild(csatEl);
    scrollToBottom(true);
    return;
  }
  panel.classList.add('gcw-hidden');
  sidebar.classList.add('gcw-hidden');
  launcher.setAttribute('aria-expanded', 'false');
  stopPolling();
};

// Esc закрывает
document.addEventListener('keydown', e => {
  if (e.key === 'Escape' && !panel.classList.contains('gcw-hidden')) {
    // Сначала закрываем модалки, только потом весь виджет
    if (!mbd.classList.contains('gcw-hidden')) { closeM(); return; }
    if (!cbd.classList.contains('gcw-hidden')) { closeCb(); return; }
    panel.classList.add('gcw-hidden');
    panel.classList.remove('gcw-open');
    sidebar.classList.add('gcw-hidden');
    launcher.setAttribute('aria-expanded', 'false');
    stopPolling();
  }
});

// Enter отправляет
// Enter отправка отключена — только кнопка Отправить (listener уже назначен выше через addEventListener)

// ═══ DRAG (только десктоп) ═══
let drag = false, ddx = 0, ddy = 0;
header.addEventListener('pointerdown', e => {
  if (e.target.closest('a,button,.gcw-rh')) return;
  header.setPointerCapture(e.pointerId);
  drag = true; ddx = e.clientX; ddy = e.clientY;
  panel.style.userSelect = 'none';
  const r = panel.getBoundingClientRect();
  panel.style.right = 'auto'; panel.style.bottom = 'auto';
  panel.style.left = r.left + 'px'; panel.style.top = r.top + 'px';
});
document.addEventListener('pointermove', e => {
  if (!drag) return;
  const dx = e.clientX - ddx, dy = e.clientY - ddy;
  ddx = e.clientX; ddy = e.clientY;
  const r = panel.getBoundingClientRect();
  const nx = Math.max(0, Math.min(window.innerWidth - r.width, r.left + dx));
  const ny = Math.max(0, Math.min(window.innerHeight - r.height, r.top + dy));
  panel.style.left = nx + 'px'; panel.style.top = ny + 'px';
  // Двигаем sidebar вместе с панелью
  updateSidebarPos();
});
document.addEventListener('pointerup', () => { drag = false; panel.style.userSelect = ''; });

// ═══ RESIZE (только десктоп) ═══
panel.querySelectorAll('.gcw-rh').forEach(h => {
  const dir = h.className.replace('gcw-rh gcw-rh-', '');
  let active = false, sx, sy, sw, sh, sl, st;
  h.addEventListener('pointerdown', e => {
    e.preventDefault(); e.stopPropagation();
    h.setPointerCapture(e.pointerId);
    active = true; sx = e.clientX; sy = e.clientY;
    const r = panel.getBoundingClientRect();
    sw = r.width; sh = r.height; sl = r.left; st = r.top;
    panel.style.right = 'auto'; panel.style.bottom = 'auto';
    panel.style.left = sl + 'px'; panel.style.top = st + 'px';
    panel.style.userSelect = 'none';
  });
  document.addEventListener('pointermove', e => {
    if (!active) return;
    const dx = e.clientX - sx, dy = e.clientY - sy;
    const minW = 200, minH = 250;
    const maxW = window.innerWidth - 20;
    const maxH = window.innerHeight - 20;
    let nw = sw, nh = sh, nl = sl, nt = st;
    if (dir.includes('e')) nw = Math.min(maxW, Math.max(minW, sw + dx));
    if (dir.includes('s')) nh = Math.min(maxH, Math.max(minH, sh + dy));
    if (dir.includes('w')) { nw = Math.min(maxW, Math.max(minW, sw - dx)); nl = Math.max(0, sl + (sw - nw)); }
    if (dir.includes('n')) { nh = Math.min(maxH, Math.max(minH, sh - dy)); nt = Math.max(0, st + (sh - nh)); }
    panel.style.width = nw + 'px'; panel.style.height = nh + 'px';
    panel.style.left = nl + 'px'; panel.style.top = nt + 'px';
  });
  document.addEventListener('pointerup', () => { active = false; panel.style.userSelect = ''; updateSidebarPos(); });
});


// ═══ UTM TRACKING ═══
const _utmParams = {};
try {
  const _up = new URLSearchParams(window.location.search);
  ['utm_source','utm_medium','utm_campaign'].forEach(k => { if (_up.get(k)) _utmParams[k] = _up.get(k); });
} catch(e) {}

// ═══ АНАЛИТИКА ═══
const trackEvent = (event) => fetch(`${backend}/analytics/event`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ event, session_id: state.session_id, source: widgetSource }) }).catch(() => {});
launcher.addEventListener('click', () => trackEvent('widget_open'));

// ═══ ИНИЦИАЛИЗАЦИЯ ═══
renderMsgs();

// ═══ PUBLIC SDK ═══
window.SmartWidget = {
  open: function() {
    if (panel.classList.contains('gcw-hidden')) launcher.click();
  },
  close: function() {
    if (!panel.classList.contains('gcw-hidden')) closeBtn.click();
  },
  identify: function(userData) {
    if (!userData || !state.session_id) return;
    fetch(backend + '/api/identify', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({ session_id: state.session_id, ...userData })
    }).catch(() => {});
    if (userData.name)  state.context = state.context || {};
    if (userData.name)  state.context.name  = userData.name;
    if (userData.email) state.context.email = userData.email;
    if (userData.phone) state.context.phone = userData.phone;
    saveSt(state);
  }
};

// ═══ WEB PUSH ═══
if (false && 'Notification' in window && 'serviceWorker' in navigator) {
  Notification.requestPermission().then(perm => {
    if (perm === 'granted') {
      navigator.serviceWorker.ready.then(sw => {
        sw.pushManager.getSubscription().then(sub => {
          if (sub) {
            fetch(backend + '/api/push-subscribe', {
              method: 'POST', headers: {'Content-Type':'application/json'},
              body: JSON.stringify({ session_id: state.session_id, endpoint: sub.endpoint })
            }).catch(() => {});
          }
        });
      }).catch(() => {});
    }
  }).catch(() => {});
}

// ═══ SMART TRIGGERS ═══
// Scroll trigger: open widget when user scrolls >50%
let _scrollTriggered = false;
window.addEventListener('scroll', () => {
  if (_scrollTriggered) return;
  const scrolled = window.scrollY / (document.body.scrollHeight - window.innerHeight || 1);
  if (scrolled > 0.5 && panel.classList.contains('gcw-hidden')) {
    _scrollTriggered = true;
    setTimeout(() => {
      if (panel.classList.contains('gcw-hidden')) launcher.click();
    }, 3000);
  }
}, { passive: true });

// Exit intent: mouse leaves viewport to top
let _exitTriggered = false;
document.addEventListener('mousemove', e => {
  if (_exitTriggered) return;
  if (e.clientY < 20 && panel.classList.contains('gcw-hidden')) {
    _exitTriggered = true;
    launcher.click();
  }
});

console.log('[SW] v8 инициализирован');

})();
