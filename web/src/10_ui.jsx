function Sheet({ title, onClose, children }) {
  useEffect(() => {
    const k = e => { if (e.key === 'Escape') onClose(); };
    document.addEventListener('keydown', k); return () => document.removeEventListener('keydown', k);
  }, []);
  // The backdrop closes the sheet on pointerdown with preventDefault: otherwise iOS sends the
  // compatibility click after the sheet is already gone, and that click presses the button under the
  // finger (the bottom dock) — «жму верхний ряд — срабатывает нижний».
  return ReactDOM.createPortal(
    <div className="overlay" onPointerDown={e => { if (e.target === e.currentTarget) { e.preventDefault(); onClose(); } }}>
      <div className="sheet" role="dialog" aria-label={title}>
        <h3><span>{title}</span><button className="icon-btn" onClick={onClose} aria-label="Закрыть"><Icon n="close" /></button></h3>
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
