// Own pickers instead of the browser's: a pop-up list (Select), a time wheel (TimeField), a calendar (DateField),
// a number stepper (Stepper), a file button (FilePick) and a text dialog instead of prompt() (askText).
// On a wide screen a picker opens as a small glass menu next to its button; on a phone — as an iOS action sheet at the bottom.
const p2 = n => String(n).padStart(2, '0');
const clampV = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
const phoneNow = () => matchMedia('(max-width: 640px)').matches;
const MONTHS = ['январь', 'февраль', 'март', 'апрель', 'май', 'июнь', 'июль', 'август', 'сентябрь', 'октябрь', 'ноябрь', 'декабрь'];
const WD = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс'];
const isoDay = d => `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())}`;
const todayIso = () => isoDay(new Date());

function Chevrons() { return <svg className="sel-chev" viewBox="0 0 24 24"><path d="M8 9.5l4-4 4 4M8 14.5l4 4 4-4" /></svg>; }
function Check() { return <svg className="pop-check" viewBox="0 0 24 24"><path d="M5 12.5l4.5 4.5L19 7.5" /></svg>; }

// The floating layer. `anchor` is a ref to the button it belongs to.
function Pop({ anchor, onClose, children, title, minWidth, foot }) {
  const ref = useRef(null), stack = useRef(null);
  useSwipeDismiss(stack, onClose, ".pop-drag, .pop-title");
  const [phone] = useState(phoneNow);
  const dismiss = useVioraDismiss(phone ? stack : ref, onClose);
  usePageLock(phone);
  const [pos, setPos] = useState(null);
  const close = useRef(onClose); close.current = onClose;
  React.useLayoutEffect(() => {
    if (phone) return;
    const place = () => {
      const el = ref.current, a = anchor.current; if (!el || !a) return;
      const r = a.getBoundingClientRect(), h = el.offsetHeight;
      const vw = innerWidth, vh = innerHeight;
      const width = Math.min(Math.max(minWidth || 0, r.width, 200, el.offsetWidth), vw - 16);
      const left = clampV(r.left, 8, vw - width - 8);
      let top = r.bottom + 6, up = false;
      if (top + h > vh - 8) { if (r.top - 6 - h >= 8) { top = r.top - 6 - h; up = true; } else top = Math.max(8, vh - 8 - h); }
      setPos({ left, top, minWidth: width, up });
    };
    place();
    const onScroll = e => { if (!ref.current || !ref.current.contains(e.target)) place(); };
    addEventListener('resize', place); addEventListener('scroll', onScroll, true);
    return () => { removeEventListener('resize', place); removeEventListener('scroll', onScroll, true); };
  }, []);
  useEffect(() => {
    const key = e => { if (e.key === 'Escape') { e.stopPropagation(); e.preventDefault(); dismiss(); } };
    const down = e => { if (ref.current && !ref.current.contains(e.target) && !(anchor.current && anchor.current.contains(e.target))) close.current(); };
    addEventListener('keydown', key, true);
    if (!phone) document.addEventListener('pointerdown', down, true);
    return () => { removeEventListener('keydown', key, true); document.removeEventListener('pointerdown', down, true); };
  }, []);
  const stop = e => e.stopPropagation();
  if (phone) return ReactDOM.createPortal(
    <div className="pop-dim" onPointerDown={e => { if (e.target === e.currentTarget) { e.preventDefault(); dismiss(); } }} onClick={stop} onMouseDown={stop}>
      <div className="pop-stack" ref={stack}>
      <div className="pop phone" ref={ref} role="dialog">
        <div className="pop-drag" aria-hidden="true"><i /></div>
        {title && <div className="pop-title">{title}</div>}
        <div className="pop-body">{children}</div>
        {foot}
      </div>
      <button type="button" className="pop-cancel" onClick={dismiss}>{foot ? 'Закрыть' : 'Отмена'}</button>
      </div>
    </div>, document.body);
  return ReactDOM.createPortal(
    <div className={'pop' + (pos && pos.up ? ' up' : '')} ref={ref} role="dialog" onClick={stop} onMouseDown={stop}
      style={pos ? { left: pos.left, top: pos.top, minWidth: pos.minWidth } : { left: 0, top: 0, visibility: 'hidden' }}>
      <div className="pop-body">{children}</div>
      {foot}
    </div>, document.body);
}

// options: [{ value, label, sub, dot: 'on'|'off'|'rec'|'', icon, disabled }] or [value, label]; { header: 'Группа' } starts a group.
function Select({ value, options, onChange, placeholder, title, className, disabled, display }) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState('');
  const [act, setAct] = useState(-1);
  const btn = useRef(null), list = useRef(null);
  const opts = options.filter(Boolean).map(o => Array.isArray(o) ? { value: o[0], label: o[1] } : o);
  const isOpt = o => !o.header && !o.sep;
  const cur = opts.find(o => isOpt(o) && String(o.value) === String(value));
  const many = opts.filter(isOpt).length > 10;
  const shown = q ? opts.filter(o => isOpt(o) && (o.label + ' ' + (o.sub || '')).toLowerCase().includes(q.toLowerCase())) : opts;
  const pickable = shown.map((o, i) => (isOpt(o) && !o.disabled ? i : -1)).filter(i => i >= 0);
  const pick = o => { setOpen(false); setQ(''); if (String(o.value) !== String(value)) onChange(o.value); };
  const openIt = () => { if (disabled) return; setQ(''); setAct(shown.indexOf(cur)); setOpen(!open); };
  useEffect(() => { if (open && list.current) { const el = list.current.querySelector('.pop-item.sel-on'); if (el) el.scrollIntoView({ block: 'center' }); } }, [open]);
  const key = e => {
    if (!open) { if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); openIt(); } return; }
    const k = pickable.indexOf(act);
    if (e.key === 'ArrowDown') { e.preventDefault(); setAct(pickable[Math.min(pickable.length - 1, k + 1)]); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setAct(pickable[Math.max(0, k - 1)]); }
    else if (e.key === 'Enter' && act >= 0 && shown[act]) { e.preventDefault(); pick(shown[act]); }
  };
  return <>
    <button type="button" ref={btn} className={'sel' + (open ? ' open' : '') + (className ? ' ' + className : '')} disabled={disabled}
      onClick={openIt} onKeyDown={key} aria-haspopup="listbox" aria-expanded={open}>
      {cur && cur.dot != null && <i className={'sel-dot ' + cur.dot} />}
      {cur && cur.icon && <Icon n={cur.icon} />}
      <span className="sel-v">{display ? display(cur) : cur ? cur.label : <em>{placeholder || 'Выбрать'}</em>}</span>
      <Chevrons />
    </button>
    {open && <Pop anchor={btn} onClose={() => setOpen(false)} title={title}>
      {many && <div className="pop-search"><Icon n="search" /><input value={q} autoFocus={!phoneNow()} placeholder="Поиск" onChange={e => { setQ(e.target.value); setAct(-1); }} onKeyDown={key} /></div>}
      <div className="pop-list" role="listbox" ref={list}>
        {shown.map((o, i) => o.sep ? <div key={'s' + i} className="pop-sep" /> : o.header
          ? <div key={'h' + i} className="pop-head">{o.header}</div>
          : <button type="button" key={String(o.value)} role="option" aria-selected={o === cur} disabled={o.disabled}
              className={'pop-item' + (o === cur ? ' sel-on' : '') + (i === act ? ' act' : '')} onMouseEnter={() => setAct(i)} onClick={() => pick(o)}>
              <span className="pop-mark">{o === cur && <Check />}</span>
              {o.dot != null && <i className={'sel-dot ' + o.dot} />}
              {o.icon && <Icon n={o.icon} />}
              <span className="pop-txt">{o.label}{o.sub && <small>{o.sub}</small>}</span>
            </button>)}
        {!shown.length && <div className="pop-empty">Ничего не найдено</div>}
      </div>
    </Pop>}
  </>;
}

// Превью камер: снимок с камеры стоит ffmpeg на NAS, поэтому берём их не больше двух за раз —
// иначе страница с семью камерами поднимает семь ffmpeg сразу и весь NAS встаёт.
const _snapQueue = [];
let _snapBusy = 0;
function _snapPump() {
  while (_snapBusy < 2 && _snapQueue.length) {
    const start = _snapQueue.shift();
    _snapBusy++;
    let released = false;
    const done = () => {
      if (released) return;
      released = true;
      _snapBusy = Math.max(0, _snapBusy - 1);
      _snapPump();
    };
    setTimeout(done, 20000);            // the slot is freed even if the picture never arrives
    try { start(done); } catch (e) { done(); }
  }
}
function queueSnapshot(start) {
  _snapQueue.push(start);
  _snapPump();
}

// A camera picture with a placeholder (the picture may be missing: camera offline, no ffmpeg)
function CamThumb({ id, prefix = '' }) {
  const [bad, setBad] = useState(false);
  const [src, setSrc] = useState(null);
  const release = useRef(null), frame = useRef(null);
  useEffect(() => {
    let alive = true, observer;
    setSrc(null); setBad(false);
    const load = () => queueSnapshot(done => {
      if (!alive) { done(); return; }
      release.current = done;
      setSrc(`/api/${prefix}cameras/${id}/snapshot.jpg`);
    });
    // Only queue remote thumbnails near the viewport. An off-screen browser
    // lazy request must not occupy either of the two active recorder slots.
    if (prefix && frame.current && typeof IntersectionObserver !== 'undefined') {
      observer = new IntersectionObserver(items => {
        if (alive && items.some(item => item.isIntersecting)) {
          observer.disconnect(); load();
        }
      }, { rootMargin: '250px 0px' });
      observer.observe(frame.current);
    } else load();
    return () => {
      alive = false; observer?.disconnect();
      if (release.current) { release.current(); release.current = null; }
    };
  }, [id, prefix]);
  const finish = () => { if (release.current) { const d = release.current; release.current = null; d(); } };
  return <span className="cthumb" ref={frame}><Icon n="camera" />{src && !bad && <img src={src} alt="" loading={prefix ? "eager" : "lazy"}
    onLoad={finish} onError={() => { setBad(true); finish(); }} />}</span>;
}

// A «⋯» (or any icon) button with a menu of actions: items [{icon, label, sub, onClick, disabled, danger, on}] or {sep:true} / {header}.
function MenuButton({ items, title, icon = 'more', className, label, ariaLabel }) {
  const [open, setOpen] = useState(false);
  const btn = useRef(null);
  return <>
    <button type="button" ref={btn} className={className || 'icon-btn'} onClick={() => setOpen(!open)} aria-haspopup="menu" aria-label={ariaLabel || title || 'Ещё'} title={title}>
      <Icon n={icon} />{label && <span>{label}</span>}
    </button>
    {open && <Pop anchor={btn} onClose={() => setOpen(false)} title={title}>
      <div className="pop-list" role="menu">{items.filter(Boolean).map((it, i) => it.sep ? <div key={i} className="pop-sep" /> : it.header ? <div key={i} className="pop-head">{it.header}</div> :
        <button key={i} type="button" role="menuitem" disabled={it.disabled} className={'pop-item' + (it.danger ? ' danger' : '') + (it.on ? ' sel-on' : '')}
          onClick={() => { if (!it.keep) setOpen(false); it.onClick && it.onClick(); }}>
          <span className="pop-mark">{it.on && <Check />}</span>
          {it.icon && <Icon n={it.icon} />}
          <span className="pop-txt">{it.label}{it.sub && <small>{it.sub}</small>}</span>
        </button>)}</div>
    </Pop>}
  </>;
}

// Several cameras at once: value null = all (also future ones), or a list of ids. The menu stays open while ticking.
function CamsPicker({ cams, value, onChange, allLabel, title }) {
  const [open, setOpen] = useState(false);
  const btn = useRef(null);
  const all = value == null, sel = value || [];
  const names = sel.map(id => (cams.find(c => c.id === id) || {}).name).filter(Boolean);
  const text = all ? (allLabel || 'Все камеры') : !names.length ? 'Ни одной камеры' : names.length <= 2 ? names.join(', ') : names.length + ' ' + camWord(names.length) + ': ' + names.slice(0, 2).join(', ') + '…';
  const flip = id => onChange(sel.includes(id) ? sel.filter(x => x !== id) : [...sel, id]);
  return <>
    <button type="button" ref={btn} className={'sel' + (open ? ' open' : '')} onClick={() => setOpen(!open)} aria-haspopup="listbox" aria-expanded={open}>
      <Icon n="camera" /><span className="sel-v">{text}</span><Chevrons />
    </button>
    {open && <Pop anchor={btn} onClose={() => setOpen(false)} title={title || 'Камеры'}
      foot={<div className="pop-foot"><button type="button" className="btn sm primary" onClick={() => setOpen(false)}>Готово</button></div>}>
      <div className="pop-list" role="listbox" aria-multiselectable="true">
        <button type="button" role="option" aria-selected={all} className={'pop-item' + (all ? ' sel-on' : '')} onClick={() => onChange(all ? cams.map(c => c.id) : null)}>
          <span className="pop-mark">{all && <Check />}</span><span className="pop-txt">{allLabel || 'Все камеры'}<small>и те, что подключишь потом</small></span>
        </button>
        <div className="pop-sep" />
        {cams.map(c => { const on = all || sel.includes(c.id); return (
          <button type="button" key={c.id} role="option" aria-selected={on} className={'pop-item' + (all ? ' muted' : '')} onClick={() => all ? onChange(cams.filter(x => x.id !== c.id).map(x => x.id)) : flip(c.id)}>
            <span className="pop-mark">{on && <Check />}</span><i className={'sel-dot ' + (c.online === false ? 'off' : c.enabled ? 'on' : 'idle')} /><span className="pop-txt">{c.name}</span>
          </button>); })}
      </div>
    </Pop>}
  </>;
}
function camWord(n) { n = n % 100; const k = n % 10; return n > 10 && n < 20 ? 'камер' : k === 1 ? 'камера' : k > 1 && k < 5 ? 'камеры' : 'камер'; }

// One scrolling column of the time wheel. The row in the middle band is the value.
const WH = 36;
// The list is drawn three times and quietly re-centred on the middle copy, so it turns round like the iOS wheel (23 → 00).
function Wheel({ items, value, onChange, fmt }) {
  const ref = useRef(null), timer = useRef(0), lock = useRef(false);
  const n = items.length, rows = [...items, ...items, ...items];
  const idx = n + Math.max(0, items.indexOf(value));
  const [live, setLive] = useState(idx);
  const jump = i => { const el = ref.current; if (!el) return; lock.current = true; el.scrollTop = i * WH; setLive(i); requestAnimationFrame(() => { lock.current = false; }); };
  React.useLayoutEffect(() => { jump(idx); }, [idx]);
  const onScroll = () => {
    const el = ref.current; if (!el || lock.current) return;
    const i = clampV(Math.round(el.scrollTop / WH), 0, rows.length - 1);
    setLive(i);
    clearTimeout(timer.current);
    timer.current = setTimeout(() => {
      const v = rows[i];
      if (i < n || i >= 2 * n) jump(n + (i % n));          // drifted into an outer copy: step back to the middle one
      if (v !== value) onChange(v);
    }, 120);
  };
  const go = i => ref.current && ref.current.scrollTo({ top: i * WH, behavior: 'smooth' });
  const key = e => {
    if (e.key === 'ArrowDown') { e.preventDefault(); go(live + 1); }
    if (e.key === 'ArrowUp') { e.preventDefault(); go(live - 1); }
  };
  return <div className="wheel" ref={ref} onScroll={onScroll} tabIndex={0} onKeyDown={key} role="listbox">
    <div className="wheel-pad" />
    {rows.map((v, i) => <div key={i} className={'wheel-i' + (i === live ? ' on' : '')} onClick={() => go(i)}>{fmt ? fmt(v) : p2(v)}</div>)}
    <div className="wheel-pad" />
  </div>;
}
const range = (n, step = 1) => Array.from({ length: Math.ceil(n / step) }, (_, i) => i * step);

// value 'HH:MM' or 'HH:MM:SS' (seconds); hours = only whole hours, value is a number 0..23 (or 24 if allow24).
function TimeField({ value, onChange, seconds, hours, title, allow24, className, minuteStep }) {
  const [open, setOpen] = useState(false);
  const btn = useRef(null);
  let h = 0, m = 0, s = 0;
  if (hours) h = +value || 0;
  else [h, m, s] = String(value || '00:00').split(':').map(x => +x || 0);
  const text = hours ? p2(h) + ':00' : p2(h) + ':' + p2(m) + (seconds ? ':' + p2(s) : '');
  const out = (H, M, S) => hours ? H : p2(H) + ':' + p2(M) + (seconds ? ':' + p2(S) : '');
  const mins = range(60, minuteStep || 1);
  const mm = mins.includes(m) ? m : mins.reduce((a, b) => Math.abs(b - m) < Math.abs(a - m) ? b : a, 0);
  return <>
    <button type="button" ref={btn} className={'sel time' + (open ? ' open' : '') + (className ? ' ' + className : '')} onClick={() => setOpen(!open)}>
      <Icon n="clock" /><span className="sel-v">{text}</span>
    </button>
    {open && <Pop anchor={btn} onClose={() => setOpen(false)} title={title || 'Время'}
      foot={<div className="pop-foot"><button type="button" className="btn sm primary" onClick={() => setOpen(false)}>Готово</button></div>}>
      <div className="tp">
        <i className="tp-band" />
        <Wheel items={range(allow24 ? 25 : 24)} value={h} onChange={v => onChange(out(v, mm, s))} />
        {!hours && <><span className="tp-sep">:</span><Wheel items={mins} value={mm} onChange={v => onChange(out(h, v, s))} /></>}
        {!hours && seconds && <><span className="tp-sep">:</span><Wheel items={range(60)} value={s} onChange={v => onChange(out(h, mm, v))} /></>}
        {hours && <span className="tp-unit">:00</span>}
      </div>
    </Pop>}
  </>;
}

function dayTitle(day, withWeekday) {
  if (!day) return 'Выбрать день';
  const d = new Date(day + 'T00:00:00'), t = new Date(); t.setHours(0, 0, 0, 0);
  const diff = Math.round((t - d) / 86400000);
  const s = d.toLocaleDateString('ru-RU', { day: 'numeric', month: 'long', ...(d.getFullYear() !== t.getFullYear() ? { year: 'numeric' } : {}) });
  if (diff === 0) return 'Сегодня, ' + s;
  if (diff === 1) return 'Вчера, ' + s;
  return withWeekday ? d.toLocaleDateString('ru-RU', { weekday: 'short' }).replace('.', '') + ', ' + s : s;
}

// A month calendar. marked = days that have something (records): a dot; onlyMarked = other days can't be picked.
function Calendar({ value, onPick, marked, onlyMarked, max }) {
  const mk = useMemo(() => new Set(marked || []), [marked]);
  const top = max || todayIso();
  const [ym, setYm] = useState(() => { const d = new Date((value || top) + 'T00:00:00'); return [d.getFullYear(), d.getMonth()]; });
  const [y, mo] = ym;
  const first = new Date(y, mo, 1), shift = (first.getDay() + 6) % 7, n = new Date(y, mo + 1, 0).getDate();
  const cells = [...Array(shift).fill(null), ...range(n).map(i => isoDay(new Date(y, mo, i + 1)))];
  const move = k => { const d = new Date(y, mo + k, 1); setYm([d.getFullYear(), d.getMonth()]); };
  const nextOff = isoDay(new Date(y, mo + 1, 1)) > top;
  const today = todayIso();
  const monthHas = !marked || cells.some(c => c && mk.has(c));
  return <div className="cal">
    <div className="cal-head">
      <b>{MONTHS[mo]} {y}</b>
      <span>
        <button type="button" className="cal-nav" onClick={() => move(-1)} aria-label="Предыдущий месяц"><Icon n="back" /></button>
        <button type="button" className="cal-nav" onClick={() => move(1)} disabled={nextOff} aria-label="Следующий месяц"><Icon n="chev" /></button>
      </span>
    </div>
    <div className="cal-grid">
      {WD.map(w => <span key={w} className="cal-wd">{w}</span>)}
      {cells.map((c, i) => c == null ? <span key={'e' + i} /> :
        <button type="button" key={c} disabled={c > top || (onlyMarked && !mk.has(c))} onClick={() => onPick(c)}
          className={'cal-d' + (c === value ? ' on' : '') + (c === today ? ' today' : '') + (marked && mk.has(c) ? ' mark' : '') + (marked && !mk.has(c) ? ' dim' : '')}>{+c.slice(8)}</button>)}
    </div>
    {marked && !monthHas && <div className="cal-note">В этом месяце записей нет</div>}
  </div>;
}

function DateField({ value, onChange, marked, onlyMarked, max, title, className }) {
  const [open, setOpen] = useState(false);
  const btn = useRef(null);
  return <>
    <button type="button" ref={btn} className={'sel date' + (open ? ' open' : '') + (className ? ' ' + className : '')} onClick={() => setOpen(!open)}>
      <Icon n="cal" /><span className="sel-v">{dayTitle(value, true)}</span><Chevrons />
    </button>
    {open && <Pop anchor={btn} onClose={() => setOpen(false)} title={title || 'День'} minWidth={300}
      foot={<div className="pop-foot">
        <button type="button" className="btn sm" disabled={onlyMarked && marked && !marked.includes(todayIso())} onClick={() => { setOpen(false); onChange(todayIso()); }}>Сегодня</button>
      </div>}>
      <Calendar value={value} marked={marked} onlyMarked={onlyMarked} max={max} onPick={d => { setOpen(false); if (d !== value) onChange(d); }} />
    </Pop>}
  </>;
}

// − 14 + with typing; holding a button repeats.
function Stepper({ value, onChange, min = 0, max = 1e9, step = 1, unit, label }) {
  const [txt, setTxt] = useState(String(value));
  const rep = useRef(null), cur = useRef(+value);
  useEffect(() => { setTxt(String(value)); cur.current = +value; }, [value]);
  const set = v => { const x = clampV(Math.round(v / step) * step, min, max); cur.current = x; setTxt(String(x)); onChange(x); };
  const hold = d => {
    set((+cur.current || 0) + d * step);
    let n = 0;
    rep.current = setTimeout(function again() { n++; set(cur.current + d * step * (n > 12 ? 5 : 1)); rep.current = setTimeout(again, 80); }, 420);
  };
  const stop = () => clearTimeout(rep.current);
  useEffect(() => stop, []);
  const commit = () => { const v = parseFloat(String(txt).replace(',', '.')); if (isNaN(v)) setTxt(String(value)); else set(v); };
  return <div className="stp" role="group" aria-label={label}>
    <button type="button" aria-label="Меньше" disabled={+value <= min} onPointerDown={e => { e.preventDefault(); hold(-1); }} onPointerUp={stop} onPointerLeave={stop} onPointerCancel={stop}
      onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); set(+value - step); } }}>−</button>
    <span className="stp-mid">
      <input className="stp-v" value={txt} inputMode="numeric" onChange={e => setTxt(e.target.value.replace(/[^\d.,-]/g, ''))} onBlur={commit}
        onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); commit(); e.target.blur(); } if (e.key === 'ArrowUp') { e.preventDefault(); set(+value + step); } if (e.key === 'ArrowDown') { e.preventDefault(); set(+value - step); } }}
        style={{ width: Math.max(2, String(txt).length) + 1.2 + 'ch' }} />
      {unit && <small>{unit}</small>}
    </span>
    <button type="button" aria-label="Больше" disabled={+value >= max} onPointerDown={e => { e.preventDefault(); hold(1); }} onPointerUp={stop} onPointerLeave={stop} onPointerCancel={stop}
      onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); set(+value + step); } }}>+</button>
  </div>;
}

// A button that opens the system file chooser; shows the chosen name.
function FilePick({ accept, onPick, label }) {
  const [name, setName] = useState('');
  const inp = useRef(null);
  return <div className="file-pick">
    <button type="button" className="btn sm" onClick={() => inp.current.click()}><Icon n="up" /> {label || 'Выбрать файл'}</button>
    <span className="file-name">{name || 'файл не выбран'}</span>
    <input ref={inp} type="file" accept={accept} hidden onChange={e => { const f = e.target.files[0]; setName(f ? f.name : ''); onPick(f || null); e.target.value = ''; }} />
  </div>;
}

// await askText('Подпись закладки', 'Закладка') → text or null. readOnly = show a value to copy.
function AskDlg({ title, value, label, hint, ok, readOnly, onDone }) {
  const [v, setV] = useState(value || '');
  const inp = useRef(null);
  useEffect(() => { setTimeout(() => { if (inp.current) { inp.current.focus(); inp.current.select(); } }, 60); }, []);
  const copy = async () => { try { await navigator.clipboard.writeText(v); toast('Скопировано'); } catch (e) { inp.current.select(); document.execCommand && document.execCommand('copy'); toast('Скопировано'); } onDone(v); };
  return <Sheet title={title} onClose={() => onDone(null)}>
    <form onSubmit={e => { e.preventDefault(); readOnly ? copy() : onDone(v.trim()); }}>
      <Field label={label || ''} hint={hint}><input ref={inp} value={v} readOnly={readOnly} onChange={e => setV(e.target.value)} autoComplete="off" /></Field>
      <div className="actions">
        <button type="button" className="btn" onClick={() => onDone(null)}>{readOnly ? 'Закрыть' : 'Отмена'}</button>
        <button className="btn primary" disabled={!readOnly && !v.trim()}>{readOnly ? 'Скопировать' : ok || 'Готово'}</button>
      </div>
    </form>
  </Sheet>;
}
function askText(title, value, opts) {
  return new Promise(res => {
    const host = document.createElement('div'); document.body.appendChild(host);
    const root = ReactDOM.createRoot(host);
    const done = v => { root.unmount(); host.remove(); res(v); };
    root.render(<AskDlg title={title} value={value} {...(opts || {})} onDone={done} />);
  });
}

// The password to confirm a dangerous action: it is never kept in the browser.
function SecretDlg({ title, hint, onDone }) {
  const [v, setV] = useState('');
  const inp = useRef(null);
  useEffect(() => { setTimeout(() => { if (inp.current) inp.current.focus(); }, 60); }, []);
  return <Sheet title={title} onClose={() => onDone(null)}>
    <form onSubmit={e => { e.preventDefault(); if (v) onDone(v); }}>
      <Field label="Пароль" hint={hint}><input ref={inp} type="password" value={v} onChange={e => setV(e.target.value)} autoComplete="current-password" /></Field>
      <div className="actions">
        <button type="button" className="btn" onClick={() => onDone(null)}>Отмена</button>
        <button className="btn primary" disabled={!v}>Подтвердить</button>
      </div>
    </form>
  </Sheet>;
}
function askSecret(title, hint) {
  return new Promise(res => {
    const host = document.createElement('div'); document.body.appendChild(host);
    const root = ReactDOM.createRoot(host);
    const done = v => { root.unmount(); host.remove(); res(v || null); };
    root.render(<SecretDlg title={title} hint={hint} onDone={done} />);
  });
}
