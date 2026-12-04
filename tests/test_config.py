import json
from pathlib import Path

import pytest

from wravtex import config

DIGEST = "sha256:" + "0" * 64


def make_project(root: Path, toml: str) -> Path:
    (root / "paper").mkdir(parents=True)
    (root / "paper" / "main.tex").write_text("", encoding="utf-8")
    (root / config.CONFIG_FILE).write_text(toml, encoding="utf-8")
    return root


def test_root_is_nearest_ancestor_with_config(tmp_path: Path) -> None:
    root = make_project(tmp_path, "")

    assert config.find_root(root / "paper") == root.resolve()


def test_root_not_found(tmp_path: Path) -> None:
    with pytest.raises(config.ConfigError):
        config.find_root(tmp_path)


def test_profile_paths_are_resolved_from_root(tmp_path: Path) -> None:
    root = make_project(
        tmp_path,
        '[profiles.p]\ndir = "paper"\nmain = "paper/main.tex"\nout = "out/p"\n',
    )

    profile = config.load(root).profile("p")

    assert profile.dir == root.resolve() / "paper"
    assert profile.out == root.resolve() / "out" / "p"
    assert profile.build == root.resolve() / ".wravtex" / "build" / "p"


@pytest.mark.parametrize("out", ["paper", "."])
def test_out_may_contain_or_be_manuscript(tmp_path: Path, out: str) -> None:
    root = make_project(
        tmp_path,
        f'[profiles.p]\ndir = "paper"\nmain = "paper/main.tex"\nout = "{out}"\n',
    )

    assert config.load(root).profile("p").out == (root / out).resolve()


@pytest.mark.parametrize(
    "entry",
    [
        'dir = "paper"\nmain = "paper/main.tex"\nout = ".wravtex/out"',
        'dir = "paper"\nmain = "paper/main.tex"\nout = ".wravtex"',
        'dir = ".wravtex"\nmain = ".wravtex/main.tex"\nout = "out"',
        'dir = ".wravtex/paper"\nmain = ".wravtex/paper/main.tex"\nout = "out"',
        'dir = "paper"\nmain = "paper/main.tex"\nout = "../out"',
        'dir = "paper"\nmain = "paper/missing.tex"\nout = "out"',
        'dir = "paper"\nmain = "other.tex"\nout = "out"',
        'dir = "paper"\nout = "out"',
    ],
    ids=[
        "out-inside-state-dir",
        "out-is-state-dir",
        "dir-is-state-dir",
        "dir-inside-state-dir",
        "out-outside-root",
        "main-missing",
        "main-outside-manuscript",
        "main-undefined",
    ],
)
def test_invalid_profile(tmp_path: Path, entry: str) -> None:
    root = make_project(tmp_path, f"[profiles.p]\n{entry}\n")
    (root / "other.tex").write_text("", encoding="utf-8")
    (root / ".wravtex" / "paper").mkdir(parents=True)
    (root / ".wravtex" / "paper" / "main.tex").write_text("", encoding="utf-8")
    (root / ".wravtex" / "main.tex").write_text("", encoding="utf-8")

    with pytest.raises(config.ConfigError):
        config.load(root).profile("p")


def test_out_may_be_inside_manuscript_at_root(tmp_path: Path) -> None:
    root = make_project(tmp_path, "")
    (root / "main.tex").write_text("", encoding="utf-8")
    (root / config.CONFIG_FILE).write_text(
        '[profiles.p]\ndir = "."\nmain = "main.tex"\nout = "out"\n', encoding="utf-8"
    )

    assert config.load(root).profile("p").out == root.resolve() / "out"


UNSAFE_NAMES = [
    "",
    ".",
    "..",
    "x.",
    "x ",
    "a/b",
    "a\\b",
    "a:b",
    "a*b",
    "a?b",
    'a"b',
    "a<b",
    "a>b",
    "a|b",
    "a\x01b",
    "a\x1fb",
    "CON",
    "PRN",
    "AUX",
    "nul",
    "COM1",
    "LPT1",
    "CON.txt",
]


def profile_toml(name: str) -> str:
    return (
        f"[profiles.{json.dumps(name)}]\n"
        'dir = "paper"\nmain = "paper/main.tex"\nout = "out"\n'
    )


@pytest.mark.parametrize("name", UNSAFE_NAMES)
def test_unsafe_profile_name(tmp_path: Path, name: str) -> None:
    cfg = config.load(make_project(tmp_path, profile_toml(name)))

    with pytest.raises(config.ConfigError):
        cfg.profile(name)
    with pytest.raises(config.ConfigError):
        cfg.build_dir(name)


@pytest.mark.parametrize(
    "name", ["paper", "lualatex biber", "paper.ja", "CONTENT", "日本語"]
)
def test_safe_profile_name(tmp_path: Path, name: str) -> None:
    root = make_project(tmp_path, profile_toml(name))

    profile = config.load(root).profile(name)

    assert profile.build == root.resolve() / ".wravtex" / "build" / name


def test_unknown_profile(tmp_path: Path) -> None:
    root = make_project(
        tmp_path,
        '[profiles.p]\ndir = "paper"\nmain = "paper/main.tex"\nout = "out"\n',
    )

    with pytest.raises(config.ConfigError):
        config.load(root).profile("q")


@pytest.mark.parametrize(
    ("image", "valid"),
    [
        (f"texlive/texlive:latest@{DIGEST}", True),
        (f"texlive/texlive@{DIGEST}", True),
        ("texlive/texlive:latest", False),
        ("texlive/texlive@sha256:" + "0" * 63, False),
        ("texlive/texlive@sha256:" + "0" * 63 + "g", False),
        (f"texlive/texlive @{DIGEST}", False),
    ],
)
def test_image_must_be_pinned_by_digest(
    tmp_path: Path, image: str, *, valid: bool
) -> None:
    root = make_project(tmp_path, f'[images]\ntexlive = "{image}"\n')
    cfg = config.load(root)

    if valid:
        assert cfg.image("texlive") == image
    else:
        with pytest.raises(config.ConfigError):
            cfg.image("texlive")
