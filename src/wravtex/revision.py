import re
import shutil
from dataclasses import dataclass, replace
from pathlib import Path

from wravtex import config, git, state
from wravtex.build import BuildError, log_path, replace_atomically, typeset
from wravtex.config import Config, ConfigError, Profile, Setting
from wravtex.errors import UsageError

# latexmk は作業ディレクトリの .latexmkrc と latexmkrc のどちらも設定ファイルとして読む
LATEXMKRC_NAMES = (".latexmkrc", "latexmkrc")
# Windows でファイル名に使えない文字を、どの OS でも置き換える。ref の前後にはルート
# ファイル名と .pdf が付くため、末尾のピリオドや予約名は問題にならない
_UNSAFE_FILENAME = re.compile(r'[/\\:*?"<>|\x00-\x1f]')


@dataclass(frozen=True)
class Options:
    ref: str
    current_env: bool = False
    main: str | None = None
    latexmkrc: Path | None = None
    keep_worktree: bool = False


@dataclass(frozen=True)
class Plan:
    image: str
    profile: Profile
    latexmkrc: Path | None


def build_ref(
    current: Config, name: str, options: Options, output: Path | None
) -> Path:
    if not options.current_env and (
        options.main is not None or options.latexmkrc is not None
    ):
        raise UsageError(
            "--main と --latexmkrc は、--current-env と同時に指定した場合だけ使えます"
        )
    if options.latexmkrc is not None and not options.latexmkrc.is_file():
        raise UsageError(f"--latexmkrc のファイル {options.latexmkrc} がありません")
    commit = git.resolve_commit(current.root, options.ref)
    prefix = git.prefix(current.root)
    worktrees = state.ensure_state_dir(current.root) / "worktrees"
    with git.worktree(current.root, commit, worktrees, options.keep_worktree) as tree:
        # worktree にはリポジトリ全体が展開されるため、wravtex.toml がリポジトリの
        # 部分ディレクトリにある場合は、作業ツリーと同じ相対位置をルートとする
        root = (tree / prefix).resolve()
        past = _load_past(root, options.ref)
        if options.current_env:
            plan = _plan_with_current_env(current, past, root, name, options)
        else:
            plan = _plan_from_ref(current, past, name, options.ref)
        dest = (
            output if output is not None else _default_dest(plan.profile, options.ref)
        )
        try:
            pdf = typeset(root, plan.image, plan.profile, plan.latexmkrc)
        except BuildError as e:
            logs = _keep_logs(plan.profile, dest)
            detail = f"。ログ: {', '.join(map(str, logs))}" if logs else ""
            raise BuildError(f"{e}{detail}") from None
        replace_atomically(pdf, dest)
        return dest


def _load_past(root: Path, ref: str) -> Config | None:
    if not (root / config.CONFIG_FILE).is_file():
        return None
    try:
        return config.load(root)
    except ConfigError as e:
        raise ConfigError(
            f"{ref} の {config.CONFIG_FILE} を読み込めません: {e}"
        ) from None


def _plan_from_ref(current: Config, past: Config | None, name: str, ref: str) -> Plan:
    hint = "作業ツリーのイメージと設定で組版するには --current-env を指定してください"
    if past is None:
        raise ConfigError(
            f"{ref} に {config.CONFIG_FILE} がないため、そのバージョンの設定では組版できません。{hint}"
        )
    if not past.has_profile(name):
        raise ConfigError(
            f"{ref} の {config.CONFIG_FILE} にプロファイル {name} がないため、"
            f"そのバージョンの設定では組版できません。{hint}"
        )
    profile = replace(past.profile(name), out=_out_dir(current, past, name))
    return Plan(image=past.image("texlive"), profile=profile, latexmkrc=None)


def _plan_with_current_env(
    current: Config, past: Config | None, root: Path, name: str, options: Options
) -> Plan:
    in_past = past is not None and past.has_profile(name)
    in_current = current.has_profile(name)
    if not in_past and not in_current:
        raise ConfigError(
            f"プロファイル {name} は、{options.ref} と作業ツリーのどちらの "
            f"{config.CONFIG_FILE} にもありません"
        )
    config.validate_profile_name(name, current.path)

    image = current.image("texlive")
    print(f"イメージ: {image}（作業ツリーの {config.CONFIG_FILE}）")

    if options.main is not None:
        main = Setting(options.main, "--main")
        dir = Setting(Path(options.main).parent.as_posix(), "--main")
        origin = "--main"
    elif in_past:
        assert past is not None
        fields = past.settings(name)
        dir, main = fields["dir"], fields["main"]
        origin = f"{options.ref} の {config.CONFIG_FILE}"
    else:
        fields = current.settings(name)
        dir, main = fields["dir"], fields["main"]
        origin = f"作業ツリーの {config.CONFIG_FILE}"
    manuscript, main_name = config.resolve_manuscript(root, dir, main)
    profile = Profile(
        name=name,
        dir=manuscript,
        main=main_name,
        out=_out_dir(current, past, name),
        build=state.build_dir(root, name),
    )
    print(
        f"ルートファイル: {(manuscript / main_name).relative_to(root).as_posix()}（{origin}）"
    )

    latexmkrc = _choose_latexmkrc(current, root, name, manuscript, options, in_current)
    return Plan(image=image, profile=profile, latexmkrc=latexmkrc)


def _choose_latexmkrc(
    current: Config,
    root: Path,
    name: str,
    manuscript: Path,
    options: Options,
    in_current: bool,
) -> Path | None:
    if options.latexmkrc is not None:
        print(f".latexmkrc: {options.latexmkrc}（--latexmkrc）")
        return _stage_latexmkrc(root, options.latexmkrc)
    for candidate in LATEXMKRC_NAMES:
        if (manuscript / candidate).is_file():
            print(
                f".latexmkrc: {(manuscript / candidate).relative_to(root).as_posix()}"
                f"（{options.ref} の原稿ディレクトリ）"
            )
            return None
    if in_current:
        directory = (current.root / current.settings(name)["dir"].value).resolve()
        for candidate in LATEXMKRC_NAMES:
            source = directory / candidate
            if source.is_file():
                print(f".latexmkrc: {source}（作業ツリーの原稿ディレクトリ）")
                return _stage_latexmkrc(root, source)
    print(".latexmkrc: なし（latexmk の既定の設定で組版します）")
    return None


def _stage_latexmkrc(root: Path, source: Path) -> Path:
    # コンテナからはプロジェクトのルートしか見えないため、ルートの内側へ写す
    dest = state.ensure_state_dir(root) / "latexmkrc"
    shutil.copyfile(source, dest)
    return dest


def _out_dir(current: Config, past: Config | None, name: str) -> Path:
    if current.has_profile(name):
        return current.out_dir(name)
    assert past is not None
    return config.resolve_out(current.root, past.settings(name)["out"])


def _default_dest(profile: Profile, ref: str) -> Path:
    stem = Path(profile.main).stem
    return profile.out / f"{stem}-{_UNSAFE_FILENAME.sub('_', ref)}.pdf"


def _keep_logs(profile: Profile, dest: Path) -> list[Path]:
    kept: list[Path] = []
    log = log_path(profile)
    for source in (log, log.with_suffix(".blg")):
        if source.is_file():
            target = dest.with_suffix(source.suffix)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            kept.append(target)
    return kept
