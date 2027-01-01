// Freeze the page while any mobile dialog is open; nested dialogs share the lock.
let modalLocks = 0, modalPage = null;
function usePageLock(enabled = true) {
  useEffect(() => {
    if (!enabled) return;
    const body = document.body, root = document.documentElement;
    if (modalLocks++ === 0) {
      modalPage = { y: window.scrollY, position: body.style.position, top: body.style.top,
        width: body.style.width, overflow: root.style.overflow };
      body.style.position = 'fixed'; body.style.top = `-${modalPage.y}px`; body.style.width = '100%'; root.style.overflow = 'hidden';
    }
    return () => {
      modalLocks = Math.max(0, modalLocks - 1);
      if (modalLocks === 0 && modalPage) {
        const saved = modalPage; modalPage = null;
        body.style.position = saved.position; body.style.top = saved.top; body.style.width = saved.width; root.style.overflow = saved.overflow;
        window.scrollTo(0, saved.y);
      }
    };
  }, [enabled]);
}

// Touch-based drag for mobile sheets and action menus; content scrolling stays independent.
function useSwipeDismiss(ref, onClose, handleSelector) {
  const close = useRef(onClose); close.current = onClose;
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    let drag = null, timer = null, settling = false;
    const restore = d => {
      if (!d) return;
      el.style.transform = d.transform; el.style.transition = d.transition;
      el.style.animation = d.animation; el.style.willChange = d.willChange;
    };
    const start = e => {
      if (settling || !matchMedia('(max-width: 699px)').matches || e.touches.length !== 1) return;
      const target = e.target;
      if (!target.closest || !target.closest(handleSelector) || target.closest('button, input, select, textarea, a')) return;
      const t = e.touches[0];
      drag = { id: t.identifier, x: t.clientX, y: t.clientY, distance: 0, active: false,
        transform: el.style.transform, transition: el.style.transition, animation: el.style.animation, willChange: el.style.willChange };
    };
    const move = e => {
      if (!drag) return;
      if (e.touches.length !== 1 || e.touches[0].identifier !== drag.id) { restore(drag); drag = null; return; }
      const t = e.touches[0], dx = t.clientX - drag.x, dy = t.clientY - drag.y;
      if (!drag.active && Math.abs(dx) > 12 && Math.abs(dx) > Math.abs(dy)) { drag = null; return; }
      if (!drag.active && dy > 8 && dy > Math.abs(dx)) {
        drag.active = true; el.style.animation = 'none'; el.style.transition = 'none'; el.style.willChange = 'transform';
      }
      if (!drag.active) return;
      if (e.cancelable) e.preventDefault();
      drag.distance = Math.max(0, dy);
      if (!vioraReduceMotion()) el.style.transform = `translate3d(0, ${drag.distance}px, 0)`;
    };
    const end = e => {
      const d = drag; drag = null;
      if (!d || !d.active) return;
      const dismiss = e.type !== 'touchcancel' && d.distance > 80;
      if (vioraReduceMotion()) { restore(d); if (dismiss) close.current(); return; }
      const duration = 200;
      settling = true; el.style.transition = `transform ${duration}ms cubic-bezier(.2,.8,.2,1)`;
      el.style.transform = dismiss ? `translate3d(0, ${innerHeight}px, 0)` : 'translate3d(0, 0, 0)';
      timer = setTimeout(() => { restore(d); settling = false; timer = null; if (dismiss) close.current(); }, duration);
    };
    el.addEventListener('touchstart', start, { passive: true });
    el.addEventListener('touchmove', move, { passive: false });
    el.addEventListener('touchend', end, { passive: true });
    el.addEventListener('touchcancel', end, { passive: true });
    return () => { clearTimeout(timer); restore(drag); el.removeEventListener('touchstart', start); el.removeEventListener('touchmove', move); el.removeEventListener('touchend', end); el.removeEventListener('touchcancel', end); };
  }, []);
}

function Sheet({ title, onClose, children }) {
  const sheet = useRef(null);
  const dismiss = useVioraDismiss(sheet, onClose);
  usePageLock();
  useSwipeDismiss(sheet, onClose, '.sheet-drag, .sheet h3');
  useEffect(() => {
    const k = e => {
      if (e.key !== 'Escape' || e.defaultPrevented) return;
      const layers = document.querySelectorAll('.overlay .sheet');
      if (layers[layers.length - 1] === sheet.current) dismiss();
    };
    document.addEventListener('keydown', k); return () => document.removeEventListener('keydown', k);
  }, []);
  // The backdrop closes the sheet on pointerdown with preventDefault: otherwise iOS sends the
  // compatibility click after the sheet is already gone, and that click presses the button under the
  // finger (the bottom dock) — «жму верхний ряд — срабатывает нижний».
  return ReactDOM.createPortal(
    <div className="overlay" onPointerDown={e => { if (e.target === e.currentTarget) { e.preventDefault(); dismiss(); } }}>
      <div className="sheet" role="dialog" aria-label={title} ref={sheet}>
        <div className="sheet-drag" aria-hidden="true"><i /></div>
        <h3><span>{title}</span><button className="icon-btn" onClick={dismiss} aria-label="Закрыть"><Icon n="close" /></button></h3>
        {children}
      </div>
    </div>, document.body);
}

// group: a field holding buttons (a segmented choice, a drawing area) must not be a <label>: the browser forwards any
// click inside a label to its first button — a tap on the hint would press «Выкл», the end of a drag would press «×».
function Field({ label, hint, children, group }) {
  const Tag = group ? 'div' : 'label';
  return <Tag className="field"><span>{label}</span>{children}{hint && <small>{hint}</small>}</Tag>;
}

function Spinner() { return <div className="spinner" />; }
