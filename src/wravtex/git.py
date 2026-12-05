import os
import subprocess
import sys
import tempfile
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from wravtex.errors import UsageError, WravtexError


class GitError(WravtexError):
    pass


def _git(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            ["git", *args],
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
    except FileNotFoundError:
        raise GitError("git コマンドが見つかりません。Git を導入してください") from None


def prefix(root: Path) -> str:
    result = _git(root, "rev-parse", "--show-prefix")
    if result.returncode != 0:
        raise GitError(
            f"{root} は Git のリポジトリの中にありません: {result.stderr.strip()}"
        )
    return result.stdout.strip()


def resolve_commit(root: Path, ref: str) -> str:
    # 先頭が - の ref をオプションと誤認させないよう --end-of-options を指定し、
    # 注釈付きタグをコミットへ解決し、tree や blob を拒否するよう ^{commit} を付ける
    result = _git(
        root,
        "rev-parse",
        "--verify",
        "--quiet",
        "--end-of-options",
        f"{ref}^{{commit}}",
    )
    if result.returncode != 0:
        raise UsageError(f"{ref} は、このリポジトリのコミットを指していません")
    return result.stdout.strip()


@contextmanager
def worktree(
    root: Path, commit: str, parent: Path, keep: bool
) -> Generator[Path, None, None]:
    parent.mkdir(parents=True, exist_ok=True)
    # 同時に実行された build --ref どうしで展開先が衝突しないよう、一意な空の
    # ディレクトリを先に確保する。git worktree add は空のディレクトリへ展開できる
    path = Path(tempfile.mkdtemp(dir=parent, prefix=f"{commit[:12]}-"))
    added = _git(
        root,
        # 論文リポジトリに導入されたフック（DVC の post-checkout が dvc checkout を
        # 実行するなど）を、削除予定の一時的な worktree で実行しないよう無効にする
        "-c",
        f"core.hooksPath={os.devnull}",
        "worktree",
        "add",
        # 同じブランチは複数の worktree でチェックアウトできないため、ブランチ名を
        # 指定された場合も、ブランチを作らずに切り離した HEAD で展開する
        "--detach",
        str(path),
        commit,
    )
    if added.returncode != 0:
        path.rmdir()
        raise GitError(f"worktree を作成できません: {added.stderr.strip()}")
    try:
        yield path
    finally:
        if keep:
            print(
                f"worktree を残しました: {path}\n"
                f"削除するには次のコマンドを実行してください: "
                f'git worktree remove --force "{path}"'
            )
        else:
            _remove(root, path)


def _remove(root: Path, path: Path) -> None:
    # 組版で worktree 内に作られた中間ファイルは未追跡のため、--force がないと削除を拒否される
    removed = _git(root, "worktree", "remove", "--force", str(path))
    if removed.returncode == 0:
        return
    # ディレクトリがすでに消えていて削除に失敗した場合は、残った登録だけを消せばよい
    _git(root, "worktree", "prune")
    if not path.exists():
        return
    print(
        f"wravtex: warning: worktree {path} を削除できません: {removed.stderr.strip()}\n"
        f"wravtex: warning: 次のコマンドで削除してください: "
        f'git worktree remove --force "{path}"',
        file=sys.stderr,
    )
