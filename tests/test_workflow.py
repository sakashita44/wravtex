import os
import subprocess
import threading
from pathlib import Path
from typing import Any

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


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=test", "-c", "user.email=test@example.com", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    ).stdout


def status_entries(project: Path) -> set[str]:
    return set(
        git(project, "status", "--porcelain=v2", "--untracked-files=all").splitlines()
    )


def test_concurrent_builds_of_past_versions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert IMAGE is not None
    project = tmp_path / "project with space"
    project.mkdir()
    git(project, "init", "-q")
    assert (
        main(
            [
                "init",
                "--project",
                str(project),
                "--image",
                IMAGE,
                "--engine",
                "pdflatex",
            ]
        )
        == 0
    )
    git(project, "add", "-A")
    git(project, "commit", "-q", "-m", "v1")
    git(project, "tag", "v1")
    main_tex = project / "paper" / "main.tex"
    main_tex.write_text(
        main_tex.read_text(encoding="utf-8").replace(
            r"\end{document}", "Second.\n\\end{document}"
        ),
        encoding="utf-8",
    )
    git(project, "commit", "-q", "-am", "v2")
    sha = git(project, "rev-parse", "HEAD").strip()
    before = status_entries(project)

    # 2 つの実行が、どちらも worktree を展開してからコンテナを起動するようにする
    barrier = threading.Barrier(2)
    real_run = container.run

    def synchronized_run(*args: Any) -> int:
        barrier.wait(timeout=60)
        return real_run(*args)

    monkeypatch.setattr(container, "run", synchronized_run)
    results: dict[str, int] = {}

    def run(ref: str) -> None:
        results[ref] = main(["build", "--project", str(project), "paper", "--ref", ref])

    threads = [threading.Thread(target=run, args=(ref,)) for ref in ("v1", sha)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert results == {"v1": 0, sha: 0}
    for ref in ("v1", sha):
        assert (project / "out" / f"main-{ref}.pdf").read_bytes().startswith(b"%PDF")
    # out/ は Git の管理外のため、組版前の状態との差は PDF の追加だけになる
    assert status_entries(project) == before | {
        f"? out/main-{ref}.pdf" for ref in ("v1", sha)
    }
    assert git(project, "worktree", "list").count("\n") == 1
