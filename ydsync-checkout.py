"""
Скрипт для синхронизации содержимого Яндекс Диска с локальной папкой.

Использование:
    python ydsync-checkout.py <yandex_disk_path> <local_directory> [options]

Примеры:
    python ydsync-checkout.py / ./backup --token YOUR_OAUTH_TOKEN
    python ydsync-checkout.py /folder/subfolder ./backup --token-file token.txt
    python ydsync-checkout.py / ./backup --dry-run --verbose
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
    resource_mtime,
    set_local_mtime,
)

logger = logging.getLogger("ydsync")


YANDEX_DISK_API = "https://cloud-api.yandex.net/v1/disk"
BATCH_SIZE = 100  # максимальное количество элементов за запрос


@dataclass
class SyncStats:
    """Статистика синхронизации."""
    files_downloaded: int = 0
    files_skipped: int = 0
    files_failed: int = 0
    dirs_created: int = 0
    bytes_downloaded: int = 0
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


def get_download_link(path: str, token: str) -> str:
    """Получить ссылку для скачивания файла."""
    logger.info("Получаю ссылку для скачивания: %s", path)
    resp = api_request(
        "GET",
        "/resources/download",
        token,
        params={"path": path, "fields": "href,method"},
    )
    href = resp.get("href", "")
    if not href:
        logger.error("Ссылка для скачивания пуста для файла: %s", path)
        raise RuntimeError(f"Пустая ссылка для скачивания: {path}")
    logger.debug("Получена ссылка для скачивания: %s", href[:100] + "...")
    return href


def download_file(url: str, dest: Path, token: str, origin_mtime: float | None = None) -> None:
    """Скачать файл по URL в указанное место."""
    req = urllib.request.Request(url, method="GET")
    req.add_header("Authorization", f"OAuth {token}")

    # Создаём родительские директории
    dest.parent.mkdir(parents=True, exist_ok=True)

    chunk_size = 1024 * 1024  # 1 МБ
    total = 0
    content_length = None

    try:
        with urllib.request.urlopen(req) as resp:
            content_length = resp.headers.get("Content-Length")
            if content_length:
                content_length = int(content_length)
                logger.debug(
                    "Начинаю скачивание %s: %s (%s байт)",
                    dest.name, url[:80], content_length,
                )
            else:
                logger.debug(
                    "Начинаю скачивание %s: %s (размер неизвестен)",
                    dest.name, url[:80],
                )

            with open(dest, "wb") as f:
                while True:
                    chunk = resp.read(chunk_size)
                    if not chunk:
                        break
                    f.write(chunk)
                    total += len(chunk)

                    # Вывожу прогресс для больших файлов
                    if content_length and total % (chunk_size * 10) == 0:
                        pct = (total / content_length) * 100
                        logger.debug(
                            "  Прогресс %s: %s / %s (%.1f%%)",
                            dest.name,
                            format_size(total),
                            format_size(content_length),
                            pct,
                        )

        logger.info(
            "Файл сохранён: %s (%s)",
            dest, format_size(total),
        )
        with stats_lock:
            stats.bytes_downloaded += total

        # Восстанавливаем оригинальную дату модификации (origin_mtime или modified)
        if origin_mtime is not None:
            set_local_mtime(str(dest), origin_mtime)
            logger.debug("Восстановлена дата файла %s", dest)

    except urllib.error.HTTPError as e:
        error_body = e.read().decode("utf-8", errors="replace")
        logger.error(
            "Ошибка HTTP %d при скачивании %s: %s\n  URL: %s\n  Ответ: %s",
            e.code, dest, e.reason, url, error_body,
        )
        raise RuntimeError(
            f"Ошибка скачивания {dest}: HTTP {e.code} - {e.reason}"
        ) from e
    except urllib.error.URLError as e:
        logger.error(
            "Ошибка сети при скачивании %s: %s\n  URL: %s",
            dest, e.reason, url,
        )
        raise RuntimeError(
            f"Ошибка сети при скачивании {dest}: {e.reason}"
        ) from e
    except OSError as e:
        logger.error(
            "Ошибка записи файла %s: %s\n  Код ошибки: %s",
            dest, e.strerror, e.errno,
        )
        raise RuntimeError(
            f"Ошибка записи файла {dest}: {e.strerror} (errno={e.errno})"
        ) from e


def format_size(size_bytes: int) -> str:
    """Форматировать размер в байтах в читаемый вид."""
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size_bytes < 1024:
            return f"{size_bytes:.1f} {unit}"
        size_bytes /= 1024
    return f"{size_bytes:.1f} PB"


def _download_task(args) -> None:
    """Скачать один файл и восстановить дату модификации.

    Выполняется в потоке пула; ошибки не прерывают синхронизацию.
    """
    download_link, local_file, token, origin_mtime, disk_file, name = args
    try:
        download_file(download_link, local_file, token, origin_mtime)
        with stats_lock:
            stats.files_downloaded += 1
        logger.info("✓ Файл скачан: %s", name)
    except Exception as exc:
        error_msg = f"Ошибка скачивания {disk_file}: {exc}"
        logger.error(error_msg, exc_info=True)
        with stats_lock:
            stats.files_failed += 1
            stats.errors.append(error_msg)


def sync_folder(
    disk_path: str,
    local_dir: Path,
    token: str,
    dry_run: bool,
    verbose: bool,
    max_workers: int = 4,
    force: bool = False,
    executor: ThreadPoolExecutor | None = None,
) -> None:
    """Рекурсивно синхронизировать папку с Яндекс Диском.

    executor — общий пул потоков на всё дерево папок. Задачи на скачивание
    отправляются в него по мере обнаружения файлов, поэтому скачивание из
    разных папок идёт параллельно, без ожидания завершения подпапок.
    """
    items = list_folder(disk_path, token)

    if not items:
        logger.info("Папка пуста: %s", disk_path)
        return

    logger.info("Обрабатываю %d элементов в %s", len(items), disk_path)

    files_to_download = []

    for item in items:
        name = item["name"]
        item_type = item["type"]
        is_dir = item["type"] == "dir"

        if is_dir:
            disk_sub = f"{disk_path}/{name}" if disk_path != "/" else f"/{name}"
            local_sub = local_dir / name

            logger.info("Обработка папки: %s", name)

            if not local_sub.exists():
                if dry_run:
                    logger.info("[DRY-RUN] would create directory: %s", local_sub)
                else:
                    try:
                        local_sub.mkdir(parents=True, exist_ok=True)
                        stats.dirs_created += 1
                        logger.debug("Создана папка: %s", local_sub)
                    except OSError as e:
                        error_msg = f"Ошибка создания папки {local_sub}: {e.strerror} (errno={e.errno})"
                        logger.error(error_msg)
                        stats.files_failed += 1
                        stats.errors.append(error_msg)
            else:
                logger.debug("Папка уже существует: %s", local_sub)

            # Восстанавливаем дату модификации папки
            dir_mtime = resource_mtime(item)
            if dir_mtime is not None:
                set_local_mtime(str(local_sub), dir_mtime)
                logger.debug("Восстановлена дата папки %s", local_sub)

            sync_folder(disk_sub, local_sub, token, dry_run, verbose, max_workers, force, executor)
        else:
            disk_file = f"{disk_path}/{name}" if disk_path != "/" else f"/{name}"
            local_file = local_dir / name

            # Проверяем, нужно ли скачивать
            need_download = True
            skip_reason = ""

            if local_file.exists() and not dry_run:
                try:
                    local_size = local_file.stat().st_size
                    remote_size = item.get("size", 0)
                    # Сравниваем размер и модификацию
                    local_mod = local_file.stat().st_mtime
                    remote_mod = resource_mtime(item)
                    if remote_mod is not None:
                        size_match = local_size == remote_size
                        mod_match = mtime_matches(local_mod, remote_mod)

                        if force:
                            # С --force: перезаписываем, если не совпадает размер ИЛИ дата
                            if size_match and mod_match:
                                need_download = False
                                skip_reason = "файл актуален (размер и дата совпадают)"
                                logger.debug(
                                    "Пропускаю %s: %s (локально: %d байт; удалённо: %d байт)",
                                    name, skip_reason,
                                    local_size, remote_size,
                                )
                            else:
                                logger.debug(
                                    "Файл %s требует обновления: %s",
                                    name,
                                    f"размер: локально={local_size}, удалённо={remote_size}; "
                                    f"модификация: локально={local_mod}, удалённо={remote_mod}",
                                )
                        else:
                            # Без --force: сначала проверяем равенство, потом новее/старше
                            if size_match and mod_match:
                                need_download = False
                                skip_reason = "файл актуален (размер и дата совпадают)"
                                logger.debug(
                                    "Пропускаю %s: %s (локально: %d байт; удалённо: %d байт)",
                                    name, skip_reason,
                                    local_size, remote_size,
                                )
                            elif local_mod >= remote_mod:
                                need_download = False
                                skip_reason = "локальный файл новее облачного"
                                with stats_lock:
                                    stats.newer_files.append(str(local_file))
                                logger.debug(
                                    "Пропускаю %s: %s (локально: %d байт; удалённо: %d байт)",
                                    name, skip_reason,
                                    local_size, remote_size,
                                )
                            else:
                                logger.debug(
                                    "Файл %s требует обновления: локальный старше",
                                    name,
                                )
                    else:
                        logger.warning(
                            "Удалённый файл %s не имеет даты модификации, скачиваю заново",
                            disk_file,
                        )
                except OSError as e:
                    logger.warning(
                        "Не удалось проверить локальный файл %s: %s, скачиваю заново",
                        local_file, e,
                    )

            if need_download:
                if dry_run:
                    logger.info("[DRY-RUN] would download: %s -> %s", disk_file, local_file)
                elif executor is not None:
                    # Общий пул: задачу отдаём сразу, не дожидаясь обхода подпапок
                    download_link = get_download_link(disk_file, token)
                    origin_mtime = resource_mtime(item)
                    executor.submit(
                        _download_task,
                        (download_link, local_file, token, origin_mtime, disk_file, name),
                    )
                else:
                    try:
                        logger.info("Скачиваю файл: %s", name)
                        download_link = get_download_link(disk_file, token)
                        origin_mtime = resource_mtime(item)
                        files_to_download.append(
                            (download_link, local_file, token, origin_mtime, disk_file, name)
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

    # Пул для текущей папки — только когда общий executor не передан
    # (например, при одиночном вызове sync_folder без обхода дерева)
    if files_to_download and not dry_run:
        logger.info("Скачиваю %d файлов (%d потоков)...", len(files_to_download), max_workers)

        with ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="download") as pool:
            futures = {pool.submit(_download_task, f): f for f in files_to_download}
            for future in as_completed(futures):
                pass  # ошибки обрабатываются в _download_task

    # Собираем файлы, которые есть локально, но отсутствуют на ЯндексДиске
    if not dry_run and local_dir.exists():
        disk_names = {item["name"] for item in items}
        try:
            for local_item in sorted(local_dir.iterdir()):
                if local_item.is_file() and local_item.name not in disk_names:
                    rel_path = local_item.relative_to(local_dir)
                    if force:
                        try:
                            logger.info("Удаляю сироту: %s", local_item)
                            local_item.unlink()
                            with stats_lock:
                                stats.files_downloaded -= 1  # не считаем как скачанные
                        except OSError as e:
                            error_msg = f"Ошибка удаления {local_item}: {e.strerror}"
                            logger.error(error_msg)
                            with stats_lock:
                                stats.errors.append(error_msg)
                    else:
                        stats.orphaned_files.append(str(local_item))
                        logger.debug("Найден локальный файл без удалённого аналога: %s", rel_path)
        except OSError as e:
            logger.warning("Не удалось проверить локальную папку %s: %s", local_dir, e)


def print_summary() -> None:
    """Вывести итоговую статистику синхронизации."""
    with stats_lock:
        n_downloaded = stats.files_downloaded
        n_skipped = stats.files_skipped
        n_failed = stats.files_failed
        n_dirs = stats.dirs_created
        bytes_dl = stats.bytes_downloaded
        orphaned = list(stats.orphaned_files)
        newer = list(stats.newer_files)
        errors = list(stats.errors)

    print()
    print("=" * 60)
    print("ИТОГИ СИНХРОНИЗАЦИИ")
    print("=" * 60)
    print(f"  Файлов скачано:     {n_downloaded}")
    print(f"  Файлов пропущено:   {n_skipped}")
    print(f"  Ошибок скачивания:  {n_failed}")
    print(f"  Папок создано:      {n_dirs}")
    print(f"  Объём данных:       {format_size(bytes_dl)}")
    print("=" * 60)

    if orphaned:
        print(f"\nЛокальные файлы без удалённых аналогов ({len(orphaned)}):")
        print("-" * 60)
        for orphan in orphaned:
            print(f"  {orphan}")
        print("-" * 60)

    if newer:
        print(f"\nЛокальные файлы новее облачных ({len(newer)}) — пропущены:")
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
    # На консоли без Unicode (cp1251) символы вроде "✓" ломают вывод:
    # заменяем их вместо падения logging-а
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")

    # Основной handler — stderr
    stderr_handler = logging.StreamHandler(sys.stderr)
    stderr_handler.setLevel(logging.INFO)
    stderr_fmt = logging.Formatter(
        "%(asctime)s [%(levelname)s] [%(threadName)s] %(message)s",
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
            "%(asctime)s [%(levelname)s] [%(threadName)s] %(name)s - %(funcName)s:%(lineno)d - %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        file_handler.setFormatter(file_fmt)
        logger.addHandler(file_handler)
        logger.info("Логи записываются в файл: %s", log_file)

    logger.debug("Логирование настроено (уровень: %s)", logging.getLevelName(root_level))


def main():
    parser = argparse.ArgumentParser(
        description="Скачать содержимое Яндекс Диска в локальную папку",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Примеры:
  %(prog)s / ./backup --token YOUR_TOKEN
  %(prog)s /folder ./backup --token-file token.txt
  %(prog)s / ./backup --dry-run --verbose
  %(prog)s / ./backup --log-file sync.log
        """,
    )
    parser.add_argument(
        "disk_path",
        help="Путь на Яндекс Диске (например, / или /folder/subfolder)",
    )
    parser.add_argument(
        "local_dir",
        help="Локальная папка для сохранения файлов",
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
        help="Показать, что будет сделано, без скачивания",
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
        help="Количество потоков для параллельного скачивания (по умолчанию: 4)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Удалить локальные файлы, отсутствующие на Яндекс.Диске",
    )

    args = parser.parse_args()

    # Настраиваем логирование
    setup_logging(args.verbose, args.log_file)

    logger.info("=" * 60)
    logger.info("ydsync запущен")
    logger.info("=" * 60)
    logger.info("Параметры:")
    logger.info("  Яндекс Диск:   %s", args.disk_path)
    logger.info("  Локальная папка: %s", args.local_dir)
    logger.info("  Режим:         %s", "DRY-RUN" if args.dry_run else "SYNC")
    logger.info("  Подробный:     %s", args.verbose)
    logger.info("  Файл логов:    %s", args.log_file or "(нет)")
    logger.info("  Потоков:       %s", args.threads)
    logger.info("  Force:         %s", args.force)

    # Получаем токен
    try:
        token = load_token(args.token, args.token_file)
        logger.debug("Токен успешно загружен (длина: %d символов)", len(token))
    except (ValueError, FileNotFoundError) as exc:
        logger.error("Ошибка загрузки токена: %s", exc)
        sys.exit(1)

    # Создаём локальную директорию
    local_dir = Path(args.local_dir)
    if not args.dry_run:
        try:
            local_dir.mkdir(parents=True, exist_ok=True)
            logger.debug("Локальная папка готова: %s", local_dir)
        except OSError as e:
            logger.error(
                "Не удалось создать локальную папку %s: %s (errno=%s)",
                local_dir, e.strerror, e.errno,
            )
            sys.exit(1)

    # Начинаем синхронизацию
    try:
        sync_folder(
            args.disk_path,
            local_dir,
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
