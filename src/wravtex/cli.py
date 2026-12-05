import argparse
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from wravtex import clean, config, init, revision
from wravtex.build import build
from wravtex.errors import UsageError, WravtexError

Handler = Callable[[argparse.Namespace], int]


def _load_config(args: argparse.Namespace) -> config.Config:
    project: Path | None = args.project
    root = project if project is not None else config.find_root(Path.cwd())
    return config.load(root)


def _init(args: argparse.Namespace) -> int:
    project: Path | None = args.project
    target = (project if project is not None else Path.cwd()).resolve()
    result = init.init(target, args.engine, args.image)
    for path in result.written:
        print(f"作成: {path}")
    if result.missing_gitattributes:
        lines = "\n".join(f"  {line}" for line in result.missing_gitattributes)
        print(
            f"{target / init.GITATTRIBUTES} はすでにあるため変更していません。"
            f"次の行を追記することを推奨します:\n{lines}"
        )
    return 0


def _build(args: argparse.Namespace) -> int:
    cfg = _load_config(args)
    ref: str | None = args.ref
    if ref is None:
        used = [
            option
            for option, given in (
                ("--current-env", args.current_env),
                ("--main", args.main is not None),
                ("--latexmkrc", args.latexmkrc is not None),
                ("--keep-worktree", args.keep_worktree),
            )
            if given
        ]
        if used:
            raise UsageError(f"{', '.join(used)} は --ref と同時に指定してください")
        pdf = build(cfg, cfg.profile(args.profile), args.output)
    else:
        options = revision.Options(
            ref=ref,
            current_env=args.current_env,
            main=args.main,
            latexmkrc=args.latexmkrc,
            keep_worktree=args.keep_worktree,
        )
        pdf = revision.build_ref(cfg, args.profile, options, args.output)
    print(f"出力: {pdf}")
    return 0


def _clean(args: argparse.Namespace) -> int:
    if args.profile is None and not args.cache:
        raise UsageError(
            "clean にはプロファイル名と --cache の少なくとも一方を指定してください"
        )
    status = 0
    if args.profile is not None:
        directory = _load_config(args).build_dir(args.profile)
        if clean.remove_build_dir(directory):
            print(f"削除: {directory}")
        else:
            print(f"{directory} はありません")
    if args.cache:
        removed, failed = clean.remove_cache_volumes()
        for name in removed:
            print(f"削除: Docker ボリューム {name}")
        for name, reason in failed.items():
            print(
                f"wravtex: error: Docker ボリューム {name} を削除できません: {reason}",
                file=sys.stderr,
            )
        if not removed and not failed:
            print("削除する Docker ボリュームはありません")
        if failed:
            status = 1
    return status


def _not_implemented(args: argparse.Namespace) -> int:
    raise WravtexError(f"{args.command} は未実装です")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="wravtex",
        description="LaTeX の標準ツールを TeX Live のコンテナで実行する",
    )
    sub = parser.add_subparsers(dest="command", required=True, metavar="<command>")

    def add(
        name: str,
        help: str,
        handler: Handler,
        project_help: str = f"{config.CONFIG_FILE} があるディレクトリ"
        "（省略時は作業ディレクトリから上位へ探す）",
    ) -> argparse.ArgumentParser:
        p = sub.add_parser(name, help=help, description=help)
        p.add_argument("--project", type=Path, help=project_help)
        p.set_defaults(handler=handler)
        return p

    init_cmd = add(
        "init",
        "プロジェクトの雛形を出力する",
        _init,
        project_help="雛形の出力先のディレクトリ（省略時は作業ディレクトリ）",
    )
    init_cmd.add_argument(
        "--engine",
        choices=init.ENGINES,
        default=init.DEFAULT_ENGINE,
        help=f"サンプル原稿の組版に用いるエンジン（既定: {init.DEFAULT_ENGINE}）",
    )
    init_cmd.add_argument(
        "--image",
        help="TeX Live のイメージをダイジェストで固定した参照"
        f"（省略時は {init.LATEST_IMAGE} のダイジェストを取得する）",
    )

    build_cmd = add("build", "原稿を組版して PDF を出力する", _build)
    build_cmd.add_argument("profile", help=f"{config.CONFIG_FILE} のプロファイル名")
    build_cmd.add_argument(
        "-o", "--output", type=Path, help="PDF の保存先（省略時はプロファイルの out）"
    )
    build_cmd.add_argument(
        "--ref",
        help="組版する Git のバージョン（タグやコミット）。省略時は作業ツリーの原稿を組版する",
    )
    build_cmd.add_argument(
        "--current-env",
        action="store_true",
        help="--ref のバージョンを作業ツリーのイメージで組版し、そのバージョンにない設定を作業ツリーから補う",
    )
    build_cmd.add_argument(
        "--main",
        help="--current-env で用いるルートファイル（プロジェクトのルートからの相対パス）",
    )
    build_cmd.add_argument(
        "--latexmkrc", type=Path, help="--current-env で用いる latexmk の設定ファイル"
    )
    build_cmd.add_argument(
        "--keep-worktree",
        action="store_true",
        help="--ref のバージョンを展開した worktree と中間ファイルを削除せずに残す",
    )

    add("diff", "2 つのバージョンの差分 PDF を出力する", _not_implemented)
    clean_cmd = add("clean", "生成物を削除する", _clean)
    clean_cmd.add_argument(
        "profile", nargs="?", help="中間ファイルを削除するプロファイル名"
    )
    clean_cmd.add_argument(
        "--cache",
        action="store_true",
        help="wravtex が作成したフォントキャッシュの Docker ボリュームを削除する",
    )
    add("docx", "原稿を Word 形式に変換する", _not_implemented)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    handler: Handler = args.handler
    try:
        return handler(args)
    except WravtexError as e:
        print(f"wravtex: error: {e}", file=sys.stderr)
        return e.exit_code
