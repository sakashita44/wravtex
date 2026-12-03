# AGENTS.md

## 設計

初版の構成と範囲の判断は [Issue #1](https://github.com/sakashita44/wravtex/issues/1) に記録されている。責務の範囲、CLI、設定、実行環境を変更する場合は、この判断に従うこと。

## 依存と実行環境

実行時の依存は Python の標準ライブラリだけとし、`dependencies` にパッケージを追加してはならない。DVC は依存に含めてはならず、PATH 上の `dvc` コマンドとして呼び出すこと。

`.python-version` には `requires-python` の下限のバージョンが指定されている。手元の型検査と CI の共通ジョブを下限のバージョンで実行するため、最新のバージョンへ上げてはならない。最新のバージョンでの検査は、`.github/workflows/ci.yml` の別のジョブで実行される。

TeX Live と pandoc をホストに導入してはならない。組版を伴うテストは Docker で実行する。
