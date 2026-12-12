# Bizit на виртуальном хостинге Timeweb

Этот вариант запускает приложение через Apache mod_wsgi на Ubuntu 22.04 с Python 3.10. В публичной папке лежат WSGI-файл и статика. Код, `.env`, база и виртуальное окружение находятся в соседней папке `bizit`. [Настройки Python на Timeweb](https://timeweb.com/ru/docs/virtualnyj-hosting/prilozheniya-i-frejmvorki/flask/)

## Установка

1. Создайте **отдельный сайт** в панели Timeweb. Привяжите домен, выпустите SSL, включите редирект на HTTPS и поддержку Python и CGI. Выберите **Python 3.10**. Если доступен только Python 3.6, попросите поддержку перевести аккаунт на Ubuntu 22.04.
2. Скачайте проект из приватного репозитория GitHub. Загрузите распакованную папку как `bizit` **рядом с `public_html`**, например `~/my-site/bizit`. Убедитесь, что рядом существует `~/my-site/public_html`. Для клонирования по SSH можно использовать ключ деплоя GitHub с доступом на чтение.
3. Подключитесь по SSH к Timeweb и выполните команды, подставив директорию сайта и его домен.

```bash
cd ~/my-site/bizit
bash deploy/timeweb/install.sh https://example.ru
```

Установщик создаёт отдельную SQLite-базу, загружает 78 карточек реестра, устанавливает зависимости и публикует статику и WSGI-файл. Откройте `https://example.ru/api/health`, затем главную страницу. Проверьте регистрацию, выход, повторный вход и каталог в профиле. Установка создаёт новую базу для сайта. Состояние локального Bizit хранится отдельно.

## Polza, внешний вход и Telegram

- **Polza.** В `~/my-site/bizit/.env` укажите ключ развёрнутого сайта `POLZA_API_KEY`. Для тестов на синтетических и обезличенных данных установите `AI_SYNTHETIC_ONLY_ACK=true`. Ограничение расходов задаётся в кабинете Polza. Автоозвучка запускается браузером после получения ответа, звук сохраняется в кэше сайта. Проверьте чат, фото, голос и звук на своём тарифе: во время долгого вызова возможен лимит ожидания хостинга.
- **Яндекс ID и VK ID.** В той же `.env` заполните `YANDEX_CLIENT_ID`, при необходимости `YANDEX_CLIENT_SECRET`, и `VK_CLIENT_ID`. Свяжите приложения с HTTPS-доменом. Зарегистрируйте Redirect URI `https://example.ru/api/auth/oauth/yandex/callback` и `https://example.ru/api/auth/oauth/vk/callback`. Запросы прав соответствуют `docs/LOCAL_DEVELOPMENT.md`.
- **Telegram.** В `.env` заполните `TELEGRAM_BOT_TOKEN`, оставьте `TELEGRAM_WEB_URL` равным HTTPS-адресу сайта и выставьте `BIZIT_TELEGRAM_RUN_CRON=true`. Остановите другие экземпляры, опрашивающие тот же токен. Если бот раньше использовал вебхук, снимите его в Telegram перед запуском опроса. В панели Timeweb создайте задачу Cron с `*` во всех полях расписания и командой `bash "$HOME/my-site/bizit/deploy/timeweb/telegram.sh"`. При обычной нагрузке бот получает сообщения в течение минуты, плюс время выполнения запроса. Для проверки запустите команду по SSH и отправьте боту `/start`. [Cron на Timeweb](https://timeweb.com/ru/docs/virtualnyj-hosting/planirovshchik-zadanij-cron/)

После изменения `.env` обновите WSGI-файл командой `touch ../public_html/index.wsgi` из папки `bizit`. Откройте `/api/health` и проверьте состояние функций. Если Apache продолжает держать старый процесс, перезапустите Python сайта в панели либо обратитесь в поддержку.

## Обновление и диагностика

Перед обновлением сделайте согласованный снимок базы из папки проекта.

```bash
.timeweb-venv/bin/python -m scripts.backup_local --db .timeweb-data/bizit.db
```

Обновите файлы проекта из Git, затем снова запустите `bash deploy/timeweb/install.sh https://example.ru`. Сайт использует прежнюю `.env` и прежнюю базу. Данные постоянно лежат в `bizit/.timeweb-data`, резервные копии — в `bizit/.local/backups`. Если уже работает существующий сайт, выделите Bizit отдельную папку и домен или поддомен.

Если `/api/health` вернул 500, проверьте Python 3.10 и Apache error_log в панели. Если зарегистрироваться удаётся только по одному адресу, сравните домен в браузере с `OAUTH_PUBLIC_ORIGIN`. Для медленных запросов проверьте HTTP-статус и тайм-аут в панели или у поддержки. [Логи на Timeweb](https://timeweb.com/ru/docs/virtualnyj-hosting/logi-i-statistika/poluchenie-logov/)
