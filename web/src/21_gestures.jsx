// Pinch zoom on the picture; PTZ movement remains available from the toolbar.
function CameraGesture({ cam, ptz, onZoom, onPan, demo, onTap }) {
  const root = useRef(null), points = useRef(new Map()), pinch = useRef(null);
  const pan = useRef({ x: 0, y: 0 }), displayZoom = useRef(1), frame = useRef(null);
  const optical = useRef(null), digital = useRef(1), inflight = useRef(false), pending = useRef(null);
  const [label, setLabel] = useState(''), [hint, setHint] = useState(true);
  const timer = useRef(null), alive = useRef(true), suppress = useRef(false), one = useRef(null);
  const capable = !!(ptz && ptz.zoom_range && (demo || canRight(cam, 'manage')));
  useEffect(() => {
    alive.current = true; optical.current = null; digital.current = 1; displayZoom.current = 1; pan.current = { x: 0, y: 0 }; onZoom(1); if (onPan) onPan(pan.current);
    if (capable) {
      if (demo) optical.current = 0;
      else api('POST', 'cameras/' + cam.id + '/ptz', { op: 'zoom_status' })
        .then(r => { if (alive.current && r.ok && Number.isFinite(r.position)) optical.current = clampN(r.position, 0, 1); }).catch(() => {});
    }
    const t = setTimeout(() => setHint(false), 6000);
    return () => { alive.current = false; clearTimeout(t); clearTimeout(timer.current); if (frame.current !== null) cancelAnimationFrame(frame.current); frame.current = null; };
  }, [cam.id, capable]);
  const send = () => {
    if (inflight.current || pending.current === null || !alive.current) return;
    const position = pending.current; pending.current = null;
    if (demo) return;
    inflight.current = true;
    api('POST', 'cameras/' + cam.id + '/ptz', { op: 'zoom_absolute', position })
      .then(r => { if (!r.ok && alive.current) { pending.current = null; optical.current = null; toast(r.error || 'Оптический зум недоступен', true); } })
      .catch(() => { pending.current = null; optical.current = null; if (alive.current) toast('Оптический зум недоступен', true); })
      .finally(() => { inflight.current = false; if (alive.current) send(); });
  };
  const show = text => { setLabel(text); clearTimeout(timer.current); timer.current = setTimeout(() => setLabel(''), 1800); };
  // A single visual update per display frame, even when touch events arrive faster.
  const publish = () => {
    if (frame.current !== null) return;
    frame.current = requestAnimationFrame(() => {
      frame.current = null;
      if (!alive.current) return;
      onZoom(displayZoom.current);
      if (onPan) onPan(pan.current);
    });
  };
  const setPan = (x, y, z) => {
    const r = root.current.getBoundingClientRect();
    pan.current = { x: clampN(x, -r.width * (z - 1) / 2, r.width * (z - 1) / 2), y: clampN(y, -r.height * (z - 1) / 2, r.height * (z - 1) / 2) };
    publish();
  };
  // The wheel only magnifies the local image. It never sends PTZ commands to a real camera.
  useEffect(() => {
    const target = root.current;
    if (!target || demo) return;
    const wheel = e => {
      if (!matchMedia('(pointer: fine)').matches || e.ctrlKey || e.metaKey || e.altKey || !e.deltaY || points.current.size) return;
      const prev = digital.current;
      if (prev === 1 && e.deltaY > 0) return;
      e.preventDefault(); e.stopPropagation();
      const delta = e.deltaY * (e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? 300 : 1);
      const next = clampN(prev * Math.pow(2, clampN(-delta / 420, -.7, .7)), 1, 4);
      const rect = target.getBoundingClientRect();
      const x = e.clientX - rect.left - rect.width / 2, y = e.clientY - rect.top - rect.height / 2;
      digital.current = displayZoom.current = next;
      setPan(x + (pan.current.x - x) * next / prev, y + (pan.current.y - y) * next / prev, next);
      setHint(false); show('Цифровой ' + next.toFixed(1) + '×');
    };
    target.addEventListener('wheel', wheel, { passive: false });
    return () => target.removeEventListener('wheel', wheel);
  }, [cam.id, demo]);
  const down = e => {
    if (e.button > 0 || e.target.closest('button')) return;
    points.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (points.current.size === 1) one.current = { x: e.clientX, y: e.clientY, lastY: e.clientY, scroll: false, panX: pan.current.x, panY: pan.current.y, panning: false };
    if (points.current.size === 2) {
      const [a, b] = [...points.current.values()];
      const rect = root.current.getBoundingClientRect();
      pinch.current = { distance: Math.max(1, Math.hypot(a.x - b.x, a.y - b.y)), optical: optical.current, digital: digital.current, x: (a.x + b.x) / 2 - rect.left - rect.width / 2, y: (a.y + b.y) / 2 - rect.top - rect.height / 2, panX: pan.current.x, panY: pan.current.y };
      suppress.current = true; setHint(false); one.current = null;
      try { for (const id of points.current.keys()) e.currentTarget.setPointerCapture(id); } catch (_) {}
      e.stopPropagation(); e.preventDefault();
    }
  };
  const move = e => {
    if (!points.current.has(e.pointerId)) return;
    points.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (pinch.current && points.current.size >= 2) {
      e.preventDefault(); e.stopPropagation();
      const [a, b] = [...points.current.values()], g = pinch.current;
      const ratio = Math.hypot(a.x - b.x, a.y - b.y) / g.distance;
      // A full optical range takes a doubling of finger distance; digital starts at its upper limit.
      const amount = Math.log2(Math.max(.1, ratio));
      let d;
      if (g.optical !== null) {
        const total = g.optical + Math.log2(g.digital) + amount;
        const o = clampN(total, 0, 1); d = Math.pow(2, clampN(total - 1, 0, 2));
        if (Math.abs(o - optical.current) > .015) { optical.current = o; pending.current = o; send(); }
        show(d > 1.01 ? 'Цифровой ' + d.toFixed(1) + '×' : 'Оптический ' + Math.round(o * 100) + '%');
      } else { d = clampN(g.digital * ratio, 1, 4); show('Цифровой ' + d.toFixed(1) + '×'); }
      digital.current = d; displayZoom.current = demo && optical.current !== null ? (1 + optical.current * 3) * d : d; const scale = d / g.digital;
      setPan(g.x + (g.panX - g.x) * scale, g.y + (g.panY - g.y) * scale, d);
      return;
    }
    const g = one.current; if (!g) return;
    const dx = e.clientX - g.x, dy = e.clientY - g.y;
    if (digital.current > 1.01 && (g.panning || Math.hypot(dx, dy) > 5)) {
      g.panning = true; suppress.current = true; e.preventDefault(); e.stopPropagation();
      try { e.currentTarget.setPointerCapture(e.pointerId); } catch (_) {}
      setPan(g.panX + dx, g.panY + dy, digital.current); return;
    }
    if (g.scroll || (Math.abs(dy) > 12 && Math.abs(dy) > Math.abs(dx))) {
      g.scroll = true; e.preventDefault(); e.stopPropagation();
      const full = root.current.closest('.nvr-full'), list = full && full.querySelector('.nvr-list');
      if (list) list.scrollTop -= e.clientY - g.lastY; else window.scrollBy(0, -(e.clientY - g.lastY));
      g.lastY = e.clientY;
    }
  };
  const end = e => {
    points.current.delete(e.pointerId);
    if (pinch.current) { e.preventDefault(); e.stopPropagation(); if (points.current.size < 2) pinch.current = null; one.current = null; return; }
    const g = one.current; one.current = null;
    if (!g) return;
    if (g.panning || g.scroll) { e.preventDefault(); e.stopPropagation(); return; }
    const dx = e.clientX - g.x, dy = e.clientY - g.y;
    if (Math.abs(dx) > 45 && Math.abs(dx) > Math.abs(dy)) {
      const pages = root.current.closest('.nvr-pages');
      if (pages) { pages.scrollBy({ left: dx < 0 ? pages.clientWidth : -pages.clientWidth, behavior: 'smooth' }); e.stopPropagation(); }
    }
  };
  return <div ref={root} className="cg-layer" onPointerDown={down} onPointerMove={move} onPointerUp={end} onPointerCancel={end}
    onClick={e => { if (suppress.current) { suppress.current = false; e.stopPropagation(); e.preventDefault(); } else if (onTap) { e.stopPropagation(); onTap(); } }}>
    {hint && <div className="cg-hint">{!demo && matchMedia('(pointer: fine)').matches ? 'Масштаб — колёсиком мыши' : 'Разведите два пальца для увеличения'}{ptz && ptz.ptz && ptz.pan_tilt !== false ? ' · Поворот — кнопка ниже' : ''}</div>}
    {label && <div className="cg-hint cg-zoom-label">{label}</div>}
  </div>;
}

// A temporary local-only demonstration; it does not create cameras or recordings.
function GestureDemo({ kind, onClose }) {
  const [zoom, setZoom] = useState(1), [offset, setOffset] = useState({ x: 0, y: 0 });
  const cam = { id: 'gesture-demo-' + kind, name: 'Демо', demo: true };
  return ReactDOM.createPortal(<div className="cg-demo">
    <div className="cg-demo-header"><button className="icon-btn" onClick={onClose} aria-label="Закрыть демо"><Icon n="back" /></button><b>{kind === 'ptz' ? 'Демо поворотной камеры' : 'Демо цифрового зума'}</b></div>
    <p>Тестовый экран на этом устройстве. Камеры и записи не создаются.</p>
    <div className="cg-demo-stage"><div className="cg-demo-picture" style={{ transform: `translate(${offset.x}px, ${offset.y}px) scale(${zoom})` }}><span>ДЕМО</span><i /><i /><i /></div>
      <CameraGesture cam={cam} ptz={kind === 'ptz' ? { ptz: true, zoom_range: [0, 1] } : null} demo onZoom={setZoom} onPan={setOffset} />
    </div><div className="cg-demo-help">Разведите или сведите два пальца на изображении для изменения масштаба.</div>
  </div>, document.body);
}
