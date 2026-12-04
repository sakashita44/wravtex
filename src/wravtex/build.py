import os
import shutil
import tempfile
from pathlib import Path

from wravtex import container, state
from wravtex.config import Config, Profile
from wravtex.errors import WravtexError


class BuildError(WravtexError):
    pass


class LatexmkError(BuildError):
    def __init__(self, status: int) -> None:
        super().__init__(f"latexmk が終了コード {status} で失敗しました")


def build(config: Config, profile: Profile, output: Path | None) -> Path:
    try:
        pdf = typeset(config.root, config.image("texlive"), profile)
    except LatexmkError as e:
        raise BuildError(f"{e}。ログ: {log_path(profile)}") from None
    dest = output if output is not None else profile.out / profile.pdf_name
    replace_atomically(pdf, dest)
    return dest


def log_path(profile: Profile) -> Path:
    return profile.build / Path(profile.main).with_suffix(".log").name


def typeset(
    root: Path, image: str, profile: Profile, latexmkrc: Path | None = None
) -> Path:
    state.ensure_state_dir(root)
    mirror_source_directories(profile)
    # -r だけでは作業ディレクトリの .latexmkrc も読まれるため、-norc で自動の読み込みを止める
    rc = ["-norc", "-r", container.container_path(root, latexmkrc)] if latexmkrc else []
    outdir = container.container_path(root, profile.build)
    status = container.run(
        root, image, profile.dir, ["latexmk", *rc, f"-outdir={outdir}", profile.main]
    )
    if status:
        raise LatexmkError(status)
    pdf = profile.build / profile.pdf_name
    if not pdf.is_file():
        raise BuildError(
            f"latexmk は成功しましたが、PDF {pdf.name} が出力されていません。"
            "原稿ディレクトリの .latexmkrc で $pdf_mode を指定してください"
        )
    return pdf


def mirror_source_directories(profile: Profile) -> None:
    # \include{sub/file} は出力先の sub/file.aux に書き込むが、TeX は出力先の
    # サブディレクトリを作成しないため、原稿ディレクトリと同じ構成を先に作る
    profile.build.mkdir(parents=True, exist_ok=True)
    for current, subdirs, files in os.walk(profile.dir):
        directory = Path(current)
        subdirs[:] = [name for name in subdirs if not name.startswith(".")]
        if any(name.endswith(".tex") for name in files):
            relative = directory.relative_to(profile.dir)
            (profile.build / relative).mkdir(parents=True, exist_ok=True)


def replace_atomically(src: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    # os.replace が置き換えを原子的に行えるのは同じファイルシステムの中に限られるため、
    # 一時ファイルは保存先と同じディレクトリに作る
    fd, tmp = tempfile.mkstemp(dir=dest.parent, prefix=f".{dest.name}.", suffix=".tmp")
    os.close(fd)
    try:
        shutil.copyfile(src, tmp)
        os.replace(tmp, dest)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
