// Touch tracking is local to the control. Never move a page for a scroll, pinch,
// a touch inside a portalled sheet, or a gesture on a media timeline.
function vioraReduceMotion() {
  return typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches;
}

function useVioraFlick({ enabled, before, drag, settle, distance = 64 }) {
  const pointer = useRef(null), swallow = useRef(0);
  const cancel = () => {
    const p = pointer.current;
    pointer.current = null;
    if (p?.horizontal) settle(0);
  };
  return {
    onPointerDownCapture: () => { swallow.current = 0; },
    onTouchStart: e => {
      swallow.current = 0;
      if (!enabled || e.touches.length !== 1 || !e.currentTarget.contains(e.target)) { cancel(); return; }
      if (before) before();
      const p = e.touches[0];
      pointer.current = { id: p.identifier, x: p.clientX, y: p.clientY, time: performance.now() };
    },
    onTouchMove: e => {
      const p = pointer.current, t = e.touches[0];
      if (!p) return;
      if (!enabled || e.touches.length !== 1 || t.identifier !== p.id) { cancel(); return; }
      const dx = t.clientX - p.x, dy = t.clientY - p.y;
      if (!p.horizontal) {
        if (Math.abs(dy) > 8 && Math.abs(dy) >= Math.abs(dx)) { pointer.current = null; return; }
        if (Math.abs(dx) < 9 || Math.abs(dx) <= Math.abs(dy) * 1.35) return;
        p.horizontal = true;
      }
      if (!vioraReduceMotion()) drag(dx);
    },
    onTouchEnd: e => {
      const p = pointer.current, t = e.changedTouches[0];
      if (!p) return;
      if (!enabled || !t || e.touches.length || t.identifier !== p.id) { cancel(); return; }
      pointer.current = null;
      const dx = t.clientX - p.x, dy = t.clientY - p.y;
      const flick = p.horizontal && Math.abs(dx) > 38 && Math.abs(dx) / Math.max(1, performance.now() - p.time) > .62;
      const turn = Math.abs(dx) > 1.45 * Math.abs(dy) && (Math.abs(dx) >= distance || flick);
      if (turn || p.horizontal) {
        swallow.current = performance.now() + 380;
        settle(turn ? (dx < 0 ? 1 : -1) : 0);
      }
    },
    onTouchCancel: cancel,
    onClickCapture: e => {
      if (e.detail && performance.now() < swallow.current && e.currentTarget.contains(e.target)) {
        e.preventDefault(); e.stopPropagation();
      }
    },
  };
}

// A single timeline drives the three tracks. Only transforms change while a
// finger is moving. The adjacent board has no players or network subscriptions.
function useRecorderPager(recorders, activeKey, blocked, select) {
  const board = useRef(null), caption = useRef(null), bead = useRef(null);
  const gesture = useRef(null), pending = useRef(null);
  const [neighbor, setNeighbor] = useState('');
  const index = recorders.findIndex(r => r.key === activeKey);
  const to = recorders.findIndex(r => r.key === neighbor);
  const direction = to < 0 ? 0 : Math.sign(to - index);
  const signature = JSON.stringify(recorders.map(r => r.key));
  const clear = () => {
    const run = pending.current;
    pending.current = null;
    if (run) run.animations.forEach(a => a.cancel());
    for (const ref of [board, caption, bead]) if (ref.current) ref.current.style.transform = '';
    gesture.current = null;
  };
  React.useLayoutEffect(() => {
    setNeighbor('');
    return clear;
  }, [activeKey, signature]);
  React.useLayoutEffect(() => {
    if (blocked) { clear(); setNeighbor(''); }
  }, [blocked]);
  const measure = () => ({
    width: (board.current?.offsetWidth || innerWidth) + 24,
    labelWidth: caption.current?.offsetWidth || 0,
    shift: 0,
  });
  const start = () => {
    pending.current?.finish();
    gesture.current = measure();
  };
  const tracks = (step, g) => [[board.current, -g.width], [caption.current, -g.labelWidth], [bead.current, step * 30]];
  const translate = px => 'translate3d(' + px + 'px,0,0)';
  const commit = target => {
    clear(); setNeighbor('');
    if (target && target.key !== activeKey) { select(target.key); window.scrollTo(0, 0); }
  };
  const go = targetIndex => {
    if (pending.current) pending.current.finish();
    const target = recorders[targetIndex], step = targetIndex - index;
    const valid = target && step !== 0;
    const g = gesture.current || measure();
    if (!board.current?.animate || vioraReduceMotion() || (!valid && !g.shift)) {
      commit(valid ? target : null); return;
    }
    const dest = valid ? Math.sign(step) : 0;
    if (valid) setNeighbor(target.key);
    const duration = valid ? 175 + Math.min(1, Math.abs(dest - g.shift)) * 125 : 205;
    const animations = [];
    for (const [el, pixels] of tracks(valid ? Math.abs(step) : 1, g)) {
      if (!el) continue;
      const from = translate(pixels * g.shift), end = translate(pixels * dest);
      el.style.transform = end;
      animations.push(el.animate([{ transform: from }, { transform: end }], {
        duration, easing: valid ? 'cubic-bezier(.2,.72,.24,1)' : 'cubic-bezier(.22,.82,.22,1)',
      }));
    }
    const finish = () => {
      if (pending.current?.animations !== animations) return;
      // Swap the real board before releasing the final animation frame.
      ReactDOM.flushSync(() => commit(valid ? target : null));
    };
    pending.current = { animations, finish };
    animations[0].onfinish = finish;
  };
  const handlers = useVioraFlick({
    enabled: !blocked && recorders.length > 1, before: start,
    drag: dx => {
      const g = gesture.current;
      if (!g) return;
      const other = recorders[index - Math.sign(dx)];
      const key = other?.key || '';
      if (key !== g.key) { g.key = key; setNeighbor(key); }
      g.shift = other ? Math.max(-1, Math.min(1, -dx / g.width)) : -.13 * Math.tanh(dx / (g.width * .45));
      for (const [el, pixels] of tracks(1, g)) {
        if (el) el.style.transform = translate(pixels * g.shift);
      }
    },
    settle: dir => go(index + dir),
  });
  // Finish the previous selection before a second arrow click is resolved.
  const reset = handlers.onPointerDownCapture;
  handlers.onPointerDownCapture = e => { reset(e); pending.current?.finish(); };
  return { handlers, board, caption, bead, index, go, direction, next: direction ? recorders[to] : null };
}

// A fast tap can start and end between two paints on iOS. Animate the control
// itself, never a video surface, gesture recognizer, slider or drag handle.
function useVioraPress() {
  useEffect(() => {
    const running = new WeakMap();
    const press = e => {
      if (e.type === 'keydown' ? (e.repeat || !['Enter', ' '].includes(e.key)) : e.button !== 0 || !e.isPrimary) return;
      const button = e.target.closest?.('button, [role="button"], [role="menuitem"]');
      if (!button?.animate || button.matches(':disabled,[aria-disabled="true"]') || vioraReduceMotion()) return;
      if (button.closest('.vf-media,.nvr-wall,.ptz-stick,.timeline,.cg-layer,[data-order-row]') || button.querySelector('video, canvas')) return;
      const scale = button.offsetWidth > 185 ? '.981' : button.offsetWidth > 88 ? '.958' : '.93';
      running.get(button)?.cancel();
      const effect = button.animate([{ scale: '1' }, { scale, offset: .32 }, { scale: '1' }],
        { duration: 230, easing: 'cubic-bezier(.27,.65,.32,1)' });
      running.set(button, effect);
    };
    document.addEventListener('pointerdown', press, true);
    document.addEventListener('keydown', press, true);
    return () => {
      document.removeEventListener('pointerdown', press, true);
      document.removeEventListener('keydown', press, true);
    };
  }, []);
}

// Keep the backdrop mounted through dismissal so the release never reaches
// the dock beneath it. Actions inside the menu still run immediately.
function useVioraDismiss(ref, onClose) {
  const close = useRef(onClose), animation = useRef(null);
  close.current = onClose;
  React.useLayoutEffect(() => () => { animation.current?.cancel(); }, []);
  return useCallback(() => {
    const el = ref.current;
    if (animation.current) return;
    if (!el?.animate || vioraReduceMotion()) { close.current(); return; }
    const backdrop = el.parentElement;
    let shade;
    const finish = () => {
      animation.current?.cancel();
      shade?.cancel();
      animation.current = null;
      if (el.isConnected) ReactDOM.flushSync(() => close.current());
    };
    const opts = { duration: 155, easing: 'cubic-bezier(.4,0,.8,.42)', fill: 'forwards' };
    const phone = matchMedia('(max-width: 699px)').matches;
    const shift = phone ? 'translateY(38px) scale(.99)' : 'translateY(6px) scale(.982)';
    animation.current = el.animate([{}, { opacity: 0, transform: shift }], opts);
    if (backdrop?.matches('.overlay,.pop-dim')) shade = backdrop.animate([{ opacity: 1 }, { opacity: 0 }], opts);
    animation.current.onfinish = finish;
  }, []);
}
