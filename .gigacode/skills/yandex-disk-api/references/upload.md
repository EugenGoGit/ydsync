# Загрузка файла на Диск

Двухэтапный процесс:

## Шаг 1: Получить URL для загрузки

**GET** `https://cloud-api.yandex.net/v1/disk/resources/upload`

### Query-параметры
| Параметр | Обяз. | Описание |
|----------|-------|----------|
| `path` | Да | Путь к файлу (URL-encoded). Макс. длина имени: 255, пути: 32760 |
| `overwrite` | Нет | `false` (по умолчанию) — не перезаписывать; `true` — перезаписать |
| `fields` | Нет | Список свойств для ответа через запятую |

### Заголовок
```
Authorization: OAuth <token>
```

### Ответ (200 OK)
Возвращает `Link-upload` (`href`, `method`, `operation_id`). Schema: `references/response-objects.md#link-upload`.

> **Важно:** URL действует 30 минут.

## Шаг 2: Загрузить файл

**PUT** на URL из `href`

- Без OAuth-токена
- Ответ: `201 Created` при успехе
- `202 Accepted` — файл принят, но ещё не перенесён

### Ошибки загрузки
См. `references/response-objects.md#error` — полный список. Ключевые: 400, 401, 409, 413, 423, 429, 507.
