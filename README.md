# ydsync

Синхронизация файлов с Яндекс.Диска. Два скрипта для двусторонней синхронизации с поддержкой параллельной загрузки/выгрузки.

## Требования

- Python 3.11+

## Установка

Зависимости не требуются — используется только стандартная библиотека.

```powershell
# Просто скачайте нужные скрипты
```

## Использование

### Скачивание (checkout)

Копирует файлы из папки на Яндекс.Диск в локальную папку:

```powershell
python ydsync-checkout.py <yandex_disk_path> <local_directory> [options]
```

**Примеры:**

```powershell
# Базовое использование
python ydsync-checkout.py / ./backup --token YOUR_OAUTH_TOKEN

# Из файла с токеном
python ydsync-checkout.py /folder/subfolder ./backup --token-file token.txt

# Dry-run (проверка без скачивания)
python ydsync-checkout.py / ./backup --dry-run --verbose

# Многопоточное скачивание (8 потоков)
python ydsync-checkout.py / ./backup --token YOUR_TOKEN --threads 8

# С записью логов в файл
python ydsync-checkout.py / ./backup --token YOUR_TOKEN --log-file sync.log

# Принудительная синхронизация (перезапись и удаление «сирот»)
python ydsync-checkout.py / ./backup --token YOUR_TOKEN --force
```

### Загрузка (upload)

Копирует файлы из локальной папки на Яндекс.Диск:

```powershell
python ydsync-upload.py <local_directory> <yandex_disk_path> [options]
```

**Примеры:**

```powershell
# Базовое использование
python ydsync-upload.py ./backup / --token YOUR_OAUTH_TOKEN

# В подпапку
python ydsync-upload.py ./backup /folder/subfolder --token-file token.txt

# Dry-run (проверка без загрузки)
python ydsync-upload.py ./backup / --dry-run --verbose

# Многопоточная загрузка (8 потоков)
python ydsync-upload.py ./backup / --token YOUR_TOKEN --threads 8

# С записью логов в файл
python ydsync-upload.py ./backup / --token YOUR_TOKEN --log-file sync.log

# Принудительная синхронизация (перезапись и удаление «сирот»)
python ydsync-upload.py ./backup / --token YOUR_TOKEN --force
```

## Аргументы

| Аргумент | Описание |
|---|---|
| `disk_path` | Путь на Яндекс.Диске (например, `/` или `/folder/subfolder`) |
| `local_dir` | Локальная папка (для checkout — целевая, для upload — источник) |
| `--token` | OAuth-токен Яндекс.Диска |
| `--token-file` | Путь к файлу с OAuth-токеном |
| `--dry-run` | Показать, что будет сделано, без выполнения операций |
| `--verbose, -v` | Подробный вывод (уровень DEBUG) |
| `--log-file` | Путь к файлу для записи логов |
| `--threads` | Количество потоков для параллельной обработки (по умолчанию: 4) |
| `--force` | **checkout**: удалять локальные файлы, отсутствующие на диске; **upload**: перезаписывать облачные файлы и удалять сироты |

## Как получить OAuth-токен

1. Перейдите на [https://oauth.yandex.ru](https://oauth.yandex.ru)
2. Нажмите «Предоставить токен»
3. Разрешите доступ к «Disk API»
4. Скопируйте токен

## Особенности

- **Параллельная обработка** — файлы внутри каждой папки обрабатываются одновременно через `ThreadPoolExecutor`
- **Проверка актуальности** — файлы с совпадающим размером и датой модификации пропускаются
- **Сохранение дат** — оригинальная дата модификации файла восстанавливается после скачивания
- **Обработка ошибок** — ошибки отдельных файлов не останавливают синхронизацию
- **Список «сирот»** — в конце выводится список файлов, отсутствующих в одной из сторон (с `--force` удаляются)
- **Иммунитет к зависимостям** — используется только стандартная библиотека Python

## Вывод

После завершения выводится итоговая статистика:

```
============================================================
ИТОГИ СИНХРОНИЗАЦИИ
============================================================
  Файлов скачано:     42
  Файлов пропущено:   15
  Ошибок скачивания:  0
  Папок создано:      3
  Объём данных:       1.2 GB
============================================================
```
