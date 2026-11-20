# Операции с файлами и папками

## Метаинформация о ресурсе

**GET** `https://cloud-api.yandex.net/v1/disk/resources`

### Query-параметры
| Параметр | Обяз. | Описание |
|----------|-------|----------|
| `path` | Да | Путь к ресурсу (URL-encoded) |
| `fields` | Нет | Свойства для ответа (через запятую, вложенные — через точку) |
| `limit` | Нет | Лимит элементов (по умолч. 20) |
| `offset` | Нет | Смещение |
| `sort` | Нет | Поле сортировки: `name`, `created`, `modified`, `size`. `-name` — обратный порядок |
| `preview_size` | Нет | Размер превью: `S`, `M`, `L`, `XL`, `XXL`, `XXXL` или `120x240` |
| `preview_crop` | Нет | `true`/`false` — обрезать превью |

### Ответ
Возвращает `Resource` (для файла) или `Resource` + `_embedded.items` (для папки). Полный schema: `references/response-objects.md#resource`.

> Папки всегда возвращаются перед файлами в `_embedded.items`.

---

## Создание папки

**PUT** `https://cloud-api.yandex.net/v1/disk/resources`

### Query-параметры
| Параметр | Обяз. | Описание |
|----------|-------|----------|
| `path` | Да | Полный путь к новой папке (URL-encoded) |

### Заголовок
```
Content-Type: application/json
Authorization: OAuth <token>
```

### Ответ
`201 Created` — папка создана

---

## Копирование

**POST** `https://cloud-api.yandex.net/v1/disk/resources/copy`

### Query-параметры
| Параметр | Обяз. | Описание |
|----------|-------|----------|
| `path` | Да | Путь к источнику |
| `target` | Да | Путь к месту назначения (URL-encoded) |
| `overwrite` | Нет | `true` — перезаписать, если существует |
| `parent_folder` | Нет | ID родительской папки (для `target` без `parent_folder_path`) |
| `parent_folder_path` | Нет | Путь к родительской папке (для `target` без `parent_folder`) |

### Заголовок
```
Content-Type: application/json
Authorization: OAuth <token>
```

### Ответ
`200 OK` с `Operation` (статус: `in-progress` → `success`/`failed`). Проверить: **GET** `/v1/disk/operations/{id}`.

---

## Перемещение

**POST** `https://cloud-api.yandex.net/v1/disk/resources/move`

### Query-параметры
| Параметр | Обяз. | Описание |
|----------|-------|----------|
| `path` | Да | Путь к перемещаемому ресурсу |
| `target` | Да | Новый путь (URL-encoded) |
| `overwrite` | Нет | `true` — перезаписать |
| `parent_folder` | Нет | ID родительской папки |
| `parent_folder_path` | Нет | Путь к родительской папке |

### Заголовок
```
Content-Type: application/json
Authorization: OAuth <token>
```

### Ответ
`200 OK` с `Operation` (статус: `in-progress` → `success`/`failed`)

---

## Удаление

**DELETE** `https://cloud-api.yandex.net/v1/disk/resources`

### Query-параметры
| Параметр | Обяз. | Описание |
|----------|-------|----------|
| `path` | Да | Путь к удаляемому ресурсу (URL-encoded) |
| `permanent` | Нет | `true` — удалить навсегда (без корзины) |

### Заголовок
```
Authorization: OAuth <token>
```

### Ответ
- `200 OK` — объект удалён
- Для непустых папок: `200 OK` с `Operation` (асинхронное удаление)

---

## Корзина

### Список элементов в корзине
**GET** `https://cloud-api.yandex.net/v1/disk/trash/resources`

Те же query-параметры, что и для метаинформации.

### Восстановление из корзины
**POST** `https://cloud-api.yandex.net/v1/disk/trash/resources/restore`

| Параметр | Обяз. | Описание |
|----------|-------|----------|
| `path` | Да | Путь к ресурсу в корзине |
| `restore_path` | Нет | Путь восстановления (по умолчанию — на старое место) |

### Очистка корзины
**DELETE** `https://cloud-api.yandex.net/v1/disk/trash`

### Восстановление из корзины (альтернативный способ)
**POST** `https://cloud-api.yandex.net/v1/disk/trash/restore`

| Параметр | Обяз. | Описание |
|----------|-------|----------|
| `path` | Да | Путь к ресурсу в корзине |

---

## Данные о Диске

**GET** `https://cloud-api.yandex.net/v1/disk/`

### Ответ
Возвращает `Disk` (trash_size, total_space, used_space, system_folders). Schema: `references/response-objects.md#disk`.

---

## Плоский список всех файлов

**GET** `https://cloud-api.yandex.net/v1/disk/resources/files`

Возвращает все файлы на Диске в алфавитном порядке (без учёта структуры папок).

### Query-параметры
| Параметр | Обяз. | Описание |
|----------|-------|----------|
| `limit` | Нет | Количество файлов (по умолч. 20) |
| `offset` | Нет | Смещение |
| `media_type` | Нет | Фильтр по типу: `audio`, `video`, `image`, `document`, `compressed` и др. |
| `fields` | Нет | Свойства для ответа |
| `preview_size` | Нет | Размер превью |

---

## Публичные файлы

### Публикация
**POST** `https://cloud-api.yandex.net/v1/disk/resources/publish`

| Параметр | Обяз. | Описание |
|----------|-------|----------|
| `path` | Да | Путь к файлу/папке |

Ответ: `{"public_url": "https://yadi.sk/d/..."}`

### Отмена публикации
**DELETE** `https://cloud-api.yandex.net/v1/disk/resources/unpublish`

| Параметр | Обяз. | Описание |
|----------|-------|----------|
| `path` | Да | Путь к опубликованному файлу/папке |

### Метаинформация публичного ресурса
**GET** `https://cloud-api.yandex.net/v1/disk/resources?path=/&public_key=<ключ>`
