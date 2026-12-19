from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import tempfile
import time
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path

logger = logging.getLogger(__name__)

DEFAULT_MAX_FILES = 5000


class FilePlayerHeadStore:
    """Disk-backed player head cache that survives restarts.

    Files are named after a hash of the cache key so arbitrary player names
    cannot escape the cache directory. Reads older than ``max_age_seconds``
    are treated as misses; passing ``None`` returns a stale entry so callers
    can fall back to it when the upstream provider is unavailable. The number
    of cached files is capped and the oldest entries are pruned when needed.
    """

    def __init__(
        self,
        directory: str | Path,
        *,
        clock: Callable[[], float] = time.time,
        max_files: int = DEFAULT_MAX_FILES,
    ) -> None:
        self._directory = Path(directory)
        self._clock = clock
        self._max_files = max(1, max_files)

    async def get(
        self,
        key: str,
        *,
        max_age_seconds: float | None = None,
    ) -> bytes | None:
        path = self._path_for(key)
        return await asyncio.to_thread(
            self._read_sync,
            path,
            max_age_seconds,
        )

    async def set(self, key: str, image: bytes) -> None:
        path = self._path_for(key)
        await asyncio.to_thread(self._write_sync, key, path, image)

    def _read_sync(self, path: Path, max_age_seconds: float | None) -> bytes | None:
        try:
            stat = path.stat()
        except OSError:
            return None
        if (
            max_age_seconds is not None
            and self._clock() - stat.st_mtime > max_age_seconds
        ):
            return None
        try:
            return path.read_bytes()
        except OSError as exc:
            logger.warning(
                "Could not read cached player head %s: %s",
                path.name,
                exc,
            )
            return None

    def _write_sync(self, key: str, path: Path, image: bytes) -> None:
        try:
            self._directory.mkdir(parents=True, exist_ok=True)
            fd, tmp_name = tempfile.mkstemp(
                dir=self._directory,
                prefix=".head-",
                suffix=".tmp",
            )
            tmp_path = Path(tmp_name)
            try:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(image)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(tmp_path, path)
            except BaseException:
                with suppress(OSError):
                    tmp_path.unlink()
                raise
            self._prune_sync()
        except OSError as exc:
            logger.warning(
                "Could not persist cached player head for %r: %s",
                key,
                exc,
            )

    def _prune_sync(self) -> None:
        try:
            files = sorted(
                self._directory.glob("*.png"),
                key=lambda path: path.stat().st_mtime,
            )
        except OSError:
            return
        excess = len(files) - self._max_files
        if excess <= 0:
            return
        target = max(1, int(self._max_files * 0.9))
        for path in files[: max(excess, len(files) - target)]:
            with suppress(OSError):
                path.unlink()

    def _path_for(self, key: str) -> Path:
        digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
        return self._directory / f"{digest}.png"
