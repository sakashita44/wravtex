import re
import tomllib
from pathlib import Path

import pytest

from wravtex import config, container
from wravtex.cli import main

ENGINES = ["lualatex", "pdflatex", "uplatex"]
IMAGE = "texlive/texlive:latest@sha256:" + "1" * 64
PINNED_TEXLIVE = re.compile(r"^texlive/texlive(:[^@\s]+)?@sha256:[0-9a-f]{64}$")
OUTPUTS = [
    "wravtex.toml",
    "paper/main.tex",
    "paper/refs.bib",
    "paper/.latexmkrc",
    ".gitattributes",
]


def snapshot(directory: Path) -> dict[Path, bytes]:
    return {
        path.relative_to(directory): path.read_bytes()
        for path in directory.rglob("*")
        if path.is_file()
    }


def recorded_image(root: Path) -> str:
    data = tomllib.loads((root / "wravtex.toml").read_text(encoding="utf-8"))
    return data["images"]["texlive"]


def sample(root: Path, *args: str) -> dict[Path, bytes]:
    assert main(["init", "--project", str(root), "--image", IMAGE, *args]) == 0
    return {
        name: (root / name).read_bytes()
        for name in [Path("paper/main.tex"), Path("paper/.latexmkrc")]
    }


def fail_docker(_reference: str) -> str:
    raise container.ContainerError("docker コマンドが見つかりません")


def test_init_writes_project(tmp_path: Path) -> None:
    assert main(["init", "--project", str(tmp_path), "--image", IMAGE]) == 0

    assert sorted(snapshot(tmp_path)) == sorted(Path(p) for p in OUTPUTS)
    data = tomllib.loads((tmp_path / "wravtex.toml").read_text(encoding="utf-8"))
    assert data == {
        "images": {"texlive": IMAGE},
        "profiles": {"paper": {"dir": "paper", "main": "paper/main.tex", "out": "out"}},
    }
    attributes = (tmp_path / ".gitattributes").read_text(encoding="utf-8").splitlines()
    assert "*.tex text eol=lf" in attributes


@pytest.mark.parametrize("engine", ENGINES)
def test_init_output_is_valid_project(tmp_path: Path, engine: str) -> None:
    assert (
        main(["init", "--project", str(tmp_path), "--engine", engine, "--image", IMAGE])
        == 0
    )

    cfg = config.load(tmp_path)
    profile = cfg.profile("paper")
    assert cfg.image("texlive") == IMAGE
    assert (profile.dir / profile.main).is_file()
    assert (profile.dir / ".latexmkrc").is_file()
    assert (profile.dir / "refs.bib").is_file()


def test_init_creates_missing_project_directory(tmp_path: Path) -> None:
    root = tmp_path / "a" / "b"

    assert main(["init", "--project", str(root), "--image", IMAGE]) == 0

    assert sorted(snapshot(root)) == sorted(Path(p) for p in OUTPUTS)


def test_init_defaults_to_working_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    parent_config = tmp_path / "wravtex.toml"
    parent_config.write_text("", encoding="utf-8")
    child = tmp_path / "child"
    child.mkdir()
    monkeypatch.chdir(child)

    assert main(["init", "--image", IMAGE]) == 0

    assert (child / "wravtex.toml").is_file()
    assert parent_config.read_text(encoding="utf-8") == ""


def test_each_engine_writes_its_own_sample(tmp_path: Path) -> None:
    samples = [sample(tmp_path / engine, "--engine", engine) for engine in ENGINES]

    for i, a in enumerate(samples):
        for b in samples[i + 1 :]:
            assert a[Path("paper/.latexmkrc")] != b[Path("paper/.latexmkrc")]


def test_default_engine_is_lualatex(tmp_path: Path) -> None:
    assert sample(tmp_path / "default") == sample(
        tmp_path / "lualatex", "--engine", "lualatex"
    )


@pytest.mark.parametrize(
    "existing", ["wravtex.toml", "paper/main.tex", "paper/refs.bib", "paper/.latexmkrc"]
)
def test_conflict_writes_nothing(
    tmp_path: Path, existing: str, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / existing
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("mine", encoding="utf-8")
    before = snapshot(tmp_path)

    assert main(["init", "--project", str(tmp_path), "--image", IMAGE]) == 1

    assert snapshot(tmp_path) == before
    assert str(path) in capsys.readouterr().err


def test_manuscript_path_occupied_by_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "paper").write_text("mine", encoding="utf-8")
    before = snapshot(tmp_path)

    assert main(["init", "--project", str(tmp_path), "--image", IMAGE]) == 1

    assert snapshot(tmp_path) == before
    assert str(tmp_path / "paper") in capsys.readouterr().err


def test_conflict_lists_every_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "paper").mkdir()
    for name in ["wravtex.toml", "paper/main.tex"]:
        (tmp_path / name).write_text("mine", encoding="utf-8")

    assert main(["init", "--project", str(tmp_path), "--image", IMAGE]) == 1

    err = capsys.readouterr().err
    assert str(tmp_path / "wravtex.toml") in err
    assert str(tmp_path / "paper" / "main.tex") in err


def test_existing_gitattributes_is_kept(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    gitattributes = tmp_path / ".gitattributes"
    original = (
        b"*.png binary\r\n"
        b"  *.tex text eol=lf  \r\n"
        b"# *.bib text eol=lf\r\n"
        b"*.cls text eol=lf diff=tex\r\n"
    )
    gitattributes.write_bytes(original)

    assert main(["init", "--project", str(tmp_path), "--image", IMAGE]) == 0

    assert gitattributes.read_bytes() == original
    assert (tmp_path / "wravtex.toml").is_file()
    suggested = {line.strip() for line in capsys.readouterr().out.splitlines()}
    assert "*.bib text eol=lf" in suggested
    assert "*.cls text eol=lf" in suggested
    assert "*.tex text eol=lf" not in suggested


@pytest.mark.parametrize(
    "image",
    [
        "texlive/texlive:latest",
        "texlive/texlive@sha256:" + "1" * 63,
        "texlive/texlive @sha256:" + "1" * 64,
    ],
)
def test_unpinned_image_is_rejected(tmp_path: Path, image: str) -> None:
    assert main(["init", "--project", str(tmp_path), "--image", image]) == 2

    assert list(tmp_path.iterdir()) == []


def test_image_is_resolved_from_latest_tag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    digest = "sha256:" + "2" * 64
    queried: list[str] = []

    def resolve(reference: str) -> str:
        queried.append(reference)
        return digest

    monkeypatch.setattr(container, "resolve_digest", resolve)

    assert main(["init", "--project", str(tmp_path)]) == 0

    assert queried == ["texlive/texlive:latest"]
    assert recorded_image(tmp_path) == f"texlive/texlive:latest@{digest}"


def test_fallback_image_when_docker_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(container, "resolve_digest", fail_docker)

    assert main(["init", "--project", str(tmp_path)]) == 0

    assert PINNED_TEXLIVE.match(recorded_image(tmp_path))
    assert capsys.readouterr().err
