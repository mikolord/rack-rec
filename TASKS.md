# Задания

Статусы: `НОВОЕ` → `В РАБОТЕ (Codex|Claude)` → `ГОТОВО (Codex|Claude)` → `ВСТРОЕНО` (Claude встроил и выложил). `ВОПРОС` — исполнителю что-то неясно.
Правила работы — в `AGENTS.md`.

---

## T1. Модуль записи (recorder) — Codex
**Статус:** НОВОЕ
**Можно менять только:** `rackrec/recorder.py` (новый), `tools/recorder_test.py` (новый).
**Нельзя:** `server.py`, `web/*`, остальные файлы (встраивает Claude).

Нужен класс постоянной записи камер на диск через ffmpeg, без перекодирования.

Интерфейс (именно такой, на него завязан сервер):
```python
class Recorder:
    def __init__(self, root, get_cameras, log=print):
        """root — папка записей (/recordings). get_cameras() -> список словарей камер (как в config.json)."""
    def start(self):        # фоновый поток: раз в ~10 с sync() и раз в ~10 мин cleanup()
    def stop_all(self):     # остановить все ffmpeg (SIGTERM, потом kill), вызывается при выключении сервера
    def sync(self):         # запустить/остановить ffmpeg по камерам: пишем, если cam.get('enabled', True) и cam.get('record', 'off') == 'continuous'
    def status(self):       # -> {cam_id: {'state': 'recording'|'off'|'error', 'since': unix, 'error': str, 'restarts': int}}
    def days(self, cam_id):                 # -> ['2026-11-07', ...] по возрастанию
    def segments(self, cam_id, day):        # -> [{'start': unix, 'end': unix, 'file': 'cam/2026-11-07/12-30-00.mp4', 'size': байты}]
    def cleanup(self, keep_days=14, min_free_pct=10):   # удалить старше keep_days; пока свободно меньше min_free_pct — удалять самые старые дни
    def path(self, rel):    # безопасно: rel -> абсолютный путь внутри root или None (защита от ../)
```
Требования:
- Раскладка: `root/<cam_id>/<YYYY-MM-DD>/<HH-MM-SS>.mp4`, местное время.
- ffmpeg: вход `ff.input_args(cam)` (уже умеет RTSP и `demo://`), выход — сегменты по 5 минут по часам: `-f segment -segment_time 300 -segment_atclocktime 1 -reset_timestamps 1 -strftime 1`, файлы mp4, которые читаются, даже если ffmpeg упал на середине (`-segment_format_options movflags=+frag_keyframe+empty_moov+default_base_moof`).
- Видео копируется без перекодирования (`-map 0:v:0 -c:v copy`), звук пока выключен (`-an`). Исключение — `demo://`: у демо сырой поток, его кодировать `libx264 -preset ultrafast -pix_fmt yuv420p`.
- Папку дня ffmpeg сам не создаёт: создавай заранее сегодняшнюю и завтрашнюю.
- Упал ffmpeg — перезапуск с нарастающей паузой (5, 10, 20… до 60 с), счётчик `restarts`, текст ошибки через `ff.friendly(stderr_tail, cam)`. Пароль не должен попасть ни в `status()`, ни в лог.
- Изменились адрес/логин камеры (сравни `full_url`) или запись выключили — перезапустить/остановить её ffmpeg.
- `end` у сегмента: время изменения файла (у текущего пишущегося — сейчас). Пустые и битые файлы < 1 КБ не показывать.
- `cleanup` не трогает файл, который сейчас пишется.
- Потоки и блокировки — аккуратно, сервер многопоточный.

Тест `tools/recorder_test.py` (stdlib, печатает ok/FAIL и «ВСЁ OK», код выхода 0/1):
- без ffmpeg: путь `path()` не выпускает за `root` (`../`, абсолютные пути); `segments()`/`days()` на подложенных пустых файлах с правильными именами; `cleanup()` по дням и по свободному месту (подмени функцию свободного места); команда ffmpeg содержит `-c:v copy` для RTSP и `libx264` для демо и не содержит пароль в `status()`;
- с ffmpeg (иначе SKIP): демо-камера пишет ~15 с с `segment_time` для теста 5 с (сделай параметр конструктора, по умолчанию 300) → появились сегменты, `ffprobe` их читает, `stop_all()` гасит процесс.

Когда закончишь — отчёт по правилам из `AGENTS.md`.

---

## T2. Вкладка «Архив» и включение записи в интерфейсе — Claude
**Статус:** ждёт T1. Claude встраивает `Recorder` в сервер, добавляет в карточку камеры «Запись: выкл / постоянно», делает вкладку «Архив» (шкала дня, перемотка, скачивание).
