"""Хелперы для сохранения оригинальных дат модификации при синхронизации с Яндекс.Диском.

REST API Диска не позволяет задать дату модификации (`modified`) напрямую:
при загрузке файла по PUT там оказывается время загрузки. Поэтому
оригинальная дата хранится в метаданных ресурса — `custom_properties`
(ключ `origin_mtime`, значение — epoch-секунды строкой), а при скачивании
восстанавливается локально через `os.utime`.

Используется обоими скриптами:
    python ydsync-checkout.py <disk_path> <local_dir>   # восстановление дат
    python ydsync-upload.py <local_dir> <disk_path>     # сохранение дат

Пример:
    from ydsync_common import resource_mtime, remember_remote_mtime

    remote_mtime = resource_mtime(item)  # custom_properties[origin_mtime] -> modified
    remember_remote_mtime(token, "/backup/report.docx", local_file.stat().st_mtime)
"""

from __future__ import annotations

import json
import logging
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

logger = logging.getLogger("ydsync")

YANDEX_DISK_API = "https://cloud-api.yandex.net/v1/disk"
MTIME_KEY = "origin_mtime"      # ключ в custom_properties
MTIME_TOLERANCE = 1.0           # секунды; FAT32/exFAT даёт гранулярность 2 с


def parse_disk_datetime(value: str | None) -> datetime | None:
    """Разобрать ISO-8601 дату из ответа API.

    Возвращает aware datetime в UTC или None, если строка пуста или битая.
    """
    if not value:
        return None
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        logger.warning("Не удалось разобрать дату Диска: %r", value)
        return None
    if moment.tzinfo is None:           # API обычно отдаёт смещение, но на всякий случай
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def resource_mtime(resource: dict) -> float | None:
    """Оригинальная дата модификации ресурса в epoch-секундах (UTC).

    Приоритет: custom_properties[origin_mtime] -> modified.
    """
    custom = resource.get("custom_properties") or {}
    raw = custom.get(MTIME_KEY)
    if raw:
        try:
            return float(raw)
        except (TypeError, ValueError):
            logger.debug("Битое значение %s у %s", MTIME_KEY, resource.get("path"))
    moment = parse_disk_datetime(resource.get("modified"))
    return moment.timestamp() if moment is not None else None


def mtime_matches(local_mtime: float, remote_mtime: float | None) -> bool:
    """Сравнение дат в одной шкале — epoch UTC, с допуском на гранулярность ФС."""
    return remote_mtime is not None and abs(local_mtime - remote_mtime) <= MTIME_TOLERANCE


def set_local_mtime(path: str, epoch: float) -> None:
    """Выставить локальному файлу дату модификации (и доступа)."""
    try:
        os.utime(path, (epoch, epoch))
    except OSError as exc:
        logger.warning("Не удалось выставить дату модификации %s: %s", path, exc)
        return
    try:
        actual = os.stat(path).st_mtime
    except OSError:
        return
    if abs(actual - epoch) > 0.5:
        logger.debug("Дата %s выставлена неточно: %.3f вместо %.3f", path, actual, epoch)


def remember_remote_mtime(token: str, cloud_path: str, mtime: float,
                          existing: dict | None = None) -> bool:
    """Сохранить оригинальную дату в custom_properties ресурса на Диске.

    existing — уже имеющиеся custom_properties (чтобы не затереть их PATCH-ом).
    Возвращает True при успехе; ошибки не прерывают синхронизацию.
    """
    custom = dict(existing or {})
    custom[MTIME_KEY] = f"{mtime:.6f}"
    try:
        api_request(
            "PATCH", "/resources", token,
            params={"path": cloud_path, "fields": "custom_properties"},
            json_body={"custom_properties": custom},
        )
    except (urllib.error.HTTPError, urllib.error.URLError, OSError) as exc:
        logger.warning("Не удалось сохранить дату для %s: %s", cloud_path, exc)
        return False
    logger.debug("Сохранена оригинальная дата в облаке: %s", cloud_path)
    return True


def api_request(method: str, path: str, token: str, params: dict | None = None,
                json_body: dict | None = None, timeout: int = 60) -> dict:
    """Минимальный запрос к API Диска с поддержкой JSON-тела (нужен для PATCH)."""
    url = f"{YANDEX_DISK_API}{path}"
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"

    data = None
    headers = {"Authorization": f"OAuth {token}", "Accept": "application/json"}
    if json_body is not None:
        data = json.dumps(json_body).encode("utf-8")
        headers["Content-Type"] = "application/json"

    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(request, timeout=timeout) as resp:
        body = resp.read()
    return json.loads(body) if body else {}
