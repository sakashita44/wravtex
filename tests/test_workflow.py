import os
import subprocess
from pathlib import Path

import pytest

from wravtex import container
from wravtex.cli import main

IMAGE = os.environ.get("WRAVTEX_TEST_IMAGE")

pytestmark = pytest.mark.skipif(
    not IMAGE, reason="WRAVTEX_TEST_IMAGE に TeX Live のイメージが指定されていない"
)


def docker(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["docker", *args], capture_output=True, text=True, check=True)


def test_clean_cache_then_build(tmp_path: Path) -> None:
    # 利用者の環境で実行すると、wravtex のフォントキャッシュのボリュームがすべて削除される
    assert IMAGE is not None
    assert main(["init", "--project", str(tmp_path), "--image", IMAGE]) == 0
    assert main(["build", "--project", str(tmp_path), "paper"]) == 0
    volume = container.cache_volume_name(IMAGE)
    other = docker("volume", "create").stdout.strip()
    try:
        assert main(["clean", "--project", str(tmp_path), "paper", "--cache"]) == 0

        assert not (tmp_path / ".wravtex" / "build" / "paper").exists()
        volumes = docker("volume", "ls", "--quiet").stdout.split()
        assert volume not in volumes
        assert other in volumes

        assert main(["build", "--project", str(tmp_path), "paper"]) == 0
        assert volume in docker("volume", "ls", "--quiet").stdout.split()
    finally:
        docker("volume", "rm", other)
