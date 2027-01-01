<a href="docs/SCREENS.md">
  <picture>
    <source media="(max-width: 600px)" srcset="docs/screenshots/viora-mobile.jpg">
    <img src="docs/screenshots/viora.jpg" width="100%" alt="Viora — камеры загородного дома на компьютере и кофейни на телефоне. Открыть галерею">
  </picture>
</a>

**Viora** — видеорегистратор для IP-камер. Смотрите эфир и архив в браузере, на телефоне и Android TV. [Viora Hub](HUB.md) объединяет объекты под одним аккаунтом. Записи остаются на ваших серверах.

[Галерея](docs/SCREENS.md) · [Руководство](GUIDE.md) · [ТВ (APK)](https://github.com/mikolord/rack-rec/releases/latest/download/viora-tv.apk) · [Релизы](https://github.com/mikolord/rack-rec/releases)

**Mac** · Четыре камеры дома

<p align="center">
  <a href="docs/screenshots/mac-light.jpg"><img width="49%" src="docs/screenshots/mac-light.jpg" alt="Mac, светлая тема — четыре камеры дома"></a>
  <a href="docs/screenshots/mac-dark.jpg"><img width="49%" src="docs/screenshots/mac-dark.jpg" alt="Mac, тёмная тема — четыре камеры дома"></a>
</p>

**Windows** · Веранда кофейни и шкала записей

<p align="center">
  <a href="docs/screenshots/windows-light.jpg"><img width="49%" src="docs/screenshots/windows-light.jpg" alt="Windows, светлая тема — веранда кофейни и шкала записей"></a>
  <a href="docs/screenshots/windows-dark.jpg"><img width="49%" src="docs/screenshots/windows-dark.jpg" alt="Windows, тёмная тема — веранда кофейни и шкала записей"></a>
</p>

## Быстрый запуск

Понадобится Linux с Docker Compose. Ограничьте доступ к порту `9996` доверенной сетью. Распакуйте [архив проекта](https://github.com/mikolord/rack-rec/archive/refs/heads/main.zip) и выполните команду в его папке.

```sh
docker compose up -d --build rackrec
```

Откройте `http://<адрес-сервера>:9996` и сразу задайте пароль администратора. [Подключите регистратор](GUIDE.md#подключение-регистратора) или добавьте IP-камеру. Запись включается отдельно.

**Демо без камер.** Добавьте `/#live?demo=tiles` после номера порта в адресе Viora. Откроются примеры дома, офиса и кофейни.
