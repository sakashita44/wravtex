import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from wravtex import state
from wravtex.errors import WravtexError

CONFIG_FILE = "wravtex.toml"
_PINNED_IMAGE = re.compile(r"^[^@\s]+@sha256:[0-9a-f]{64}$")
# プロファイル名は .wravtex/build/ のディレクトリ名になる。同じ wravtex.toml を
# どの OS でも使えるよう、Windows のファイル名の規則（禁止文字、末尾のピリオドと空白、
# 予約名）をすべての OS で課す。末尾のピリオドの禁止により "." と ".." も除かれる
_PROFILE_NAME = re.compile(r'^[^/\\:*?"<>|\x00-\x1f]*[^/\\:*?"<>|\x00-\x1f. ]$')
_WINDOWS_RESERVED = re.compile(r"^(CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9])(\..*)?$", re.I)


class ConfigError(WravtexError):
    exit_code = 2


def is_pinned_image(value: str) -> bool:
    return _PINNED_IMAGE.match(value) is not None


@dataclass(frozen=True)
class Profile:
    name: str
    dir: Path
    main: str
    out: Path
    build: Path

    @property
    def pdf_name(self) -> str:
        return Path(self.main).with_suffix(".pdf").name


@dataclass(frozen=True)
class Config:
    root: Path
    data: dict[str, object]

    @property
    def path(self) -> Path:
        return self.root / CONFIG_FILE

    def image(self, kind: str) -> str:
        images = _table(self.data.get("images")) or {}
        value = images.get(kind)
        if not isinstance(value, str) or not is_pinned_image(value):
            raise ConfigError(
                f"{self.path} の images.{kind} に、イメージをダイジェストで固定した参照"
                "（例: texlive/texlive:latest@sha256:<64 桁の 16 進数>）を指定してください"
            )
        return value

    def build_dir(self, name: str) -> Path:
        profiles = self._profiles()
        if name not in profiles:
            defined = ", ".join(profiles) or "なし"
            raise ConfigError(
                f"{self.path} にプロファイル {name} がありません。定義済み: {defined}"
            )
        if not _PROFILE_NAME.match(name) or _WINDOWS_RESERVED.match(name):
            raise ConfigError(
                f"{self.path} のプロファイル名 {name!r} はディレクトリ名に使えません。"
                '/ \\ : * ? " < > | と制御文字を含めず、末尾をピリオドと空白以外にし、'
                "Windows の予約名（CON、NUL など）を避けてください"
            )
        return state.build_dir(self.root, name)

    def _profiles(self) -> dict[str, object]:
        profiles = _table(self.data.get("profiles", {}))
        if profiles is None:
            raise ConfigError(f"{self.path} の profiles はテーブルで定義してください")
        return profiles

    def profile(self, name: str) -> Profile:
        build = self.build_dir(name)
        entry = _table(self._profiles()[name])
        if entry is None:
            raise ConfigError(
                f"{self.path} の profiles.{name} はテーブルで定義してください"
            )
        fields = {key: self._string(name, entry, key) for key in ("dir", "main", "out")}

        manuscript = self._inside_root(name, "dir", fields["dir"])
        main = self._inside_root(name, "main", fields["main"])
        out = self._inside_root(name, "out", fields["out"])
        if not manuscript.is_dir():
            raise ConfigError(
                f"profiles.{name}.dir のディレクトリ {manuscript} がありません"
            )
        if not main.is_relative_to(manuscript):
            raise ConfigError(
                f"profiles.{name}.main（{fields['main']}）には、"
                f"profiles.{name}.dir（{fields['dir']}）の中のファイルを指定してください"
            )
        if not main.is_file():
            raise ConfigError(f"profiles.{name}.main のファイル {main} がありません")
        reserved = state.state_dir(self.root)
        for key, path in (("dir", manuscript), ("out", out)):
            if path.is_relative_to(reserved):
                raise ConfigError(
                    f"profiles.{name}.{key} には、wravtex が管理する {reserved} の外側を指定してください"
                )
        return Profile(
            name=name,
            dir=manuscript,
            main=main.relative_to(manuscript).as_posix(),
            out=out,
            build=build,
        )

    def _string(self, name: str, entry: dict[str, object], key: str) -> str:
        value = entry.get(key)
        if not isinstance(value, str) or not value:
            raise ConfigError(
                f"{self.path} の profiles.{name}.{key} を文字列で指定してください"
            )
        return value

    def _inside_root(self, name: str, key: str, value: str) -> Path:
        path = (self.root / value).resolve()
        if not path.is_relative_to(self.root):
            raise ConfigError(
                f"profiles.{name}.{key} には、プロジェクトのルート {self.root} の内側を指定してください"
            )
        return path


def _table(value: object) -> dict[str, object] | None:
    return cast(dict[str, object], value) if isinstance(value, dict) else None


def find_root(start: Path) -> Path:
    start = start.resolve()
    for directory in (start, *start.parents):
        if (directory / CONFIG_FILE).is_file():
            return directory
    raise ConfigError(f"{start} とその上位のディレクトリに {CONFIG_FILE} がありません")


def load(root: Path) -> Config:
    root = root.resolve()
    path = root / CONFIG_FILE
    try:
        with path.open("rb") as f:
            data = tomllib.load(f)
    except FileNotFoundError:
        raise ConfigError(f"{path} がありません") from None
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{path} を読み込めません: {e}") from None
    return Config(root=root, data=data)
