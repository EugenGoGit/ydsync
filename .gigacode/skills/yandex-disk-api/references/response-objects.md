# JSON-объекты в ответах API

## Resource — метаинформация о файле/папке

```json
{
  "name": "photo.png",
  "type": "file",
  "path": "disk:/folder/photo.png",
  "size": 34567,
  "mime_type": "image/png",
  "md5": "4334dc6379c8c95ddf11b8508cfea271",
  "created": "2014-04-21T14:57:13+04:00",
  "modified": "2014-04-21T14:57:14+04:00",
  "preview": "https://downloader.disk.yandex.ru/preview/...",
  "public_url": "https://yadi.sk/d/...",
  "public_key": "HQsmHLoeyBlJf8Eu1jlmzuU+ZaLkjPkgcvmokRUCIo8=",
  "custom_properties": {"foo": "1", "bar": "2"},
  "_embedded": { /* ResourceList */ }
}
```

| Поле | Описание |
|------|----------|
| `name` | Имя ресурса |
| `type` | `file` или `dir` |
| `path` | Полный путь (`disk:/...`) |
| `size` | Размер в байтах |
| `mime_type` | MIME-тип |
| `md5` | MD5-хэш (для файлов) |
| `created` | Дата создания (ISO 8601) |
| `modified` | Дата изменения (ISO 8601) |
| `preview` | Ссылка на превью (изображения) |
| `public_url` | Публичная ссылка |
| `public_key` | Ключ публикации |
| `custom_properties` | Кастомные свойства |
| `_embedded.items` | Содержимое папки (массив Resource) |

## ResourceList — список содержимого папки

```json
{
  "items": [ /* массив Resource */ ],
  "path": "disk:/folder",
  "limit": 20,
  "offset": 0,
  "total": 100,
  "sort": "name"
}
```

## Link — URL для операции

```json
{
  "href": "https://downloader.dst.yandex.ru/disk/...",
  "method": "GET",
  "templated": false
}
```

## Link-upload — URL для загрузки

```json
{
  "operation_id": "cbb77e87cc43bcdcdd2de397cd05b43368b9e2bda78eab1f94037c9c38a31e43",
  "href": "https://uploader1d.dst.yandex.net:443/upload-target/...",
  "method": "PUT",
  "templated": false
}
```

## Disk — данные о Диске

```json
{
  "trash_size": 4631577437,
  "total_space": 319975063552,
  "used_space": 26157681270,
  "system_folders": {
    "applications": "disk:/Приложения",
    "downloads": "disk:/Загрузки"
  }
}
```

## Operation — статус операции

```json
{
  "status": "success"
}
```

Значения: `success`, `failed`, `in-progress`

## Error — объект ошибки

```json
{
  "code": "BAD_REQUEST",
  "message": "Некорректные данные",
  "description": "Invalid path format"
}
```

### Коды ошибок
| Код HTTP | Код API | Описание |
|----------|---------|----------|
| 400 | `BAD_REQUEST` | Некорректные данные |
| 401 | `UNAUTHORIZED` | Не авторизован |
| 403 | `FORBIDDEN` | API недоступно / нет прав |
| 404 | `NOT_FOUND` | Ресурс не найден |
| 406 | `NOT_ACCEPTABLE` | Неверный формат |
| 409 | `CONFLICT` | Ресурс уже существует |
| 413 | `UPLOAD_FILE_SIZE_LIMIT_EXCEEDED` | Файл слишком большой |
| 423 | `LOCKED` | Технические работы |
| 429 | `TOO_MANY_REQUESTS` | Слишком много запросов |
| 500 | `INTERNAL_SERVER_ERROR` | Ошибка сервера |
| 503 | `SERVICE_UNAVAILABLE` | Сервис недоступен |
| 507 | `INSUFFICIENT_STORAGE` | Недостаточно места |
