// Bundled illustrations for trying the phone layouts. No URLs, devices or credentials.
function vioraDemoRecorders() {
  const sources = [
    ['home', 'Загородный дом', 0, ['Ворота', 'Парковка', 'Крыльцо', 'Сад', 'Терраса', 'Гараж']],
    ['office', 'Офис', 6, ['Вестибюль', 'Рабочий зал', 'Стоянка']],
    ['coffee', 'Кофейня', 9, ['Летняя веранда', 'За стойкой', 'Зал']],
  ];
  return sources.map(([id, name, first, views]) => ({
    id, name, demo: true,
    cameras: views.map((title, offset) => ({
      id: 'preview-' + (first + offset), name: title, illustration: first + offset,
    })),
  }));
}

function VioraDemoPicture({ index }) {
  const n = Math.min(11, Math.max(0, Number(index) || 0));
  return <span aria-hidden="true" style={{ position: 'absolute', inset: 0, overflow: 'hidden', pointerEvents: 'none' }}>
    <span style={{ position: 'absolute', inset: '-1.5%', backgroundImage: 'url(/demo-sites.webp)',
      backgroundPosition: (n % 3) * 50 + '% ' + Math.floor(n / 3) * (100 / 3) + '%', backgroundSize: '300% 400%' }} />
  </span>;
}
