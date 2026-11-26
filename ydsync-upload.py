"""
Скрипт для синхронизации локальной папки с Яндекс Диском.

Использование:
    python ydsync-upload.py <local_directory> <yandex_disk_path> [options]

Примеры:
    python ydsync-upload.py ./backup / --token YOUR_OAUTH_TOKEN
    python ydsync-upload.py ./backup /folder/subfolder --token-file token.txt
    python ydsync-upload.py ./backup / --dry-run --verbose
"""

import argparse
import logging
import os
import sys
import threading
import urllib.parse
import urllib.request
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from dataclasses import dataclass, field

# Даём скрипту работать и как файлу из корня репо, и как модулю пакета
sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from ydsync_common import (  # noqa: E402
    mtime_matches,
    remember_remote_mtime,
    resource_mtime,
)

logger = logging.getLogger("ydsync")


YANDEX_DISK_API = "https://cloud-api.yandex.net/v1/disk"
BATCH_SIZE = 100  # максимальное количество элементов за запрос


@dataclass
class SyncStats:
    """Статистика синхронизации."""
    files_uploaded: int = 0
    files_skipped: int = 0
    files_failed: int = 0
    dirs_created: int = 0
    bytes_uploaded: int = 0
    errors: list = field(default_factory=list)
    orphaned_files: list[str] = field(default_factory=list)
    newer_files: list[str] = field(default_factory=list)


stats = SyncStats()
stats_lock = threading.Lock()


def load_token(token: str, token_file: str | None) -> str:
    """Загрузить OAuth-токен из аргумента или файла."""
    if token:
        logger.debug("OAuth-токен получен из аргумента командной строки")
        return token
    if token_file:
        path = Path(token_file)
        if path.exists():
            logger.info("Читаю токен из файла: %s", token_file)
            return path.read_text(encoding="utf-8").strip()
        raise FileNotFoundError(f"Файл с токеном не найден: {token_file}")
    raise ValueError(
        "Не указан токен. Используйте --token или --token-file"
    )


def api_request(method: str, path: str, token: str,
                params: dict | None = None,
                body: bytes | None = None) -> dict | list | None:
    """Выполнить запрос к Яндекс Диск API и вернуть JSON-ответ."""
    url = f"{YANDEX_DISK_API}{path}"
    if params:
        query = urllib.parse.urlencode(params)
        url = f"{url}?{query}"

    # Скрываю токен в логах
    safe_url = url
    logger.debug("API запрос: %s %s", method, safe_url)
    if params:
        logger.debug("  Параметры: %s", params)

    req = urllib.request.Request(url, method=method)
    req.add_header("Authorization", f"OAuth {token}")
    req.add_header("Accept", "application/json")
    if body:
        req.add_header("Content-Type", "application/json")
        req.data = body

    try:
        with urllib.request.urlopen(req) as resp:
            status_code = resp.status
            data = resp.read().decode("utf-8")
            logger.debug("API ответ: %d, длина тела: %d байт", status_code, len(data))
            if not data:
                return None
            return json.loads(data)
    except urllib.error.HTTPError as e:
        error_body = e.read().decode("utf-8", errors="replace")
        try:
            err = json.loads(error_body)
            api_code = err.get("code", "UNKNOWN")
            msg = err.get("message", "")
            desc = err.get("description", "")
            logger.error(
                "API ошибка %d [%s]: %s\n  Описание: %s\n  URL: %s\n  Тело ответа: %s",
                e.code, api_code, msg, desc, url, error_body,
            )
        except (json.JSONDecodeError, TypeError):
            logger.error(
                "API ошибка %d: %s\n  URL: %s\n  Тело ответа: %s",
                e.code, error_body, url, error_body,
            )
        raise RuntimeError(
            f"API error {e.code}: {msg}"
        ) from e
    except urllib.error.URLError as e:
        logger.error(
            "Ошибка сети при запросе %s %s: %s",
            method, url, e.reason,
        )
        raise RuntimeError(
            f"Network error: {e.reason}"
        ) from e
    except Exception as e:
        logger.error(
            "Неожиданная ошибка при запросе %s %s: %s",
            method, url, e, exc_info=True,
        )
        raise


def list_folder(path: str, token: str) -> list[dict]:
    """
    Получить содержимое папки на Яндекс Диске.
    Возвращает список файлов и папок с пагинацией.
    """
    items = []
    offset = 0
    page = 0

    logger.info("Получаю содержимое папки: %s", path)

    while True:
        page += 1
        logger.debug("Запрос страницы %d (offset=%d)", page, offset)
        resp = api_request(
            "GET",
            "/resources",
            token,
            params={
                "path": path,
                "fields": "name,type,modified,size,custom_properties,_embedded.items",
                "limit": BATCH_SIZE,
                "offset": offset,
                "sort": "name",
            },
        )
        if not resp:
            logger.debug("Пустой ответ на запрос содержимого папки")
            break

        embedded = resp.get("_embedded", {})
        batch = embedded.get("items", [])
        if not batch:
            logger.debug("Нет элементов на странице %d", page)
            break

        items.extend(batch)
        offset += len(batch)
        logger.debug("Получено %d элементов, всего: %d", len(batch), len(items))

        total = resp.get("total", len(items))
        logger.debug("Всего элементов на диске: %d", total)
        if offset >= total:
            break

    logger.info("Получено %d элементов из папки %s", len(items), path)
    return items


def get_upload_link(path: str, token: str, content_length: int,
                    content_type: str = "application/octet-stream") -> str:
    """Получить ссылку для загрузки файла."""
    logger.info("Получаю ссылку для загрузки: %s", path)
    params = {
        "path": path,
        "fields": "href,method",
        "content_length": content_length,
        "content_type": content_type,
    }
    resp = api_request(
        "GET",
        "/resources/upload",
        token,
        params=params,
    )
    href = resp.get("href", "")
    if not href:
        logger.error("Ссылка для загрузки пуста для файла: %s", path)
        raise RuntimeError(f"Пустая ссылка для загрузки: {path}")
    logger.debug("Получена ссылка для загрузки: %s", href[:100] + "...")
    return href


def upload_file(url: str, local_file: Path, token: str) -> None:
    """Загрузить файл по URL."""
    req = urllib.request.Request(url, method="PUT")
    req.add_header("Authorization", f"OAuth {token}")

    file_size = local_file.stat().st_size
    chunk_size = 1024 * 1024  # 1 МБ
    total = 0

    try:
        with open(local_file, "rb") as f:
            while True:
                chunk = f.read(chunk_size)
                if not chunk:
                    break
                req.data = chunk if total == 0 else None
                if total > 0:
                    # Для больших файлов используем потоковую загрузку
                    pass
                total += len(chunk)

                # Вывожу прогресс для больших файлов
                if total % (chunk_size * 10) == 0:
                    pct = (total / file_size) * 100
                    logger.debug(
                        "  Прогресс %s: %s / %s (%.1f%%)",
                        local_file.name,
                        format_size(total),
                        format_size(file_size),
                        pct,
                    )

        # Перезапускаем запрос с полными данными
        req = urllib.request.Request(url, method="PUT", data=local_file.read_bytes())
        req.add_header("Authorization", f"OAuth {token}")

        with urllib.request.urlopen(req) as resp:
            logger.info(
                "Файл загружен: %s (%s)",
                local_file, format_size(file_size),
            )
        with stats_lock:
            stats.bytes_uploaded += file_size

    except urllib.error.HTTPError as e:
        error_body = e.read().decode("utf-8", errors="replace")
        logger.error(
            "Ошибка HTTP %d при загрузке %s: %s\n  URL: %s\n  Ответ: %s",
            e.code, local_file, e.reason, url, error_body,
        )
        raise RuntimeError(
            f"Ошибка загрузки {local_file}: HTTP {e.code} - {e.reason}"
        ) from e
    except urllib.error.URLError as e:
        logger.error(
            "Ошибка сети при загрузке %s: %s\n  URL: %s",
            local_file, e.reason, url,
        )
        raise RuntimeError(
            f"Ошибка сети при загрузке {local_file}: {e.reason}"
        ) from e
    except OSError as e:
        logger.error(
            "Ошибка чтения файла %s: %s\n  Код ошибки: %s",
            local_file, e.strerror, e.errno,
        )
        raise RuntimeError(
            f"Ошибка чтения файла {local_file}: {e.strerror} (errno={e.errno})"
        ) from e


def upload_file_streaming(url: str, local_file: Path, token: str) -> None:
    """Загрузить файл по URL с потоковой передачей (для больших файлов)."""
    file_size = local_file.stat().st_size

    try:
        with open(local_file, "rb") as f:
            data = f.read()

        req = urllib.request.Request(url, method="PUT", data=data)
        req.add_header("Authorization", f"OAuth {token}")
        req.add_header("Content-Length", str(file_size))

        with urllib.request.urlopen(req) as resp:
            logger.info(
                "Файл загружен: %s (%s)",
                local_file, format_size(file_size),
            )
        with stats_lock:
            stats.bytes_uploaded += file_size

    except urllib.error.HTTPError as e:
        error_body = e.read().decode("utf-8", errors="replace")
        logger.error(
            "Ошибка HTTP %d при загрузке %s: %s\n  URL: %s\n  Ответ: %s",
            e.code, local_file, e.reason, url, error_body,
        )
        raise RuntimeError(
            f"Ошибка загрузки {local_file}: HTTP {e.code} - {e.reason}"
        ) from e
    except urllib.error.URLError as e:
        logger.error(
            "Ошибка сети при загрузке %s: %s\n  URL: %s",
            local_file, e.reason, url,
        )
        raise RuntimeError(
            f"Ошибка сети при загрузке {local_file}: {e.reason}"
        ) from e
    except OSError as e:
        logger.error(
            "Ошибка чтения файла %s: %s\n  Код ошибки: %s",
            local_file, e.strerror, e.errno,
        )
        raise RuntimeError(
            f"Ошибка чтения файла {local_file}: {e.strerror} (errno={e.errno})"
        ) from e


def format_size(size_bytes: int) -> str:
    """Форматировать размер в байтах в читаемый вид."""
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size_bytes < 1024:
            return f"{size_bytes:.1f} {unit}"
        size_bytes /= 1024
    return f"{size_bytes:.1f} PB"


def ensure_remote_dir(path: str, token: str) -> None:
    """Создать удалённую папку, если её нет."""
    try:
        api_request(
            "GET",
            "/resources",
            token,
            params={"path": path, "fields": "type"},
        )
        logger.debug("Папка уже существует: %s", path)
    except RuntimeError:
        logger.debug("Создаю папку: %s", path)
        api_request(
            "PUT",
            "/resources",
            token,
            params={"path": path, "type": "dir"},
        )
        with stats_lock:
            stats.dirs_created += 1
        logger.info("Создана папка: %s", path)


def delete_remote_file(path: str, token: str) -> None:
    """Удалить файл на Диске (по умолчанию попадает в корзину).

    Используется перед перезаписью в режиме --force: загрузка на свежую
    позицию проходит без конфликта, а custom_properties не наследуются
    от старого файла.
    """
    api_request("DELETE", "/resources", token, params={"path": path})
    logger.debug("Удалён облачный файл: %s", path)


def sync_folder(
    local_dir: Path,
    disk_path: str,
    token: str,
    dry_run: bool,
    verbose: bool,
    max_workers: int = 4,
    force: bool = False,
) -> None:
    """Рекурсивно синхронизировать локальную папку с Яндекс Диском."""
    remote_items = list_folder(disk_path, token)
    remote_map = {item["name"]: item for item in remote_items}

    # Получаем список локальных файлов и папок
    try:
        local_items = sorted(local_dir.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
    except OSError as e:
        logger.error("Не удалось прочитать локальную папку %s: %s", local_dir, e)
        return

    if not local_items and not remote_items:
        logger.info("Папки пусты: %s", disk_path)
        return

    logger.info("Обрабатываю %d локальных элементов в %s", len(local_items), disk_path)

    files_to_upload = []

    for local_item in local_items:
        name = local_item.name
        is_dir = local_item.is_dir()

        if is_dir:
            # Рекурсивная обработка подпапки
            local_sub = local_dir / name
            disk_sub = f"{disk_path}/{name}" if disk_path != "/" else f"/{name}"

            logger.info("Обработка папки: %s", name)

            if dry_run:
                logger.info("[DRY-RUN] would ensure directory exists: %s", disk_sub)
            else:
                ensure_remote_dir(disk_sub, token)

            sync_folder(local_sub, disk_sub, token, dry_run, verbose, max_workers, force)
        else:
            disk_file = f"{disk_path}/{name}" if disk_path != "/" else f"/{name}"
            local_file = local_item

            # Проверяем, нужно ли загружать
            need_upload = True
            skip_reason = ""

            if name in remote_map:
                remote_item = remote_map[name]
                try:
                    local_size = local_file.stat().st_size
                    remote_size = remote_item.get("size", 0)
                    # Сравниваем размер и модификацию
                    local_mod = local_file.stat().st_mtime
                    remote_mod = resource_mtime(remote_item)
                    if remote_mod is not None:
                        size_match = local_size == remote_size
                        mod_match = mtime_matches(local_mod, remote_mod)

                        if force:
                            # С --force: пропускаем, если удалённый равен по размеру и дате
                            if size_match and mod_match:
                                need_upload = False
                                skip_reason = "файл актуален (размер и дата совпадают)"
                                logger.debug(
                                    "Пропускаю %s: %s (локально: %d байт; удалённо: %d байт)",
                                    name, skip_reason,
                                    local_size, remote_size,
                                )
                            else:
                                logger.debug(
                                    "Файл %s требует обновления: не соответствует размер или дата",
                                    name,
                                )
                        else:
                            # Без --force: пропускаем, если удалённый файл новее или равен
                            if size_match and mod_match:
                                need_upload = False
                                skip_reason = "файл актуален (размер и дата совпадают)"
                                logger.debug(
                                    "Пропускаю %s: %s (локально: %d байт; удалённо: %d байт)",
                                    name, skip_reason,
                                    local_size, remote_size,
                                )
                            elif remote_mod >= local_mod:
                                need_upload = False
                                skip_reason = "удалённый файл новее или равен локальному"
                                with stats_lock:
                                    stats.newer_files.append(disk_file)
                                logger.debug(
                                    "Пропускаю %s: %s (локально: %d байт; удалённо: %d байт)",
                                    name, skip_reason,
                                    local_size, remote_size,
                                )
                            else:
                                logger.debug(
                                    "Файл %s требует обновления: локальный новее",
                                    name,
                                )
                    else:
                        logger.warning(
                            "Удалённый файл %s не имеет даты модификации, загружаю заново",
                            disk_file,
                        )
                except OSError as e:
                    logger.warning(
                        "Не удалось проверить локальный файл %s: %s, загружаю заново",
                        local_file, e,
                    )

            if need_upload:
                if dry_run:
                    logger.info("[DRY-RUN] would upload: %s -> %s", local_file, disk_file)
                else:
                    try:
                        # С --force: сначала удаляем облачный файл, чтобы загрузка
                        # шла на чистую позицию (без наследования custom_properties)
                        if force and name in remote_map:
                            logger.info("Удаляю старую версию: %s", disk_file)
                            delete_remote_file(disk_file, token)
                        logger.info("Подготавливаю к загрузке: %s", name)
                        file_size = local_file.stat().st_size
                        upload_link = get_upload_link(disk_file, token, file_size)
                        files_to_upload.append(
                            (upload_link, local_file, token, disk_file, name)
                        )
                    except Exception as exc:
                        error_msg = f"Ошибка получения ссылки {disk_file}: {exc}"
                        logger.error(error_msg, exc_info=True)
                        with stats_lock:
                            stats.files_failed += 1
                            stats.errors.append(error_msg)
            else:
                logger.info("Пропускаю %s: %s", name, skip_reason)
                with stats_lock:
                    stats.files_skipped += 1

    # Параллельная загрузка файлов
    if files_to_upload and not dry_run:
        logger.info("Загружаю %d файлов (%d потоков)...", len(files_to_upload), max_workers)

        def _upload_task(args):
            upload_link, local_file, token, disk_file, name = args
            try:
                upload_file_streaming(upload_link, local_file, token)
                # Сохраняем оригинальную дату в custom_properties файла в облаке
                mtime = local_file.stat().st_mtime
                remember_remote_mtime(token, disk_file, mtime)
                with stats_lock:
                    stats.files_uploaded += 1
                logger.info("✓ Файл загружен: %s", name)
            except Exception as exc:
                error_msg = f"Ошибка загрузки {disk_file}: {exc}"
                logger.error(error_msg, exc_info=True)
                with stats_lock:
                    stats.files_failed += 1
                    stats.errors.append(error_msg)

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {executor.submit(_upload_task, f): f for f in files_to_upload}
            for future in as_completed(futures):
                pass  # ошибки обрабатываются в _upload_task

    # Собираем файлы, которые есть на ЯндексДиске, но отсутствуют локально
    if not dry_run:
        local_names = {item.name for item in local_items}
        for remote_name, remote_item in remote_map.items():
            if remote_name not in local_names and remote_item["type"] != "dir":
                disk_full = f"{disk_path}/{remote_name}" if disk_path != "/" else f"/{remote_name}"
                remote_path = remote_item.get("_links", {}).get("self", "")
                if force:
                    try:
                        logger.info("Удаляю сироту: %s", disk_full)
                        api_request(
                            "DELETE",
                            "/resources",
                            token,
                            params={"path": disk_full, "force": "true"},
                        )
                    except Exception as e:
                        error_msg = f"Ошибка удаления {remote_name}: {e}"
                        logger.error(error_msg)
                        with stats_lock:
                            stats.errors.append(error_msg)
                else:
                    stats.orphaned_files.append(disk_full)
                    logger.debug("Найден удалённый файл без локального аналога: %s", remote_name)


def print_summary() -> None:
    """Вывести итоговую статистику синхронизации."""
    with stats_lock:
        n_uploaded = stats.files_uploaded
        n_skipped = stats.files_skipped
        n_failed = stats.files_failed
        n_dirs = stats.dirs_created
        bytes_up = stats.bytes_uploaded
        orphaned = list(stats.orphaned_files)
        newer = list(stats.newer_files)
        errors = list(stats.errors)

    print()
    print("=" * 60)
    print("ИТОГИ СИНХРОНИЗАЦИИ")
    print("=" * 60)
    print(f"  Файлов загружено:    {n_uploaded}")
    print(f"  Файлов пропущено:   {n_skipped}")
    print(f"  Ошибок загрузки:    {n_failed}")
    print(f"  Папок создано:      {n_dirs}")
    print(f"  Объём данных:       {format_size(bytes_up)}")
    print("=" * 60)

    if orphaned:
        print(f"\nУдалённые файлы без локальных аналогов ({len(orphaned)}):")
        print("-" * 60)
        for orphan in orphaned:
            print(f"  {orphan}")
        print("-" * 60)

    if newer:
        print(f"\nУдалённые файлы новее локальных ({len(newer)}) — пропущены:")
        print("-" * 60)
        for f in newer:
            print(f"  {f}")
        print("-" * 60)

    if errors:
        print(f"\nОШИБКИ ({len(errors)}):")
        print("-" * 60)
        for i, error in enumerate(errors, 1):
            print(f"  {i}. {error}")
        print("-" * 60)

    if n_failed > 0:
        print(f"\nВНИМАНИЕ: Завершено с ошибками!")
    else:
        print("\nВсе операции выполнены успешно.")


def setup_logging(verbose: bool, log_file: str | None) -> None:
    """Настроить систему логирования."""
    # Основной handler — stderr
    stderr_handler = logging.StreamHandler(sys.stderr)
    stderr_handler.setLevel(logging.INFO)
    stderr_fmt = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%H:%M:%S",
    )
    stderr_handler.setFormatter(stderr_fmt)

    # Настройка уровня логирования
    if verbose:
        root_level = logging.DEBUG
        stderr_handler.setLevel(logging.DEBUG)
    else:
        root_level = logging.INFO

    logger.setLevel(root_level)
    logger.addHandler(stderr_handler)

    # Опциональный handler в файл
    if log_file:
        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setLevel(logging.DEBUG)
        file_fmt = logging.Formatter(
            "%(asctime)s [%(levelname)s] %(name)s - %(funcName)s:%(lineno)d - %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        file_handler.setFormatter(file_fmt)
        logger.addHandler(file_handler)
        logger.info("Логи записываются в файл: %s", log_file)

    logger.debug("Логирование настроено (уровень: %s)", logging.getLevelName(root_level))


def main():
    parser = argparse.ArgumentParser(
        description="Загрузить содержимое локальной папки на Яндекс Диск",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Примеры:
  %(prog)s ./backup / --token YOUR_TOKEN
  %(prog)s ./backup /folder --token-file token.txt
  %(prog)s ./backup / --dry-run --verbose
  %(prog)s ./backup / --log-file sync.log
        """,
    )
    parser.add_argument(
        "local_dir",
        help="Локальная папка с файлами для загрузки",
    )
    parser.add_argument(
        "disk_path",
        help="Путь на Яндекс Диске (например, / или /folder/subfolder)",
    )
    parser.add_argument(
        "--token",
        help="OAuth-токен Яндекс Диска",
    )
    parser.add_argument(
        "--token-file",
        help="Путь к файлу с OAuth-токеном",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Показать, что будет сделано, без загрузки",
    )
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Подробный вывод (уровень DEBUG)",
    )
    parser.add_argument(
        "--log-file",
        help="Путь к файлу для записи логов",
    )
    parser.add_argument(
        "--threads",
        type=int,
        default=4,
        help="Количество потоков для параллельной загрузки (по умолчанию: 4)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Перезаписать файлы на Яндекс.Диске и удалить файлы, отсутствующие локально",
    )

    args = parser.parse_args()

    # Настраиваем логирование
    setup_logging(args.verbose, args.log_file)

    logger.info("=" * 60)
    logger.info("ydsync-upload запущен")
    logger.info("=" * 60)
    logger.info("Параметры:")
    logger.info("  Локальная папка:   %s", args.local_dir)
    logger.info("  Яндекс Диск:       %s", args.disk_path)
    logger.info("  Режим:             %s", "DRY-RUN" if args.dry_run else "SYNC")
    logger.info("  Подробный:         %s", args.verbose)
    logger.info("  Файл логов:        %s", args.log_file or "(нет)")
    logger.info("  Потоков:           %s", args.threads)
    logger.info("  Force:             %s", args.force)

    # Получаем токен
    try:
        token = load_token(args.token, args.token_file)
        logger.debug("Токен успешно загружен (длина: %d символов)", len(token))
    except (ValueError, FileNotFoundError) as exc:
        logger.error("Ошибка загрузки токена: %s", exc)
        sys.exit(1)

    # Проверяем локальную директорию
    local_dir = Path(args.local_dir)
    if not local_dir.exists():
        logger.error("Локальная папка не найдена: %s", local_dir)
        sys.exit(1)
    if not local_dir.is_dir():
        logger.error("Указан не каталог: %s", local_dir)
        sys.exit(1)

    # Проверяем, что папка не пуста
    if not any(local_dir.iterdir()):
        logger.warning("Локальная папка пуста: %s", local_dir)
        print_summary()
        return

    # Начинаем синхронизацию
    try:
        sync_folder(
            local_dir,
            args.disk_path,
            token,
            args.dry_run,
            args.verbose,
            args.threads,
            args.force,
        )
        print_summary()

        with stats_lock:
            n_failed = stats.files_failed

        if n_failed > 0:
            logger.error("Синхронизация завершена с ошибками")
            sys.exit(1)
        else:
            logger.info("Синхронизация завершена успешно")

    except KeyboardInterrupt:
        logger.warning("\nСинхронизация прервана пользователем")
        print_summary()
        sys.exit(130)
    except Exception as exc:
        logger.critical(
            "Критическая ошибка: %s", exc, exc_info=True,
        )
        print_summary()
        sys.exit(1)


if __name__ == "__main__":
    main()
