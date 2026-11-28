# Деплой на VPS

Стенд — четыре контейнера под Docker Compose и Caddy перед ними. Caddy сам выпускает HTTPS-сертификат. Материалы задачи (руководства, карточки ТС, моки) сервер скачивает при старте по `MATERIALS_URL`, в git их нет.

## Что нужно

- VPS на Linux (Ubuntu 22.04/24.04): 4 ГБ RAM минимум, 20 ГБ диска, публичный IPv4. Бэкенд грузит модель эмбеддингов и строит индекс по PDF, на 2 ГБ памяти может не хватить.
- С сервера должны открываться `huggingface.co`, `openrouter.ai` и `disk.yandex.ru`. Проверка: `curl -sI https://huggingface.co | head -1`, то же для остальных.
- Открытые входящие порты 80 и 443. Порт 80 нужен для выпуска сертификата.
- Домен, указывающий на IP сервера. Без своего домена подойдёт `<IP через дефисы>.sslip.io`: для `203.0.113.10` это `203-0-113-10.sslip.io`, DNS настраивать не нужно.
- Ключ OpenRouter с лимитом расходов (настраивается в кабинете OpenRouter) и ссылка на материалы.

## 1. Подготовка сервера

```bash
curl -fsSL https://get.docker.com | sh
sudo ufw allow OpenSSH && sudo ufw allow 80,443/tcp && sudo ufw enable   # если используете ufw
```

Проверка: `docker compose version` показывает версию 2.x.

## 2. Код и настройки

```bash
git clone <ссылка на репозиторий> digital-mechanic && cd digital-mechanic
cp .env.example .env
nano .env
```

В `.env` задайте:

| Переменная | Значение |
|---|---|
| `DOMAIN` | домен без `https://`, например `203-0-113-10.sslip.io` |
| `MATERIALS_URL` | ссылка на материалы: публичная папка Яндекс Диска или прямая ссылка на архив |
| `OPENROUTER_API_KEY` | ключ OpenRouter |
| `ACCESS_CODE`, `CHIEF_ACCESS_CODE` | свои коды входа, разные, не `demo` |
| `DEMO_MODE` | `true` для показа стенда: ручной выбор проверки и сброс прогресса |

Остальные переменные (`LLM_MODEL`, `SUBSCRIPTION_LIMIT_USD` и т. д.) имеют значения по умолчанию. Файл `.env` не коммитьте: он в `.gitignore`. Строки `MOCK_DIR`, `MOCK_ML_URL`, `VEHICLES_PATH` и им подобные из `.env.example` деплою не нужны, `docker-compose.deploy.yml` их переопределяет.

## 3. Запуск

```bash
docker compose -f docker-compose.deploy.yml up -d --build
docker compose -f docker-compose.deploy.yml logs -f materials backend
```

Первый запуск занимает несколько минут: сборка образов, скачивание материалов (около 150 МБ), загрузка модели эмбеддингов, построение индекса. Готово, когда в логе бэкенда есть `Application startup complete`, а `docker compose -f docker-compose.deploy.yml ps` показывает `healthy` у бэкенда и моков.

## 4. Проверка

```bash
curl -s https://<DOMAIN>/api/health        # {"status":"ok"}
```

Откройте `https://<DOMAIN>` в браузере и войдите кодом `ACCESS_CODE`. Режим главного механика открывается по `CHIEF_ACCESS_CODE`. Проведите одну диагностику с вопросом по руководству: так проверяются и LLM, и поиск. Адрес `https://<DOMAIN>` — адрес стенда для заявки.

Если сертификат не выпустился, смотрите `docker compose -f docker-compose.deploy.yml logs caddy`. Частые причины: домен не указывает на IP сервера, закрыт порт 80 или 443. У `sslip.io` лимиты Let's Encrypt общие на все адреса: если упёрлись, используйте свой домен.

## Обслуживание

| Задача | Команда |
|---|---|
| Логи | `docker compose -f docker-compose.deploy.yml logs -f backend` |
| Обновить код | `git pull && docker compose -f docker-compose.deploy.yml up -d --build` |
| Применить правку `.env` или `config/` | `docker compose -f docker-compose.deploy.yml up -d --force-recreate backend` |
| Остановить | `docker compose -f docker-compose.deploy.yml stop` |
| Удалить стенд вместе с данными | `docker compose -f docker-compose.deploy.yml down -v` |

Контейнеры перезапускаются сами после перезагрузки сервера (`restart: unless-stopped`). Данные (база, индекс, загрузки, сертификаты, материалы) лежат в томах Docker и переживают обновление. `down -v` стирает их.

## Безопасность

- Наружу открыты только порты 80 и 443 (Caddy). Бэкенд, фронт и моки в интернет не публикуются.
- Ключ, коды и ссылку на материалы держите только в `.env` на сервере или в переменных окружения. Если ключ попал в коммит, отзовите его и выпустите новый: удаление из кода историю не чистит.
- Лимит расходов на ключ OpenRouter поставьте до публикации адреса. `SUBSCRIPTION_LIMIT_USD` ограничивает расходы приложения, но не заменяет лимит на ключе.
- Стенд должен работать до объявления результатов, не позднее 15.12.2026. После этого сервер можно удалить, а ключ отозвать.
