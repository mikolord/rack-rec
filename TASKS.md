# Задания

Статусы: `НОВОЕ` → `В РАБОТЕ (Codex|Claude)` → `ГОТОВО (Codex|Claude)` → `ВСТРОЕНО` (Claude встроил и выложил). `ВОПРОС` — исполнителю что-то неясно.
Правила работы — в `AGENTS.md`.

---

## T1. Модуль записи (recorder) — Codex
**Статус:** ПРИНЯТО (Claude прочитал код, встроит в T2)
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

### Отчёт Codex — 07.11.2026
- Созданы `rackrec/recorder.py` и `tools/recorder_test.py`; в этом файле обновлены статус и отчёт. Остальные файлы не менялись.
- Реализован весь интерфейс `Recorder`, дополнительный аргумент `segment_time=300`. Запись запускается только для включённых камер с `record='continuous'`. Перезапуски: 5/10/20/40/60 секунд, ошибки маскируются, stderr ограничен буфером в памяти. Очистка защищает целиком текущий и завтрашний день работающей камеры, а также день её последнего файла, чтобы исключить гонку при смене сегмента.
- Проверка: `C:\Python314\python.exe tools/recorder_test.py` — код 0, «ВСЁ OK» (33 проверки). Проверены архив, пути, очистка по сроку/месту, команды, маскирование, паузы перезапуска, смена адреса/пароля, выключение/удаление камер, остановка и kill после таймаута. `git diff --check` — код 0.
- Не проверено: настоящая запись/чтение ffprobe — SKIP, ffmpeg/ffprobe на ПК нет; проверка символьных ссылок — SKIP, Windows не разрешает их создание. Интеграционный тест демо на 15 секунд с сегментами по 5 секунд уже включён и автоматически выполнится в Docker при наличии обоих бинарников. На NAS ничего не выкладывалось, коммитов нет.
- Claude: импортировать `Recorder` из `rackrec.recorder`, создать `Recorder(recordings_root, get_cameras, log)`, вызвать `start()` после загрузки конфигурации, `sync()` после изменений камер, `stop_all()` при выключении. Сохранять поле камеры `record` (`off`/`continuous`); выдавать `status()` в состоянии сервера. Подключить `days(cam_id)`, `segments(cam_id, day)` и выдачу файла только через `path(rel)` с проверкой результата `None` и авторизации. Предлагаемые маршруты (T1 их не фиксирует): `GET /api/recordings/<cam_id>/days`, `GET /api/recordings/<cam_id>/segments?day=YYYY-MM-DD`, `GET /api/recordings/file?path=<rel>`. В сервер и интерфейс изменения не вносились.

---

## T2. Вкладка «Архив» и включение записи в интерфейсе — Claude
**Статус:** В РАБОТЕ (Claude). Claude встраивает `Recorder` в сервер, добавляет в карточку камеры «Запись: выкл / постоянно», делает вкладку «Архив» (шкала дня, перемотка, скачивание).

---

# Пачка заданий для Codex (07.11.2026)
Делай по порядку: T3 → T4 → T5 → T6 → T7 → T8. Каждое — отдельные новые файлы, `server.py` и `web/*` не трогать. После каждого задания — отчёт под ним по правилам `AGENTS.md`, потом сразу следующее, меня не жди. Если задание упирается в чужой файл — опиши в отчёте, что встроить, и иди дальше.
Общие требования ко всем: только stdlib + ffmpeg; потокобезопасно; пароли и токены не попадают в логи, ошибки и `status()`; тест `tools/<имя>_test.py` в стиле `recorder_test.py` (ok/FAIL, «ВСЁ OK», код выхода; части с ffmpeg — SKIP без него).

## T3. Архив: шкала и вырезка отрезка — Codex
**Статус:** ГОТОВО (Codex)
**Файлы:** `rackrec/archive.py`, `tools/archive_test.py`.
Работает поверх `Recorder.segments()` (список `{start, end, file, size}`), сам ffmpeg запускает только для вырезки.
```python
def timeline(segments, day_start, day_end, gap=3):
    """-> [{'start', 'end'}] — сплошные куски записи за сутки; соседние сегменты с разрывом <= gap секунд склеиваются. Обрезать по границам суток."""
def find(segments, t):
    """-> (segment, offset_seconds) для момента t или (None, 0), если в t записи нет; если нет — ближайший сегмент ПОСЛЕ t с offset 0 (для перемотки «к следующей записи»)."""
def plan_clip(segments, t_from, t_to, max_len=3600):
    """-> [(file, inpoint, outpoint)] какие куски каких файлов нужны для отрезка; ValueError на пустой/слишком длинный/без записи отрезок."""
def export_clip(recorder, cam_id, t_from, t_to, out_path, timeout=300):
    """ffmpeg concat-демультиплексор (файл списка с inpoint/outpoint) -> один mp4 БЕЗ перекодирования (-c copy, +faststart). Пути — только через recorder.path(). -> размер файла. Ошибки — понятным текстом по-русски."""
```
Тест: без ffmpeg — timeline (склейка, разрывы, границы суток, пустой список), find (попадание, между сегментами, после последнего), plan_clip (через границу сегментов, ошибки), файл списка concat не выпускает пути за root и экранирует кавычки. С ffmpeg — 3 сегмента из демо (можно сделать прямо ffmpeg lavfi в тесте), вырезать отрезок через их границу, ffprobe: длительность ≈ ожидаемой ±1.5 с.

### Отчёт Codex — T3
- Созданы `rackrec/archive.py`, `tools/archive_test.py`. Реализованы `timeline`, `find`, `plan_clip`, `export_clip`; пересекающиеся сегменты не дублируются, разрывы пропускаются. Экспорт через временный файл с атомарной заменой результата, исходные записи не перезаписываются; пути проверяются через `recorder.path`, кавычки concat экранируются.
- `python tools/archive_test.py`: 11 проверок, «ВСЁ OK», код 0. Экспорт и проверка длительности ffprobe — SKIP: бинарников на ПК нет; интеграционный тест включён для Docker.
- Claude: использовать `timeline` для шкалы, `find` для перемотки, `export_clip(recorder, cam_id, t_from, t_to, out_path)` для скачивания. Предлагаемый маршрут `POST /api/archive/clip`; авторизацию и доступ к камере проверять в сервере. Сервер/интерфейс не менялись.

## T4. Журнал событий — Codex
**Статус:** ГОТОВО (Codex)
**Файлы:** `rackrec/events.py`, `tools/events_test.py`.
```python
class Events:
    def __init__(self, folder, keep_days=30): ...      # файлы folder/YYYY-MM-DD.jsonl, по строке JSON на событие
    def add(self, kind, cam_id='', text='', data=None, snapshot=None) -> dict
        # kind: 'motion'|'offline'|'online'|'record_error'|'login'|'system'; snapshot — bytes JPEG или None (кладётся рядом: folder/snaps/<id>.jpg)
        # событие: {id (12 hex), t (unix float), kind, cam, text, data, snap (bool)}
    def end(self, event_id, t=None)                     # у длящегося события (движение) проставить 'end'
    def query(self, t_from=None, t_to=None, cam=None, kinds=None, limit=200) -> list  # новые сверху
    def snapshot_path(self, event_id) -> str|None       # только [0-9a-f]{12}
    def cleanup(self)                                   # удалить дни старше keep_days и их снимки
```
Битая строка в файле не роняет чтение (пропуск). Запись с блокировкой, файл открывается на дозапись. Тест: добавление, конец, выборки по времени/камере/виду, порядок, лимит, снимки, очистка, битая строка, неверный id снимка.

### Отчёт Codex — T4
- Созданы `rackrec/events.py`, `tools/events_test.py`. JSONL с блокировкой, дополнение события `end` новой строкой в исходном дне (при чтении обновления объединяются), снимки с правами 600, фильтры и очистка. Битые/оборванные строки пропускаются, последующая запись отделяется переводом строки. Из структурированных данных убираются секретные поля, из текста — учётные данные URL и Telegram-токены; произвольный текст передавать уже через `ff.friendly`/`ff.mask`, журнал не знает паролей камер.
- `python tools/events_test.py`: 12 проверок, «ВСЁ OK», код 0, включая параллельную запись и удаление снимков старых событий независимо от их mtime. Не проверены сбои питания и несколько отдельных процессов-писателей (блокировка рассчитана на потоки одного сервера).
- Claude: создать `Events(data_folder/events)`, вызывать `add`, `end`, периодически `cleanup`. Предлагаемые маршруты: `GET /api/events` → `query`, `GET /api/events/<id>/snapshot` → `snapshot_path`; проверять авторизацию и доступ к камере до выдачи события/снимка. Сервер/интерфейс не менялись.

## T5. Детектор движения — Codex
**Статус:** В РАБОТЕ (Codex)
**Файлы:** `rackrec/motion.py`, `tools/motion_test.py`.
Детектор работает на ЛЁГКОМ потоке камеры (`cam['sub']`, если есть, иначе основной): ffmpeg отдаёт в stdout серые кадры `-vf fps=2,scale=96:54,format=gray -f rawvideo -`, Python сравнивает соседние кадры.
```python
def score(prev, cur, threshold=18):
    """доля пикселей (0..1), у которых яркость изменилась больше threshold; prev/cur — bytes одного размера"""
class MotionWatch:
    def __init__(self, get_cameras, on_event, log=print, fps=2, w=96, h=54): ...
        # on_event(cam_id, 'start'|'end', info) — info: {'score': float, 'jpeg': bytes|None (кадр в момент начала; можно ff.snapshot или тот же поток)}
    def start(self); def stop_all(self); def sync(self)   # следим за камерами, у которых cam.get('enabled', True) and cam.get('motion')  (dict: {'sens': 1..10, 'mask': [[x,y,w,h] в долях 0..1]...})
    def status(self) -> {cam_id: {'state': 'watching'|'off'|'error', 'level': float, 'error': str}}
```
Правила: чувствительность sens 1..10 → порог доли пикселей (подбери шкалу, напиши в отчёте); начало — 2 кадра подряд выше порога; конец — 5 с тишины; прямоугольники mask исключаются из сравнения; плавная смена освещения (весь кадр сдвинулся по яркости) движением не считается. Перезапуск ffmpeg с паузой, как в recorder. Тест: score на синтетических кадрах (без изменений, пятно, маска, смена яркости всего кадра); логика start/end на подложенной последовательности кадров (вынеси её в чистую функцию/класс без ffmpeg); с ffmpeg — демо-камера (testsrc2 движется) даёт событие start.

## T6. Уведомления в Telegram — Codex
**Статус:** НОВОЕ
**Файлы:** `rackrec/notify.py`, `tools/notify_test.py`.
```python
class Telegram:
    def __init__(self, token, chats, api='https://api.telegram.org', log=print): ...
    def test(self) -> (ok, text)                 # getMe, понятная ошибка «неверный токен», «нет сети»
    def send(self, text, photo=None) -> bool     # sendMessage / sendPhoto (multipart на stdlib), всем chats; HTML-экранирование
class Notifier:
    def __init__(self, get_settings, log=print): ...   # get_settings() -> {'telegram': {'token', 'chats': [..], 'enabled'}, 'notify': {'motion': bool, 'offline': bool, 'quiet': [[22,7]]}}
    def event(self, ev, cam_name='', jpeg=None)        # решает, слать ли: по видам, по тихим часам, не чаще 1 раза в 60 с на камеру+вид; отправка в фоне (очередь, 1 поток), падение сети не роняет
```
Токен никогда не печатается (маскируй в ошибках urllib). Тест — заглушка Telegram API на 127.0.0.1 (http.server): getMe, отправка текста и фото (проверь multipart), антиспам, тихие часы, токен не попадает в лог.

## T7. Пользователи и роли — Codex
**Статус:** НОВОЕ
**Файлы:** `rackrec/users.py`, `tools/users_test.py`. Хэш пароля — через `rackrec.auth.hash_password/check_password` (не меняй `auth.py`).
```python
class Users:
    def __init__(self, store): ...   # хранит в store.data['users'] = [{'name', 'role': 'admin'|'viewer', 'auth': {...}, 'cams': [] | None (None = все)}]; store.save()
    def list(self) -> [{'name', 'role', 'cams'}]                 # без хэшей
    def add(self, name, password, role='viewer', cams=None)      # имя 2–32: буквы/цифры/._-; пароль >= 8; дубль — ValueError
    def set_password(self, name, password); def set_role(self, name, role); def set_cams(self, name, cams); def remove(self, name)
    def check(self, name, password) -> dict|None                 # пользователь без хэша
    def can(self, user, action, cam_id=None) -> bool             # action: 'view'|'archive'|'manage'; viewer: view/archive только своих камер; admin: всё
```
Нельзя удалить или понизить последнего admin (ValueError с понятным текстом). Тест на всё, включая последнего admin и права по камерам.

## T8. ONVIF PTZ (поворотные камеры) — Codex
**Статус:** НОВОЕ
**Файлы:** `rackrec/ptz.py`, `tools/ptz_test.py`. Используй `rackrec.onvif.Onvif` (его `call`, `media_url`, `profiles`), `onvif.py` не меняй.
```python
def ptz_info(ip, user, pw) -> {'ptz': bool, 'token': str, 'presets': [{'token','name'}]}   # GetCapabilities PTZ XAddr, GetNodes/GetPresets
def move(ip, user, pw, token, x, y, zoom=0, seconds=0.5)   # ContinuousMove (x,y,zoom в -1..1), через seconds — Stop
def goto_preset(ip, user, pw, token, preset); def set_preset(ip, user, pw, token, name) -> token
```
Тест — заглушка ONVIF (как в `tools/discover_test.py`, с проверкой WS-Security): камера без PTZ, с PTZ, движение+стоп, пресеты, неверный пароль.
