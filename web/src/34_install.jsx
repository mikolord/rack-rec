// Install is optional and stays hidden after dismissal or in an installed app.
function InstallHint() {
  const ios = /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  const standalone = matchMedia('(display-mode: standalone)').matches || navigator.standalone;
  const [dismissed, setDismissed] = useState(() => lsGet('rr_install_dismissed', '') === '1');
  const [available, setAvailable] = useState(!!rrInstallEvent);
  const [help, setHelp] = useState(false);
  useEffect(() => {
    const changed = () => setAvailable(!!rrInstallEvent);
    addEventListener('rr-install-ready', changed);
    return () => removeEventListener('rr-install-ready', changed);
  }, []);
  if (standalone || dismissed || (!ios && !available)) return null;
  const install = async () => {
    if (ios) { setHelp(true); return; }
    const event = rrInstallEvent;
    if (!event) return;
    rrInstallEvent = null; setAvailable(false);
    try { await event.prompt(); await event.userChoice; } catch (e) {}
  };
  return <>
    <div className="rr-install"><span>Viora на главном экране</span><button type="button" onClick={install}>{ios ? 'Как добавить' : 'Установить'}</button><button type="button" className="rr-install-close" aria-label="Скрыть подсказку установки" onClick={() => { lsSet('rr_install_dismissed', '1'); setDismissed(true); }}>×</button></div>
    {help && <Sheet title="Добавить Viora на экран «Домой»" onClose={() => setHelp(false)}><p>Открой Viora в Safari, нажми «Поделиться», затем «На экран Домой» и «Добавить».</p><p>Открывай Viora с главного экрана как обычное приложение.</p><div className="actions"><button className="btn primary" onClick={() => setHelp(false)}>Понятно</button></div></Sheet>}
  </>;
}
