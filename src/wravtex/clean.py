import shutil
from pathlib import Path

from wravtex import container


def remove_build_dir(directory: Path) -> bool:
    if not directory.exists():
        return False
    shutil.rmtree(directory)
    return True


def remove_cache_volumes() -> tuple[list[str], dict[str, str]]:
    removed: list[str] = []
    failed: dict[str, str] = {}
    for name in container.cache_volumes():
        reason = container.remove_volume(name)
        if reason is None:
            removed.append(name)
        else:
            failed[name] = reason
    return removed, failed
