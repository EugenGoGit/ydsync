---
name: yandex-disk-api
description: Skill для работы с REST API ЯндексДиска (cloud-api.yandex.net). Используй при разработке любой функциональности, связанной с загрузкой, скачиванием, копированием, перемещением, удалением файлов на ЯндексДиске, управлением папками, работой с корзиной и публичным доступом. Триггер: упоминания ЯндексДиска, yandex disk, cloud-api.yandex.net, загрузка/скачивание файлов с Диска, синхронизация с ЯндексДиском.
---

# Яндекс Диск REST API
https://yandex.ru/dev/yandex-360/disk/rest/ru/

## Быстрый старт

### 1. Авторизация
Все запросы (кроме публичных) требуют OAuth-токен:
```
Authorization: OAuth <token>
```
Права: `cloud_api:disk.read`, `cloud_api:disk.write`, `cloud_api:disk.info`

### 2. Базовый URL
```
https://cloud-api.yandex.net/v1/
```

### 3. Заголовки
```
Accept: application/json
Content-Type: application/json
```

## Ключевые endpoints

> Подробные URL и параметры: `references/operations.md`

### Метаинформация
**GET** `/v1/disk/resources?path=<path>` — файл/папка + `_embedded.items`

### Загрузка
**GET** `/v1/disk/resources/upload?path=<path>` → **PUT** `<href>` — URL на 30 мин

### Скачивание
**GET** `/v1/disk/resources/download?path=<path>` → **GET** `<href>`

### CRUD
- **PUT** `/v1/disk/resources?path=<path>` — создать папку
- **POST** `/v1/disk/resources/copy?path=<src>&target=<dst>` — копировать
- **POST** `/v1/disk/resources/move?path=<src>&target=<dst>` — переместить
- **DELETE** `/v1/disk/resources?path=<path>` — удалить

### Корзина
- **GET** `/v1/disk/trash/resources` — список
- **POST** `/v1/disk/trash/restore?path=<path>` — восстановить
- **DELETE** `/v1/disk/trash` — очистить

### Прочее
- **GET** `/v1/disk/` — данные о Диске
- **POST/DELETE** `/v1/disk/resources/{publish,unpublish}?path=<path>` — публичные ссылки
- **GET** `/v1/disk/resources/files` — плоский список всех файлов

## Паттерны работы

- **Загрузка:** GET `/upload` → PUT `<href>` → GET `/resources` для проверки
- **Скачивание:** GET `/download` → GET `<href>` (или 302 → `*.storage.yandex.net`)
- **Пагинация:** `limit` (default 20) + `offset`, сортировка: `sort=name` / `sort=-name`
- **Операции:** copy/move/delete возвращают `Operation` — проверяй через `/operations/{id}`

## Форматы путей
- Абсолютный: `/folder/subfolder/file.txt` или `disk:/folder/subfolder/file.txt`
- Папка приложения: `app:/`
- Корзина: `trash:/file.txt`
- Пути в URL — URL-encoded

## Важные детали
- `_embedded.items` всегда содержит папки перед файлами
- `limit` по умолчанию = 20, `offset` для пагинации
- `sort=-name` — обратный порядок сортировки
- `preview_size`: `S`(150px), `M`(300px), `L`(500px), `XL`(800px), `XXL`(1024px), `XXXL`(1280px)
- `custom_properties` — только строки `key:value`
- `size` в байтах, даты в ISO 8601
- Макс. длина имени файла: 255, пути: 32760

## Ссылки
- `references/auth.md` — OAuth, базовые URL
- `references/upload.md` — загрузка файлов
- `references/download.md` — скачивание файлов
- `references/operations.md` — CRUD, корзина, публичные ссылки
- `references/response-objects.md` — JSON-структуры, коды ошибок
- Полная документация: https://yandex.ru/dev/yandex-360/disk/rest/
