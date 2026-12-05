import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple, cast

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


class Setting(NamedTuple):
    value: str
    label: str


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

    def has_profile(self, name: str) -> bool:
        return name in self._profiles()

    def build_dir(self, name: str) -> Path:
        profiles = self._profiles()
        if name not in profiles:
            defined = ", ".join(profiles) or "なし"
            raise ConfigError(
                f"{self.path} にプロファイル {name} がありません。定義済み: {defined}"
            )
        validate_profile_name(name, self.path)
        return state.build_dir(self.root, name)

    def _profiles(self) -> dict[str, object]:
        profiles = _table(self.data.get("profiles", {}))
        if profiles is None:
            raise ConfigError(f"{self.path} の profiles はテーブルで定義してください")
        return profiles

    def settings(self, name: str) -> dict[str, Setting]:
        self.build_dir(name)
        entry = _table(self._profiles()[name])
        if entry is None:
            raise ConfigError(
                f"{self.path} の profiles.{name} はテーブルで定義してください"
            )
        return {
            key: Setting(self._string(name, entry, key), f"profiles.{name}.{key}")
            for key in ("dir", "main", "out")
        }

    def out_dir(self, name: str) -> Path:
        return resolve_out(self.root, self.settings(name)["out"])

    def profile(self, name: str) -> Profile:
        fields = self.settings(name)
        manuscript, main = resolve_manuscript(self.root, fields["dir"], fields["main"])
        return Profile(
            name=name,
            dir=manuscript,
            main=main,
            out=resolve_out(self.root, fields["out"]),
            build=self.build_dir(name),
        )

    def _string(self, name: str, entry: dict[str, object], key: str) -> str:
        value = entry.get(key)
        if not isinstance(value, str) or not value:
            raise ConfigError(
                f"{self.path} の profiles.{name}.{key} を文字列で指定してください"
            )
        return value


def validate_profile_name(name: str, source: Path) -> None:
    if not _PROFILE_NAME.match(name) or _WINDOWS_RESERVED.match(name):
        raise ConfigError(
            f"{source} のプロファイル名 {name!r} はディレクトリ名に使えません。"
            '/ \\ : * ? " < > | と制御文字を含めず、末尾をピリオドと空白以外にし、'
            "Windows の予約名（CON、NUL など）を避けてください"
        )


def _inside_root(root: Path, setting: Setting) -> Path:
    path = (root / setting.value).resolve()
    if not path.is_relative_to(root):
        raise ConfigError(
            f"{setting.label} には、プロジェクトのルート {root} の内側を指定してください"
        )
    return path


def _outside_state_dir(root: Path, setting: Setting, path: Path) -> None:
    reserved = state.state_dir(root)
    if path.is_relative_to(reserved):
        raise ConfigError(
            f"{setting.label} には、wravtex が管理する {reserved} の外側を指定してください"
        )


def resolve_manuscript(root: Path, dir: Setting, main: Setting) -> tuple[Path, str]:
    manuscript = _inside_root(root, dir)
    main_path = _inside_root(root, main)
    if not manuscript.is_dir():
        raise ConfigError(f"{dir.label} のディレクトリ {manuscript} がありません")
    if not main_path.is_relative_to(manuscript):
        raise ConfigError(
            f"{main.label}（{main.value}）には、"
            f"{dir.label}（{dir.value}）の中のファイルを指定してください"
        )
    if not main_path.is_file():
        raise ConfigError(f"{main.label} のファイル {main_path} がありません")
    _outside_state_dir(root, dir, manuscript)
    return manuscript, main_path.relative_to(manuscript).as_posix()


def resolve_out(root: Path, out: Setting) -> Path:
    path = _inside_root(root, out)
    _outside_state_dir(root, out, path)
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
