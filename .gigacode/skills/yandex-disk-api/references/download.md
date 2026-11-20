# Скачивание файла с Диска

Двухэтапный процесс:

## Шаг 1: Получить URL для скачивания

**GET** `https://cloud-api.yandex.net/v1/disk/resources/download`

### Query-параметры
| Параметр | Обяз. | Описание |
|----------|-------|----------|
| `path` | Да | Путь к файлу (URL-encoded) |
| `fields` | Нет | Список свойств для ответа |

### Заголовок
```
Authorization: OAuth <token>
```

### Ответ (200 OK)
```json
{
  "href": "https://downloader.dst.yandex.ru/disk/...",
  "method": "GET",
  "templated": false
}
```

## Шаг 2: Скачать файл

**GET** на URL из `href`

- Тот же OAuth-токен, что и в запросе
- Ответ: `200 OK` с телом файла
- Или `302 Found` с `Location` → `*.storage.yandex.net`

### Ошибки
См. `references/response-objects.md#error` — полный список всех кодов API.
