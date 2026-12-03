# AGENTS.md

## 設計

初版の構成と範囲の判断は [Issue #1](https://github.com/sakashita44/wravtex/issues/1) に記録されている。責務の範囲、CLI、設定、実行環境を変更する場合は、この判断に従うこと。

## 依存と実行環境

wravtex の実行時の依存（`pyproject.toml` の `dependencies`）は、原則として Python の標準ライブラリに限る。wravtex は論文リポジトリの uv 環境に解析用のパッケージと一緒に導入されるため、依存を増やすと衝突の原因になる。DVC は wravtex の依存に含めず、PATH 上の `dvc` コマンドとして呼び出す。リモート用のプラグインはリモートの種類ごとに異なり、論文リポジトリ側で導入する必要があるため。

`.python-version` には `requires-python` の下限のバージョンが指定されている。手元の型検査と CI の共通ジョブを下限のバージョンで実行するため、最新のバージョンへ上げてはならない。最新のバージョンでの検査は、`.github/workflows/ci.yml` の別のジョブで実行される。

TeX Live と pandoc をホストに導入してはならない。組版を伴うテストは Docker で実行する。
