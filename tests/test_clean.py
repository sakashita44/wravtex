import json
from pathlib import Path

import pytest

from wravtex import container
from wravtex.cli import main

CONFIG = """
[profiles.a]
dir = "paper"
main = "paper/main.tex"
out = "out"

[profiles.b]
dir = "paper"
main = "paper/main.tex"
out = "out"
"""


@pytest.fixture
def project(tmp_path: Path) -> Path:
    (tmp_path / "wravtex.toml").write_text(CONFIG, encoding="utf-8")
    for path in [
        "paper/main.tex",
        "out/main.pdf",
        ".wravtex/.gitignore",
        ".wravtex/build/a/main.aux",
        ".wravtex/build/a/sub/body.aux",
        ".wravtex/build/b/main.aux",
    ]:
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text("x", encoding="utf-8")
    return tmp_path


def files(directory: Path) -> set[str]:
    return {
        path.relative_to(directory).as_posix()
        for path in directory.rglob("*")
        if path.is_file()
    }


def test_clean_removes_only_build_dir_of_profile(project: Path) -> None:
    assert main(["clean", "--project", str(project), "a"]) == 0

    assert files(project) == {
        "wravtex.toml",
        "paper/main.tex",
        "out/main.pdf",
        ".wravtex/.gitignore",
        ".wravtex/build/b/main.aux",
    }


def test_clean_is_idempotent(project: Path) -> None:
    assert main(["clean", "--project", str(project), "a"]) == 0
    assert main(["clean", "--project", str(project), "a"]) == 0


def test_clean_does_not_validate_manuscript_or_image(project: Path) -> None:
    (project / "wravtex.toml").write_text(
        '[images]\ntexlive = "texlive/texlive:latest"\n\n[profiles.a]\n',
        encoding="utf-8",
    )
    (project / "paper" / "main.tex").unlink()
    (project / "paper").rmdir()

    assert main(["clean", "--project", str(project), "a"]) == 0

    assert not (project / ".wravtex" / "build" / "a").exists()


def test_clean_unknown_profile(project: Path) -> None:
    before = files(project)

    assert main(["clean", "--project", str(project), "c"]) == 2

    assert files(project) == before


@pytest.mark.parametrize("name", ["..", "", "a/..", "CON"])
def test_clean_rejects_unsafe_profile_name(project: Path, name: str) -> None:
    (project / "wravtex.toml").write_text(
        f'{CONFIG}\n[profiles.{json.dumps(name)}]\ndir = "paper"\nmain = "paper/main.tex"\nout = "out"\n',
        encoding="utf-8",
    )
    before = files(project)

    assert main(["clean", "--project", str(project), name]) == 2

    assert files(project) == before


def test_clean_finds_root_from_subdirectory(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(project / "paper")

    assert main(["clean", "a"]) == 0

    assert not (project / ".wravtex" / "build" / "a").exists()


@pytest.mark.parametrize(("in_use", "status"), [(False, 0), (True, 1)])
def test_clean_profile_and_cache_together(
    project: Path, monkeypatch: pytest.MonkeyPatch, *, in_use: bool, status: int
) -> None:
    removed: list[str] = []

    def remove(name: str) -> str | None:
        if in_use:
            return "volume is in use"
        removed.append(name)
        return None

    monkeypatch.setattr(container, "cache_volumes", lambda: ["v1"])
    monkeypatch.setattr(container, "remove_volume", remove)

    assert main(["clean", "--project", str(project), "a", "--cache"]) == status

    assert not (project / ".wravtex" / "build" / "a").exists()
    assert removed == ([] if in_use else ["v1"])


def test_clean_requires_target(project: Path) -> None:
    assert main(["clean", "--project", str(project)]) == 2


def test_clean_cache_without_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    removed: list[str] = []

    def remove(name: str) -> str | None:
        removed.append(name)
        return None

    monkeypatch.setattr(container, "cache_volumes", lambda: ["v1", "v2"])
    monkeypatch.setattr(container, "remove_volume", remove)
    monkeypatch.chdir(tmp_path)

    assert main(["clean", "--cache"]) == 0

    assert removed == ["v1", "v2"]


def test_clean_cache_reports_volume_in_use(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    removed: list[str] = []

    def remove(name: str) -> str | None:
        if name == "busy":
            return "volume is in use"
        removed.append(name)
        return None

    monkeypatch.setattr(container, "cache_volumes", lambda: ["busy", "idle"])
    monkeypatch.setattr(container, "remove_volume", remove)

    assert main(["clean", "--cache"]) == 1

    assert removed == ["idle"]
    err = capsys.readouterr().err
    assert "busy" in err
    assert "volume is in use" in err
