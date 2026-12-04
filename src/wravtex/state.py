from pathlib import Path

DIR_NAME = ".wravtex"


def state_dir(root: Path) -> Path:
    return root / DIR_NAME


def build_dir(root: Path, profile: str) -> Path:
    return state_dir(root) / "build" / profile


def ensure_state_dir(root: Path) -> Path:
    directory = state_dir(root)
    directory.mkdir(exist_ok=True)
    gitignore = directory / ".gitignore"
    if not gitignore.exists():
        gitignore.write_text("*\n", encoding="utf-8")
    return directory
