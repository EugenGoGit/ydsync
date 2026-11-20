# Авторизация и базовые правила

## Базовый URL
- Хост: `cloud-api.yandex.net`
- Версия: `v1`
- Базовый путь: `https://cloud-api.yandex.net/v1/`

## Заголовки
- `Accept: application/json` — единственный поддерживаемый MIME-тип
- `Content-Type: application/json` — для запросов с телом
- `Authorization: OAuth <token>` — OAuth-токен для авторизации

## OAuth-токен
1. Создайте OAuth-приложение на https://oauth.yandex.ru/
2. Права доступа:
   - `cloud_api:disk.write` — Запись в любом месте на Диске
   - `cloud_api:disk.read` — Чтение всего Диска
   - `cloud_api:disk.app_folder` — Доступ к папке приложения на Диске
   - `cloud_api:disk.info` — Доступ к информации о Диске
3. Получите токен: `https://oauth.yandex.ru/authorize?response_type=token&client_id=<ClientID>`
4. Передавайте токен в заголовке: `Authorization: OAuth 0c4181a7c2cf4521964a72ff57a34a07`

## Пути
- Корневой каталог: `/` или `disk:/`
- Папка приложения: `app:/`
- Корзина: `trash:/`
- Пути в URL нужно кодировать (URL-encode)
