// On-picture PTZ and digital zoom. PTZ requests are short and never overlap.
function CameraGesture({ cam, ptz, onZoom, demo, onDemoMove }) {
  const [visible, setVisible] = useState(false);
  const [pinned, setPinned] = useState(false);
  const [zoomOpen, setZoomOpen] = useState(false);
  const [point, setPoint] = useState({ x: 50, y: 50 });
  const [knob, setKnob] = useState({ x: 0, y: 0 });
  const [zoom, setZoom] = useState(1);
  const [hint, setHint] = useState(true);
  const root = useRef(null), hold = useRef(null), gesture = useRef(null), vec = useRef({ x: 0, y: 0 });
  const active = useRef(false), inflight = useRef(false), next = useRef(null), zoomTimer = useRef(null), disposed = useRef(false), skipClick = useRef(false);
  const canPtz = !!ptz && (demo || canRight(cam, 'manage'));
  useEffect(() => {
    disposed.current = false;
    const id = setTimeout(() => setHint(false), 6000);
    return () => { disposed.current = true; active.current = false; clearTimeout(hold.current); clearTimeout(next.current); clearTimeout(zoomTimer.current); clearTimeout(id); };
  }, [cam.id]);
  useEffect(() => { onZoom(zoom); }, [zoom]);
  const pump = () => {
    if (!active.current || inflight.current || !canPtz || disposed.current) return;
    const v = vec.current;
    if (Math.hypot(v.x, v.y) < .16) return;
    inflight.current = true;
    const finish = () => { inflight.current = false; if (active.current && !disposed.current) next.current = setTimeout(pump, 30); };
    if (demo) { if (onDemoMove) onDemoMove(v); inflight.current = false; next.current = setTimeout(pump, 260); return; }
    api('POST', `cameras/${cam.id}/ptz`, { op: 'move', x: v.x * .65, y: -v.y * .65, zoom: 0, seconds: .35 })
      .then(r => { if (!r.ok) { active.current = false; toast(r.error || 'Не удалось повернуть камеру', true); } })
      .catch(e => { active.current = false; toast(e.message, true); }).finally(finish);
  };
  const setVector = (x, y) => {
    const d = gesture.current; if (!d) return;
    const dx = x - d.x, dy = y - d.y, len = Math.hypot(dx, dy), k = Math.min(1, len / 42);
    const v = len ? { x: dx / len * k, y: dy / len * k } : { x: 0, y: 0 };
    vec.current = v; setKnob({ x: v.x * 26, y: v.y * 26 });
    if (k >= .16) pump();
  };
  const down = e => {
    if (e.button > 0 || e.target.closest('button') || gesture.current) return;
    const r = root.current.getBoundingClientRect();
    const x = e.clientX, y = e.clientY, id = e.pointerId, el = e.currentTarget;
    gesture.current = { x, y, id, startX: x, startY: y, lastY: y, started: false, scrolling: false };
    const show = () => {
      if (!gesture.current || gesture.current.id !== id) return;
      gesture.current.started = true; active.current = true; skipClick.current = true;
      setPoint({ x: clampN((x - r.left) / r.width * 100, 15, 85), y: clampN((y - r.top) / r.height * 100, 25, 75) });
      clearTimeout(zoomTimer.current); setZoomOpen(false); setVisible(true); setHint(false); try { el.setPointerCapture(id); } catch (_) {}
      if (navigator.vibrate) navigator.vibrate(10);
    };
    if (pinned) show(); else hold.current = setTimeout(show, 500);
  };
  const move = e => {
    const g = gesture.current; if (!g || g.id !== e.pointerId) return;
    if (!g.started) {
      const dx = e.clientX - g.startX, dy = e.clientY - g.startY;
      if (Math.hypot(dx, dy) > 12) clearTimeout(hold.current);
      if (g.scrolling || (Math.abs(dy) > 12 && Math.abs(dy) > Math.abs(dx))) {
        if (!g.scrolling) { g.scrolling = true; try { e.currentTarget.setPointerCapture(e.pointerId); } catch (_) {} }
        e.preventDefault(); e.stopPropagation();
        const full = root.current.closest('.nvr-full');
        const list = full && full.querySelector('.nvr-list');
        if (list) list.scrollTop -= e.clientY - g.lastY; else window.scrollBy(0, -(e.clientY - g.lastY));
        g.lastY = e.clientY;
      }
      return;
    }
    e.preventDefault(); e.stopPropagation();
    const r = root.current.getBoundingClientRect();
    if (e.clientX > r.right - Math.min(65, r.width * .2)) { vec.current = { x: 0, y: 0 }; setKnob({ x: 0, y: 0 }); return; }
    setVector(e.clientX, e.clientY);
  };
  const end = e => {
    clearTimeout(hold.current);
    const g = gesture.current; if (!g || g.id !== e.pointerId) return;
    gesture.current = null;
    if (!g.started) {
      if (g.scrolling) { e.stopPropagation(); return; }
      const dx = e.clientX - g.startX, dy = e.clientY - g.startY;
      if (Math.abs(dx) > 45 && Math.abs(dx) > Math.abs(dy)) {
        const pages = root.current.closest('.nvr-pages');
        if (pages) { pages.scrollBy({ left: dx < 0 ? pages.clientWidth : -pages.clientWidth, behavior: 'smooth' }); e.stopPropagation(); }
      }
      return;
    }
    e.preventDefault(); e.stopPropagation(); active.current = false; vec.current = { x: 0, y: 0 }; setKnob({ x: 0, y: 0 });
    clearTimeout(next.current);
    const r = root.current.getBoundingClientRect();
    const keep = pinned || (e.clientX - g.startX > 45 && e.clientX > r.right - Math.min(65, r.width * .2));
    setPinned(keep); setVisible(keep); if (!keep) { setZoomOpen(true); zoomTimer.current = setTimeout(() => setZoomOpen(false), 5000); }
  };
  const close = e => { e.stopPropagation(); active.current = false; clearTimeout(next.current); setPinned(false); setVisible(false); setZoomOpen(false); clearTimeout(zoomTimer.current); };
  return <div ref={root} className={'cg-layer' + (visible ? ' active' : '')} onPointerDown={down} onPointerMove={move} onPointerUp={end} onPointerCancel={end}
    onClick={e => { if (skipClick.current) { skipClick.current = false; e.stopPropagation(); e.preventDefault(); } }}>
    {hint && !visible && <div className="cg-hint">{canPtz ? 'Удерживайте для поворота и зума' : 'Удерживайте для цифрового зума'}</div>}
    {visible && <>
      {!pinned && <div className="cg-pin-zone">К краю — закрепить</div>}
      {canPtz && <div className="cg-pad" style={{ left: point.x + '%', top: point.y + '%' }}><i /><b style={{ transform: `translate(${knob.x}px, ${knob.y}px)` }} /></div>}
    </>}
    {(visible || zoomOpen) && <div className="cg-tools" onPointerDown={e => e.stopPropagation()} onPointerUp={e => e.stopPropagation()}>
        <button type="button" aria-label="Уменьшить цифровой зум" onClick={e => { e.stopPropagation(); setZoom(z => Math.max(1, z - .5)); }}>−</button>
        <button type="button" className="cg-value" aria-label="Сбросить цифровой зум" onClick={e => { e.stopPropagation(); setZoom(1); }}>{zoom.toFixed(1)}×<small>цифровой</small></button>
        <button type="button" aria-label="Увеличить цифровой зум" onClick={e => { e.stopPropagation(); setZoom(z => Math.min(4, z + .5)); }}>+</button>
        <button type="button" aria-label="Закрыть управление" onClick={close}>×</button>
      </div>}
      {visible && pinned && <div className="cg-pinned">Управление закреплено</div>}
  </div>;
}

// A temporary local-only demonstration; it does not create cameras or recordings.
function GestureDemo({ kind, onClose }) {
  const [zoom, setZoom] = useState(1), [offset, setOffset] = useState({ x: 0, y: 0 });
  const cam = { id: 'gesture-demo-' + kind, name: 'Демо', demo: true };
  return ReactDOM.createPortal(<div className="cg-demo">
    <div className="cg-demo-header"><button className="icon-btn" onClick={onClose} aria-label="Закрыть демо"><Icon n="back" /></button><b>{kind === 'ptz' ? 'Демо поворотной камеры' : 'Демо цифрового зума'}</b></div>
    <p>Тестовый экран на этом устройстве. Камеры и записи не создаются.</p>
    <div className="cg-demo-stage"><div className="cg-demo-picture" style={{ transform: `scale(${zoom}) translate(${offset.x}px, ${offset.y}px)` }}><span>ДЕМО</span><i /><i /><i /></div>
      <CameraGesture cam={cam} ptz={kind === 'ptz'} demo onZoom={setZoom} onDemoMove={v => setOffset(o => ({ x: clampN(o.x - v.x * 8, -120, 120), y: clampN(o.y - v.y * 8, -80, 80) }))} />
    </div><div className="cg-demo-help">Удерживайте изображение. Потяните вправо для закрепления, закройте управление кнопкой ×.</div>
  </div>, document.body);
}
