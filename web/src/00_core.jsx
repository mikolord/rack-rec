const { useState, useEffect, useRef, useCallback, useMemo } = React;

function lsGet(k, d) { try { const v = localStorage.getItem(k); return v === null ? d : v; } catch (e) { return d; } }
function lsSet(k, v) { try { localStorage.setItem(k, v); } catch (e) {} }

// The installed app (PWA) caches the files on its own: a service worker keeps them in step with the version,
// so a new build never mixes an old script with a new stylesheet. A new version reloads the page once.
if ('serviceWorker' in navigator) {
  const worker = navigator.serviceWorker;
  if (worker.controller) {
    worker.addEventListener('controllerchange', () => location.reload(), { once: true });
  }
  worker.register('/sw.js').catch(() => {});
}

// Keep the browser's install opportunity until the user chooses the install action.
let rrInstallEvent = null;
addEventListener('beforeinstallprompt', event => { event.preventDefault(); rrInstallEvent = event; dispatchEvent(new Event('rr-install-ready')); });
addEventListener('appinstalled', () => { rrInstallEvent = null; dispatchEvent(new Event('rr-install-ready')); });

// iOS in the installed app ignores "user-scalable=no": the page can stay zoomed, and then a tap
// lands on a different button than the one under the finger. We take the pinch away and undo a zoom.
if (document.addEventListener && (matchMedia('(pointer: coarse)').matches || (matchMedia('(display-mode: standalone)').matches || navigator.standalone))) {
  document.addEventListener('gesturestart', e => e.preventDefault(), { passive: false });
  document.addEventListener('gesturechange', e => e.preventDefault(), { passive: false });
}
const unzoom = () => {
  const vv = window.visualViewport;
  if (!vv || vv.scale <= 1.02) return;
  const m = document.querySelector('meta[name=viewport]');
  if (!m) return;
  const was = m.content;
  m.content = 'width=device-width, initial-scale=1';
  try { vv.offsetLeft = 0; vv.offsetTop = 0; } catch (e) {}
  setTimeout(() => { m.content = was; }, 250);
};
addEventListener('resize', unzoom);
addEventListener('orientationchange', unzoom);
if (window.visualViewport) window.visualViewport.addEventListener('resize', unzoom);

// Sometimes a tap is delivered to another element than the one under the finger (iOS, when the page is
// scrolled or the header has a blur). The tap is sent to the element under the finger, and the mismatch
// is written to the server log: the next time it happens, the journal shows which button was pressed.
if (window.PointerEvent) {
  let down = null, redirect = null, lastMiss = '';
  const name = x => ((x.getAttribute && (x.getAttribute('aria-label') || x.getAttribute('title'))) || x.textContent || x.className || '').trim().replace(/\s+/g, ' ').slice(0, 40);
  addEventListener('pointerdown', e => { down = { x: e.clientX, y: e.clientY }; }, true);
  addEventListener('pointerup', e => {
    try {
      const moved = down ? Math.hypot(e.clientX - down.x, e.clientY - down.y) : 0;
      down = null;
      if (moved > 12) return;                                   // it was a scroll or a drag, not a tap
      const tgt = e.target;
      if (!tgt || !tgt.closest) return;
      const el = document.elementFromPoint(e.clientX, e.clientY);
      if (!el || el === tgt || el.contains(tgt) || tgt.contains(el)) return;
      // Never replay security actions or send sign-in, invitation or recovery details to diagnostics.
      const sensitive = '.auth, .vi-id-panel, .vi-config, [data-private], input, textarea';
      if (tgt.closest(sensitive) || el.closest(sensitive) || /^#(?:identity|invite)=/.test(location.hash)) return;
      const btn = el.closest('button,a,[role="button"],summary,input,select,textarea,label');
      if (!btn) return;
      redirect = btn;
      const msg = 'Тап мимо: «' + name(tgt) + '» → «' + name(el) + '»';
      if (msg !== lastMiss) {
        lastMiss = msg;
        const vv = window.visualViewport;
        fetch('/api/clientlog', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ msg: msg, x: Math.round(e.clientX), y: Math.round(e.clientY), scrollY: Math.round(scrollY),
            scale: vv ? Math.round(vv.scale * 100) / 100 : 0, where: location.hash || location.pathname }) }).catch(() => {});
      }
    } catch (x) {}
  }, true);
  // the click the browser sends to the wrong element is swallowed; the right one gets it
  addEventListener('click', e => {
    if (!redirect) return;
    const b = redirect; redirect = null;
    e.stopPropagation(); e.preventDefault();
    try { b.click(); } catch (x) {}
  }, true);
}

// Check on each state refresh as an update can restart the server while the app stays open.
function syncBuildVersion(version) {
  if (!version || !window.RR_BUILD) return;
  try {
    if (version === window.RR_BUILD) {
      sessionStorage.removeItem('rr_verfix');
    } else if (sessionStorage.getItem('rr_verfix') !== version) {
      sessionStorage.setItem('rr_verfix', version);
      location.reload();
    }
  } catch (e) {}
}

async function api(method, path, body, opts) {
  const headers = body ? { 'Content-Type': 'application/json' } : {};
  if (opts && opts.confirm) headers['X-RR-Confirm'] = opts.confirm;
  const r = await fetch('/api/' + path, {
    method, credentials: 'same-origin', signal: opts && opts.signal,
    headers: Object.keys(headers).length ? headers : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  let data = {};
  try { data = await r.json(); } catch (e) {}
  if (!r.ok) { const e = new Error(data.error || ('Ошибка ' + r.status)); e.status = r.status; e.needPassword = !!data.needPassword; throw e; }
  return data;
}

// A dangerous action may ask for the password once more (dual authentication).
// The client asks for it and repeats the request with the password in the header.
async function apiConfirm(method, path, body, what) {
  try {
    return await api(method, path, body);
  } catch (e) {
    if (!e.needPassword) throw e;
    const pw = await askSecret('Подтверди действие', what || 'Введите пароль администратора');
    if (!pw) throw e;
    return api(method, path, body, { confirm: pw });
  }
}

// toasts
const toastBus = new Set();
function toast(text, bad) { toastBus.forEach(f => f({ id: Math.random(), text, bad })); }
function Toasts() {
  const [list, setList] = useState([]);
  useEffect(() => {
    const f = t => { setList(l => [...l, t]); setTimeout(() => setList(l => l.filter(x => x.id !== t.id)), 3500); };
    toastBus.add(f); return () => toastBus.delete(f);
  }, []);
  return <div className="toasts">{list.map(t => <div key={t.id} className={'toast' + (t.bad ? ' bad' : '')}>{t.text}</div>)}</div>;
}

const ICONS = {
  plus: 'M12 5v14M5 12h14',
  trash: 'M3 6h18M9 6V3h6v3M5 6l1 14a1 1 0 0 0 1 1h10a1 1 0 0 0 1-1l1-14M10 10v7M14 10v7',
  search: 'M11 19a8 8 0 1 0 0-16 8 8 0 0 0 0 16zM21 21l-4.3-4.3',
  grid: 'M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z',
  play: 'M8 5v14l11-7z',
  pause: 'M8 5v14M16 5v14',
  download: 'M12 4v11M7 10l5 5 5-5M5 20h14',
  bell: 'M6 16V11a6 6 0 0 1 12 0v5l2 2H4zM10 20a2 2 0 0 0 4 0',
  film: 'M4 5h16v14H4zM8 5v14M16 5v14M4 9h4M4 15h4M16 9h4M16 15h4',
  edit: 'M4 20h4L19 9l-4-4L4 16zM14 6l4 4',
  power: 'M12 3v9M6.3 6.3a8 8 0 1 0 11.4 0',
  refresh: 'M20 11a8 8 0 0 0-14.9-4M4 4v4h4M4 13a8 8 0 0 0 14.9 4M20 20v-4h-4',
  key: 'M14 10a4 4 0 1 0-1.2 2.8L20 20M17 17l2-2',
  close: 'M6 6l12 12M18 6L6 18',
  camera: 'M3 8a2 2 0 0 1 2-2h2l1.5-2h7L17 6h2a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM12 16a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7z',
  sun: 'M12 4V2M12 22v-2M4 12H2M22 12h-2M5.6 5.6 4.2 4.2M19.8 19.8l-1.4-1.4M5.6 18.4l-1.4 1.4M19.8 4.2l-1.4 1.4M12 17a5 5 0 1 0 0-10 5 5 0 0 0 0 10z',
  moon: 'M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z',
  logout: 'M15 4h3a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-3M10 16l-4-4 4-4M6 12h10',
  full: 'M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5',
  gear: 'M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z',
  net: 'M2 9a15 15 0 0 1 20 0M5.5 12.5a10 10 0 0 1 13 0M9 16a5 5 0 0 1 6 0M12 19.5h.01',
  disk: 'M4 6c0-1.7 3.6-3 8-3s8 1.3 8 3-3.6 3-8 3-8-1.3-8-3zM4 6v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3',
  lock: 'M6 11h12v9H6zM8.5 11V8a3.5 3.5 0 0 1 7 0v3',
  share: 'M12 3v12M8 7l4-4 4 4M6 12H5v8h14v-8h-1',
  up: 'M12 20V8M6 13l6-6 6 6M5 4h14',
  spark: 'M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8zM19 16l.8 2.2L22 19l-2.2.8L19 22l-.8-2.2L16 19l2.2-.8z',
  info: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 11v5M12 8h.01',
  chev: 'M9 6l6 6-6 6',
  back: 'M15 6l-6 6 6 6',
  user: 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21a8 8 0 0 1 16 0',
  clock: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 7.5V12l3 2',
  shield: 'M12 3l7 3v5c0 4.5-3 8.5-7 10-4-1.5-7-5.5-7-10V6z',
  shieldok: 'M12 3l7 3v5c0 4.5-3 8.5-7 10-4-1.5-7-5.5-7-10V6zM8.8 12l2.2 2.2 4.2-4.4',
  bulb: 'M9 18h6M10 21h4M12 3a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2.1h5c0-.9.4-1.6 1-2.1A6 6 0 0 0 12 3z',
  more: 'M4.5 12a1.5 1.5 0 1 0 3 0 1.5 1.5 0 1 0-3 0M10.5 12a1.5 1.5 0 1 0 3 0 1.5 1.5 0 1 0-3 0M16.5 12a1.5 1.5 0 1 0 3 0 1.5 1.5 0 1 0-3 0',
  grip: 'M5 8h14M5 12h14M5 16h14',
  link: 'M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1',
  range: 'M4 7V4h3M20 7V4h-3M4 17v3h3M20 17v3h-3M8 12h8',
  list: 'M9 6h11M9 12h11M9 18h11M4.5 6h.01M4.5 12h.01M4.5 18h.01',
  up2: 'M6 15l6-6 6 6',
  down2: 'M6 9l6 6 6-6',
  feed: 'M4 4h16v11H4zM4 19h16',
  zone: 'M5 7l7-3 7 5-2 10H7z',
  home: 'M3 11l9-7 9 7v9h-6v-6H9v6H3z',
  rew: 'M4.5 12a7.5 7.5 0 1 0 2.2-5.3M4.5 4v4h4',
  fwd: 'M19.5 12a7.5 7.5 0 1 1-2.2-5.3M19.5 4v4h-4',
  joy: 'M12 3v4M12 17v4M3 12h4M17 12h4M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z',
  photos: 'M4 6h12v12H4zM8 3h12v12M4 15l4-4 4 4 2-2 2 2',
  cal: 'M4 6.5A1.5 1.5 0 0 1 5.5 5h13A1.5 1.5 0 0 1 20 6.5v12a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 18.5zM4 10h16M8.5 3v4M15.5 3v4',
  off: 'M3 3l18 18M10.6 6.1A8 8 0 0 1 20 14M6.3 6.4A8 8 0 0 0 4 14M8 12a4 4 0 0 1 2-3.4',
  nvr: 'M3 9.5 5.5 7h13L21 9.5V15a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1zM3 9.5h18M6.5 12.5h.01M9.5 12.5h.01M14 12.5h4M6 16v1.5M18 16v1.5',
  vol: 'M4 9.5h3.5L12 5v14l-4.5-4.5H4zM15.5 9a4 4 0 0 1 0 6M18 6.5a7.5 7.5 0 0 1 0 11',
  mute: 'M4 9.5h3.5L12 5v14l-4.5-4.5H4zM16 9.5l5 5M21 9.5l-5 5',
  star: 'M12 3.5l2.6 5.4 5.9.8-4.3 4.1 1 5.9-5.2-2.8-5.2 2.8 1-5.9-4.3-4.1 5.9-.8z',
  one: 'M4 6h16v12H4z',
  check: 'M5 12.5l4.5 4.5L19 7.5',
  minus: 'M5 12h14',
  stopv: 'M3 5h18v12H3zM9 21h6M9.5 8.5l5 5M14.5 8.5l-5 5',
  prev: 'M3 5h18v12H3zM9 21h6M10 8.5v5l4.5-2.5z',
};
// what this user may do with the camera: 'view' | 'archive' | 'manage'.
// The server sends the rights with every camera; without them (no camera chosen) nothing is hidden.
const canRight = (cam, right) => !cam || !Array.isArray(cam.rights) || cam.rights.indexOf(right) >= 0;

function Icon({ n }) {
  return <svg className="ic" viewBox="0 0 24 24"><path d={ICONS[n] || ''} /></svg>;
}

function useTheme() {
  const [mode, setMode] = useState(lsGet('rr_theme', 'auto'));
  useEffect(() => {
    const apply = () => {
      const eff = mode === 'auto' ? (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light') : mode;
      document.documentElement.setAttribute('data-theme', eff);
    };
    apply(); lsSet('rr_theme', mode);
    const mq = matchMedia('(prefers-color-scheme: dark)'); mq.addEventListener && mq.addEventListener('change', apply);
    return () => mq.removeEventListener && mq.removeEventListener('change', apply);
  }, [mode]);
  const eff = mode === 'auto' ? (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light') : mode;
  return [eff, () => setMode(eff === 'dark' ? 'light' : 'dark'), mode, setMode];
}

function fmtBytes(n) {
  if (n == null) return '—';
  const u = ['Б', 'КБ', 'МБ', 'ГБ', 'ТБ']; let i = 0;
  while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
  return (n >= 100 || i === 0 ? Math.round(n) : n.toFixed(1)) + ' ' + u[i];
}

// ---- extension points: files web/src/85_*.jsx push components here, the core renders them (each inside a guard)
// EXT.tabs:     { id, label, icon, Comp }  — Comp({ s, reload })                  a tab before «Настройки»
// EXT.settings: Comp({ s, reload })                                                a panel in Settings
// EXT.camera:   Comp({ cam, reload })                                              a section in the camera window (existing camera)
// EXT.viewer:   Comp({ cam })                                                      something over the live view (buttons in the top bar area)
// EXT.archive:  Comp({ s, cam, cid, day, data, cur, clip, play })                  below the archive player
const EXT = { tabs: [], settings: [], camera: [], viewer: [], archive: [] };
window.RR_EXT = EXT;

class ExtGuard extends React.Component {
  constructor(p) { super(p); this.state = { err: null }; }
  static getDerivedStateFromError(err) { return { err }; }
  componentDidCatch(err) { console.error('extension failed', err); }
  render() { return this.state.err ? <div className="note bad">Эта часть сломалась: {String(this.state.err.message || this.state.err).slice(0, 120)}</div> : this.props.children; }
}
function ExtList({ list, section, ...props }) {
  // an EXT.settings panel may say where it lives: MyPanel.section = 'net'|'disk'|'privacy'|'share'|'notify'|'update'|'ai'|'about' (default 'about')
  const shown = section ? list.filter(C => (C.section || 'about') === section) : list;
  return <>{shown.map((C, i) => <ExtGuard key={i}><C {...props} /></ExtGuard>)}</>;
}
// extension styles: extCss('timelapse', '.tl-x { … }') — added once, so 85_*.jsx files never need to touch styles.css
function extCss(id, css) { if (document.getElementById('x-css-' + id)) return; const el = document.createElement('style'); el.id = 'x-css-' + id; el.textContent = css; document.head.appendChild(el); }
