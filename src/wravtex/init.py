import sys
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

from wravtex import config, container
from wravtex.errors import UsageError, WravtexError

ENGINES = ("lualatex", "pdflatex", "uplatex")
DEFAULT_ENGINE = "lualatex"
LATEST_IMAGE = "texlive/texlive:latest"
# TeX Live 2025
FALLBACK_IMAGE = "texlive/texlive@sha256:e51e9458a2c18970d6661c3a858c4b069de45a35ff40ecc5f8a0dfb6e53aaff4"
PROFILE = "paper"
GITATTRIBUTES = ".gitattributes"


class InitError(WravtexError):
    pass


@dataclass(frozen=True)
class Result:
    written: list[Path]
    missing_gitattributes: list[str]


def _template(*parts: str) -> str:
    return resources.files("wravtex").joinpath("templates", *parts).read_text("utf-8")


def _config_text(image: str) -> str:
    return (
        f'[images]\ntexlive = "{image}"\n\n'
        f"[profiles.{PROFILE}]\n"
        f'dir = "{PROFILE}"\n'
        f'main = "{PROFILE}/main.tex"\n'
        'out = "out"\n'
    )


def validate_image(image: str) -> None:
    if not config.is_pinned_image(image):
        raise UsageError(
            f"--image には、イメージをダイジェストで固定した参照（例: {LATEST_IMAGE}@sha256:<64 桁の 16 進数>）を指定してください"
        )


def resolve_latest_image() -> str:
    try:
        return f"{LATEST_IMAGE}@{container.resolve_digest(LATEST_IMAGE)}"
    except container.ContainerError as e:
        print(
            f"wravtex: warning: {e}\n"
            f"wravtex: warning: 組み込みの既定のイメージ {FALLBACK_IMAGE} を記録します",
            file=sys.stderr,
        )
        return FALLBACK_IMAGE


def init(target: Path, engine: str, image: str | None) -> Result:
    if image is not None:
        validate_image(image)
    files = {
        Path(PROFILE, "main.tex"): _template(engine, "main.tex"),
        Path(PROFILE, "refs.bib"): _template("refs.bib"),
        Path(PROFILE, ".latexmkrc"): _template(engine, "latexmkrc"),
    }
    conflicts = [
        path for path in (Path(config.CONFIG_FILE), *files) if (target / path).exists()
    ]
    if (target / PROFILE).exists() and not (target / PROFILE).is_dir():
        conflicts.append(Path(PROFILE))
    if conflicts:
        listed = "\n".join(f"  {target / path}" for path in conflicts)
        raise InitError(
            f"次のファイルがすでにあるため、何も書き込まずに終了しました:\n{listed}"
        )

    attributes = _template("gitattributes")
    gitattributes = target / GITATTRIBUTES
    missing: list[str] = []
    if gitattributes.exists():
        existing = {
            line.strip() for line in gitattributes.read_text("utf-8").splitlines()
        }
        missing = [line for line in attributes.splitlines() if line not in existing]
    else:
        files[Path(GITATTRIBUTES)] = attributes

    files[Path(config.CONFIG_FILE)] = _config_text(image or resolve_latest_image())
    written: list[Path] = []
    for path, text in files.items():
        dest = target / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        # テキストモードは既定で改行を OS の形式（Windows では CRLF）に変換するため、
        # 出力する .gitattributes の eol=lf とそろえて LF に固定する
        with dest.open("x", encoding="utf-8", newline="\n") as f:
            f.write(text)
        written.append(dest)
    return Result(written=written, missing_gitattributes=missing)
