import hashlib
import os
import shutil
import subprocess
import threading
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

import pytest

from wravtex import container
from wravtex import git as wravtex_git
from wravtex.cli import main

IMAGE_V1 = "texlive/texlive:v1@sha256:" + "1" * 64
IMAGE_V2 = "texlive/texlive:v2@sha256:" + "2" * 64


def git(
    cwd: Path, *args: str, env: dict[str, str] | None = None, input: str | None = None
) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=test", "-c", "user.email=test@example.com", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
        env=env,
        input=input,
    ).stdout


def write(root: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def commit(repo: Path, tag: str) -> None:
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", tag)
    git(repo, "tag", tag)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q")
    project = repo / "proj"
    # v0: wravtex を導入する前のバージョン
    write(project, {"paper/main.tex": "v0"})
    commit(repo, "v0")
    write(
        project,
        {
            "wravtex.toml": f'[images]\ntexlive = "{IMAGE_V1}"\n\n'
            '[profiles.paper]\ndir = "paper"\nmain = "paper/main.tex"\nout = "out"\n\n'
            '[profiles.old]\ndir = "paper"\nmain = "paper/main.tex"\nout = "old-out"\n',
            "paper/main.tex": "v1",
            "paper/.latexmkrc": "rc v1",
        },
    )
    commit(repo, "v1")
    git(repo, "mv", "proj/paper", "proj/manuscript")
    write(
        project,
        {
            "wravtex.toml": f'[images]\ntexlive = "{IMAGE_V2}"\n\n'
            '[profiles.paper]\ndir = "manuscript"\nmain = "manuscript/main.tex"\n'
            'out = "pdf"\n',
            "manuscript/main.tex": "v2",
            "manuscript/.latexmkrc": "rc v2",
        },
    )
    commit(repo, "v2")
    # 作業ツリーにだけあるプロファイルと、コミットしていない変更
    with (project / "wravtex.toml").open("a", encoding="utf-8") as f:
        f.write(
            '\n[profiles.draft]\ndir = "manuscript"\nmain = "manuscript/main.tex"\nout = "draft-out"\n'
        )
    (project / "manuscript" / "main.tex").write_text("working", encoding="utf-8")
    write(project, {"untracked.txt": "x"})
    git(repo, "add", "proj/untracked.txt")
    return project


def variant(repo: Path, base: str, remove: Sequence[str], files: dict[str, str]) -> str:
    # HEAD と作業ツリーを動かさずに、base の一部を変えたコミットを作る
    git_dir = Path(git(repo, "rev-parse", "--absolute-git-dir").strip())
    env = {**os.environ, "GIT_INDEX_FILE": str(git_dir / "variant-index")}
    top = Path(git(repo, "rev-parse", "--show-toplevel").strip())
    git(top, "read-tree", base, env=env)
    for name in remove:
        git(top, "rm", "-q", "--cached", name, env=env)
    for name, text in files.items():
        blob = git(top, "hash-object", "-w", "--stdin", input=text).strip()
        info = f"100644,{blob},{name}"
        git(top, "update-index", "--add", "--cacheinfo", info, env=env)
    tree = git(top, "write-tree", env=env).strip()
    (git_dir / "variant-index").unlink()
    return git(top, "commit-tree", tree, "-p", base, "-m", "variant").strip()


def latexmkrc_read(root: Path, workdir: Path, args: Sequence[str]) -> list[str]:
    # latexmk と同じく、-norc がなければ作業ディレクトリの .latexmkrc と latexmkrc の
    # 最初に見つかったものを読み、続けて -r の設定ファイルを読む
    read: list[str] = []
    if "-norc" not in args:
        for name in (".latexmkrc", "latexmkrc"):
            if (workdir / name).is_file():
                read.append((workdir / name).read_text(encoding="utf-8"))
                break
    for i, arg in enumerate(args):
        if arg == "-r":
            path = PurePosixPath(args[i + 1]).relative_to(container.CONTAINER_ROOT)
            read.append((root / path).read_text(encoding="utf-8"))
    return read


@dataclass
class Call:
    root: Path
    image: str
    workdir: Path
    command: list[str]
    main_text: str
    latexmkrc: list[str]


class FakeLatexmk:
    def __init__(self) -> None:
        self.calls: list[Call] = []
        self.status = 0
        self.writes_pdf = True
        self.writes_blg = True
        self.barrier: threading.Barrier | None = None
        self.error: BaseException | None = None

    def __call__(
        self, root: Path, image: str, workdir: Path, command: Sequence[str]
    ) -> int:
        args = list(command)
        main_name = args[-1]
        outdir = next(a for a in args if a.startswith("-outdir="))
        build = root / PurePosixPath(outdir.removeprefix("-outdir=")).relative_to(
            container.CONTAINER_ROOT
        )
        rc = latexmkrc_read(root, workdir, args)
        text = (workdir / main_name).read_text(encoding="utf-8")
        self.calls.append(Call(root, image, workdir, args, text, rc))
        if self.barrier is not None:
            self.barrier.wait(timeout=30)
        if self.error is not None:
            raise self.error
        stem = Path(main_name).stem
        (build / f"{stem}.log").write_text(f"log {text}", encoding="utf-8")
        if self.writes_blg:
            (build / f"{stem}.blg").write_text(f"blg {text}", encoding="utf-8")
        if self.status == 0 and self.writes_pdf:
            (build / f"{stem}.pdf").write_text(f"pdf {text}", encoding="utf-8")
        return self.status


@pytest.fixture
def latexmk(monkeypatch: pytest.MonkeyPatch) -> FakeLatexmk:
    fake = FakeLatexmk()
    monkeypatch.setattr(container, "run", fake)
    return fake


def git_state(project: Path) -> tuple[str, str, str, str]:
    repo = Path(git(project, "rev-parse", "--show-toplevel").strip())
    index = hashlib.sha256((repo / ".git" / "index").read_bytes()).hexdigest()
    return (
        git(project, "status", "--porcelain=v2", "--untracked-files=all"),
        index,
        git(project, "worktree", "list", "--porcelain"),
        git(project, "rev-parse", "HEAD"),
    )


def build(project: Path, *args: str) -> int:
    return main(["build", "--project", str(project), *args])


def test_builds_tag_with_image_and_manuscript_of_that_version(
    repo: Path, latexmk: FakeLatexmk
) -> None:
    assert build(repo, "paper", "--ref", "v1") == 0

    [call] = latexmk.calls
    assert call.image == IMAGE_V1
    assert call.main_text == "v1"
    assert call.latexmkrc == ["rc v1"]
    assert call.workdir.name == "paper"
    # 出力先は作業ツリーのプロファイルの out
    assert (repo / "pdf" / "main-v1.pdf").read_text(encoding="utf-8") == "pdf v1"
    assert not (repo / "out").exists()


@pytest.mark.parametrize("kind", ["commit-hash", "branch", "relative"])
def test_builds_any_expression_of_a_commit(
    repo: Path, latexmk: FakeLatexmk, kind: str
) -> None:
    sha = git(repo, "rev-parse", "v1").strip()
    git(repo, "branch", "old-branch", "v1")
    ref = {"commit-hash": sha, "branch": "old-branch", "relative": "v2~1"}[kind]

    assert build(repo, "paper", "--ref", ref) == 0

    assert latexmk.calls[0].main_text == "v1"
    assert (repo / "pdf" / f"main-{ref}.pdf").read_text(encoding="utf-8") == "pdf v1"


def test_each_version_uses_its_own_image(repo: Path, latexmk: FakeLatexmk) -> None:
    assert build(repo, "paper", "--ref", "v1") == 0
    assert build(repo, "paper", "--ref", "v2") == 0

    assert [c.image for c in latexmk.calls] == [IMAGE_V1, IMAGE_V2]
    assert [c.main_text for c in latexmk.calls] == ["v1", "v2"]


def test_annotated_tag_and_unsafe_characters_in_ref(
    repo: Path, latexmk: FakeLatexmk
) -> None:
    git(repo, "tag", "-a", "release/v1", "-m", "release", "v1")

    assert build(repo, "paper", "--ref", "release/v1") == 0

    assert (repo / "pdf" / "main-release_v1.pdf").is_file()


def test_output_option_saves_pdf_there(
    repo: Path, latexmk: FakeLatexmk, tmp_path: Path
) -> None:
    dest = tmp_path / "result.pdf"

    assert build(repo, "paper", "--ref", "v1", "-o", str(dest)) == 0

    assert dest.read_text(encoding="utf-8") == "pdf v1"
    assert not (repo / "pdf").exists()


def test_profile_only_in_past_version_uses_its_out(
    repo: Path, latexmk: FakeLatexmk
) -> None:
    assert build(repo, "old", "--ref", "v1") == 0

    assert (repo / "old-out" / "main-v1.pdf").read_text(encoding="utf-8") == "pdf v1"


def test_profile_only_in_working_tree_fails_without_current_env(
    repo: Path, latexmk: FakeLatexmk, capsys: pytest.CaptureFixture[str]
) -> None:
    assert build(repo, "draft", "--ref", "v1") == 2

    assert "--current-env" in capsys.readouterr().err
    assert latexmk.calls == []


def test_version_without_config_fails_without_current_env(
    repo: Path, latexmk: FakeLatexmk, capsys: pytest.CaptureFixture[str]
) -> None:
    assert build(repo, "paper", "--ref", "v0") == 2

    err = capsys.readouterr().err
    assert "wravtex.toml" in err
    assert "--current-env" in err
    assert latexmk.calls == []


def test_reproduction_does_not_borrow_working_tree_latexmkrc(
    repo: Path, latexmk: FakeLatexmk
) -> None:
    sha = variant(repo, "v1", ["proj/paper/.latexmkrc"], {})

    assert build(repo, "paper", "--ref", sha) == 0

    [call] = latexmk.calls
    assert call.latexmkrc == []


@pytest.mark.parametrize("current_env", [False, True])
def test_broken_config_of_version_is_not_replaced(
    repo: Path, latexmk: FakeLatexmk, current_env: bool
) -> None:
    sha = variant(repo, "v1", [], {"proj/wravtex.toml": "[images\n"})
    option = ["--current-env"] if current_env else []

    assert build(repo, "paper", "--ref", sha, *option) == 2

    assert latexmk.calls == []


def test_reproduction_requires_image_of_version(
    repo: Path, latexmk: FakeLatexmk
) -> None:
    config = '[profiles.paper]\ndir = "paper"\nmain = "paper/main.tex"\nout = "out"\n'
    sha = variant(repo, "v1", [], {"proj/wravtex.toml": config})

    assert build(repo, "paper", "--ref", sha) == 2

    assert latexmk.calls == []


def test_current_env_uses_working_tree_image_and_past_settings(
    repo: Path, latexmk: FakeLatexmk, capsys: pytest.CaptureFixture[str]
) -> None:
    assert build(repo, "paper", "--ref", "v1", "--current-env") == 0

    [call] = latexmk.calls
    assert call.image == IMAGE_V2
    assert call.main_text == "v1"
    assert call.latexmkrc == ["rc v1"]
    lines = capsys.readouterr().out.splitlines()
    assert any(IMAGE_V2 in line and "作業ツリー" in line for line in lines)
    assert any("paper/main.tex" in line and "v1" in line for line in lines)
    assert any("paper/.latexmkrc" in line and "v1" in line for line in lines)


def test_current_env_main_option_overrides_past_profile(
    repo: Path, latexmk: FakeLatexmk, capsys: pytest.CaptureFixture[str]
) -> None:
    sha = variant(repo, "v1", [], {"proj/alt/other.tex": "alt"})

    assert (
        build(repo, "paper", "--ref", sha, "--current-env", "--main", "alt/other.tex")
        == 0
    )

    [call] = latexmk.calls
    assert call.image == IMAGE_V2
    assert call.main_text == "alt"
    assert call.workdir.name == "alt"
    # alt/ に .latexmkrc がないため、作業ツリーのプロファイルの原稿ディレクトリのものを読む
    assert call.latexmkrc == ["rc v2"]
    assert (repo / "pdf" / f"other-{sha}.pdf").is_file()
    lines = capsys.readouterr().out.splitlines()
    assert any("alt/other.tex" in line and "--main" in line for line in lines)


def test_current_env_on_version_without_config(
    repo: Path, latexmk: FakeLatexmk, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        build(repo, "paper", "--ref", "v0", "--current-env", "--main", "paper/main.tex")
        == 0
    )

    [call] = latexmk.calls
    assert call.image == IMAGE_V2
    assert call.main_text == "v0"
    # v0 に .latexmkrc がないため、作業ツリーのプロファイルの原稿ディレクトリのものを読む
    assert call.latexmkrc == ["rc v2"]
    assert (repo / "pdf" / "main-v0.pdf").read_text(encoding="utf-8") == "pdf v0"
    lines = capsys.readouterr().out.splitlines()
    assert any(".latexmkrc" in line and "作業ツリー" in line for line in lines)


def test_current_env_without_any_latexmkrc_uses_latexmk_defaults(
    repo: Path, latexmk: FakeLatexmk, capsys: pytest.CaptureFixture[str]
) -> None:
    (repo / "manuscript" / ".latexmkrc").unlink()

    assert (
        build(repo, "paper", "--ref", "v0", "--current-env", "--main", "paper/main.tex")
        == 0
    )

    [call] = latexmk.calls
    assert call.latexmkrc == []
    lines = capsys.readouterr().out.splitlines()
    assert any(".latexmkrc" in line and "なし" in line for line in lines)


def test_current_env_falls_back_to_working_tree_profile(
    repo: Path, latexmk: FakeLatexmk, capsys: pytest.CaptureFixture[str]
) -> None:
    # 作業ツリーの draft は manuscript/ を指すが、v1 には manuscript/ がない
    assert build(repo, "draft", "--ref", "v1", "--current-env") == 2
    assert latexmk.calls == []
    capsys.readouterr()

    assert build(repo, "draft", "--ref", "v2", "--current-env") == 0
    assert latexmk.calls[0].main_text == "v2"
    assert (repo / "draft-out" / "main-v2.pdf").is_file()
    lines = capsys.readouterr().out.splitlines()
    assert any("manuscript/main.tex" in line and "作業ツリー" in line for line in lines)


def test_current_env_with_profile_only_in_past_version_uses_its_out(
    repo: Path, latexmk: FakeLatexmk
) -> None:
    assert build(repo, "old", "--ref", "v1", "--current-env") == 0

    assert latexmk.calls[0].image == IMAGE_V2
    assert (repo / "old-out" / "main-v1.pdf").read_text(encoding="utf-8") == "pdf v1"


def test_latexmkrc_option_overrides_past_latexmkrc(
    repo: Path, latexmk: FakeLatexmk, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rc = tmp_path / "custom.latexmkrc"
    rc.write_text("custom", encoding="utf-8")

    assert (
        build(repo, "paper", "--ref", "v1", "--current-env", "--latexmkrc", str(rc))
        == 0
    )

    # 対象のバージョンの原稿ディレクトリの .latexmkrc は読まれない
    assert latexmk.calls[0].latexmkrc == ["custom"]
    lines = capsys.readouterr().out.splitlines()
    assert any(str(rc) in line and "--latexmkrc" in line for line in lines)


@pytest.mark.parametrize(
    "args",
    [
        ["--ref", "v1", "--main", "paper/main.tex"],
        ["--ref", "v1", "--main", ""],
        ["--ref", "v1", "--latexmkrc", "{rc}"],
        ["--ref", "v1", "--current-env", "--latexmkrc", "no-such-file"],
        ["--ref", "v1", "--current-env", "--main", "paper/no-such.tex"],
        ["--ref", "v1", "--current-env", "--main", "paper"],
        ["--ref", "v1", "--current-env", "--main", "../outside.tex"],
        ["--ref", "v1", "--current-env", "--main", ""],
        ["--current-env"],
        ["--main", "paper/main.tex"],
        ["--latexmkrc", "{rc}"],
        ["--keep-worktree"],
    ],
)
def test_options_rejected(
    repo: Path, latexmk: FakeLatexmk, tmp_path: Path, args: list[str]
) -> None:
    # --latexmkrc には実在するファイルを渡し、ファイルがないことによる拒否と区別する
    rc = tmp_path / "custom.latexmkrc"
    rc.write_text("custom", encoding="utf-8")
    (repo.parent / "outside.tex").write_text("outside", encoding="utf-8")
    before = git_state(repo)

    assert build(repo, "paper", *(a.replace("{rc}", str(rc)) for a in args)) == 2

    assert latexmk.calls == []
    assert git_state(repo) == before


def test_unknown_ref_fails(repo: Path, latexmk: FakeLatexmk) -> None:
    before = git_state(repo)

    assert build(repo, "paper", "--ref", "no-such-tag") == 2

    assert git_state(repo) == before


@pytest.mark.parametrize("outcome", ["success", "latexmk-error", "no-pdf", "interrupt"])
def test_git_state_is_unchanged(
    repo: Path, latexmk: FakeLatexmk, tmp_path: Path, outcome: str
) -> None:
    # 保存先を作業ツリーの外にして、PDF とログが未追跡のファイルとして現れないようにする
    dest = str(tmp_path / "result.pdf")
    before = git_state(repo)
    if outcome == "latexmk-error":
        latexmk.status = 1
    if outcome == "no-pdf":
        latexmk.writes_pdf = False
    if outcome == "interrupt":
        latexmk.error = KeyboardInterrupt()

    if outcome == "interrupt":
        with pytest.raises(KeyboardInterrupt):
            build(repo, "paper", "--ref", "v1", "-o", dest)
    else:
        expected = 0 if outcome == "success" else 1
        assert build(repo, "paper", "--ref", "v1", "-o", dest) == expected

    assert git_state(repo) == before
    assert list((repo / ".wravtex" / "worktrees").iterdir()) == []


def test_failed_build_keeps_logs_and_existing_pdf(
    repo: Path, latexmk: FakeLatexmk, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf = repo / "pdf" / "main-v1.pdf"
    pdf.parent.mkdir()
    pdf.write_text("previous", encoding="utf-8")
    latexmk.status = 1

    assert build(repo, "paper", "--ref", "v1") == 1

    assert pdf.read_text(encoding="utf-8") == "previous"
    assert (repo / "pdf" / "main-v1.log").read_text(encoding="utf-8") == "log v1"
    assert (repo / "pdf" / "main-v1.blg").read_text(encoding="utf-8") == "blg v1"
    assert str(repo / "pdf" / "main-v1.log") in capsys.readouterr().err


def test_failed_build_without_blg_keeps_only_log(
    repo: Path, latexmk: FakeLatexmk
) -> None:
    latexmk.status = 1
    latexmk.writes_blg = False

    assert build(repo, "paper", "--ref", "v1") == 1

    assert sorted(p.name for p in (repo / "pdf").iterdir()) == ["main-v1.log"]


def test_build_without_pdf_keeps_logs(repo: Path, latexmk: FakeLatexmk) -> None:
    latexmk.writes_pdf = False

    assert build(repo, "paper", "--ref", "v1") == 1

    assert sorted(p.name for p in (repo / "pdf").iterdir()) == [
        "main-v1.blg",
        "main-v1.log",
    ]


def test_failed_build_with_output_option_keeps_logs_beside_it(
    repo: Path, latexmk: FakeLatexmk, tmp_path: Path
) -> None:
    latexmk.status = 1
    dest = tmp_path / "out" / "result.pdf"
    dest.parent.mkdir()
    dest.write_text("previous", encoding="utf-8")

    assert build(repo, "paper", "--ref", "v1", "-o", str(dest)) == 1

    assert dest.read_text(encoding="utf-8") == "previous"
    assert (tmp_path / "out" / "result.log").read_text(encoding="utf-8") == "log v1"
    assert (tmp_path / "out" / "result.blg").read_text(encoding="utf-8") == "blg v1"


@pytest.mark.parametrize("status", [0, 1])
def test_keep_worktree_leaves_worktree(
    repo: Path, latexmk: FakeLatexmk, capsys: pytest.CaptureFixture[str], status: int
) -> None:
    latexmk.status = status

    assert build(repo, "paper", "--ref", "v1", "--keep-worktree") == status

    [kept] = list((repo / ".wravtex" / "worktrees").iterdir())
    try:
        assert (kept / "proj" / ".wravtex" / "build" / "paper" / "main.log").is_file()
        assert kept.as_posix() in git(repo, "worktree", "list")
        lines = capsys.readouterr().out.splitlines()
        assert any(
            "git worktree remove" in line and str(kept) in line for line in lines
        )
    finally:
        git(repo, "worktree", "remove", "--force", str(kept))


@pytest.mark.parametrize("status", [0, 1])
def test_failure_to_remove_worktree_keeps_result_and_warns(
    repo: Path,
    latexmk: FakeLatexmk,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    status: int,
) -> None:
    latexmk.status = status
    real = getattr(wravtex_git, "_git")  # noqa: B009

    def fail_remove(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
        if args[:2] == ("worktree", "remove"):
            return subprocess.CompletedProcess(args, 1, "", "locked")
        return real(cwd, *args)

    monkeypatch.setattr(wravtex_git, "_git", fail_remove)

    assert build(repo, "paper", "--ref", "v1") == status

    [left] = list((repo / ".wravtex" / "worktrees").iterdir())
    try:
        assert (repo / "pdf" / "main-v1.pdf").is_file() == (status == 0)
        err = capsys.readouterr().err
        assert "git worktree remove" in err
        assert str(left) in err
    finally:
        git(repo, "worktree", "remove", "--force", str(left))


def test_concurrent_builds_do_not_interfere(
    repo: Path, latexmk: FakeLatexmk, capsys: pytest.CaptureFixture[str]
) -> None:
    sha = git(repo, "rev-parse", "v1").strip()
    refs = ("v1", sha, "v2")
    # 3 つの実行が組版の途中で必ず重なるようにする。v1 と sha は同じコミットを指す
    barrier = threading.Barrier(len(refs))
    latexmk.barrier = barrier
    results: dict[str, int] = {}

    def run(ref: str) -> None:
        try:
            results[ref] = build(repo, "paper", "--ref", ref)
        finally:
            # 組版に至らずに終わった実行があれば、ほかの実行を待たせずに失敗させる
            if results.get(ref) != 0:
                barrier.abort()

    threads = [threading.Thread(target=run, args=(ref,)) for ref in refs]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert results == {ref: 0 for ref in refs}, capsys.readouterr().err
    assert len({call.root for call in latexmk.calls}) == len(refs)
    for ref, text in zip(refs, ("v1", "v1", "v2"), strict=True):
        pdf = repo / "pdf" / f"main-{ref}.pdf"
        assert pdf.read_text(encoding="utf-8") == f"pdf {text}"
    assert git(repo, "worktree", "list").count("\n") == 1


def test_does_not_touch_other_worktrees_or_working_tree_build(
    repo: Path, latexmk: FakeLatexmk
) -> None:
    # 実行中の別の build --ref が展開した worktree と、作業ツリーの組版の中間ファイル
    other = repo / ".wravtex" / "worktrees" / "other-run"
    git(repo, "worktree", "add", "-q", "--detach", str(other), "v1")
    intermediate = repo / ".wravtex" / "build" / "paper" / "main.aux"
    intermediate.parent.mkdir(parents=True)
    intermediate.write_text("aux", encoding="utf-8")
    try:
        assert build(repo, "paper", "--ref", "v2") == 0

        assert (other / "proj" / "paper" / "main.tex").is_file()
        assert other.as_posix() in git(repo, "worktree", "list")
        assert intermediate.read_text(encoding="utf-8") == "aux"
    finally:
        git(repo, "worktree", "remove", "--force", str(other))


def test_project_at_top_level_of_repository(
    tmp_path: Path, latexmk: FakeLatexmk
) -> None:
    project = tmp_path / "top"
    project.mkdir()
    git(project, "init", "-q")
    write(
        project,
        {
            "wravtex.toml": f'[images]\ntexlive = "{IMAGE_V1}"\n\n'
            '[profiles.paper]\ndir = "paper"\nmain = "paper/main.tex"\nout = "out"\n',
            "paper/main.tex": "top v1",
        },
    )
    commit(project, "v1")
    (project / "paper" / "main.tex").write_text("working", encoding="utf-8")

    assert build(project, "paper", "--ref", "v1") == 0

    assert latexmk.calls[0].main_text == "top v1"
    assert (project / "out" / "main-v1.pdf").read_text(encoding="utf-8") == "pdf top v1"


def test_worktree_directory_already_gone_is_not_reported(
    repo: Path,
    latexmk: FakeLatexmk,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    real = getattr(wravtex_git, "_git")  # noqa: B009

    def remove_directory_then_fail(
        cwd: Path, *args: str
    ) -> subprocess.CompletedProcess[str]:
        if args[:2] == ("worktree", "remove"):
            shutil.rmtree(args[-1])
            return subprocess.CompletedProcess(args, 1, "", "not a working tree")
        return real(cwd, *args)

    monkeypatch.setattr(wravtex_git, "_git", remove_directory_then_fail)

    assert build(repo, "paper", "--ref", "v1") == 0

    assert "warning" not in capsys.readouterr().err
    assert len(git(repo, "worktree", "list").splitlines()) == 1
