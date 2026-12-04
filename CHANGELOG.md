# Changelog

[Keep a Changelog](https://keepachangelog.com/ja/1.1.0/) と [Semantic Versioning](https://semver.org/lang/ja/) に準拠する。

## [Unreleased]

### Added

- `wravtex.toml` に記録された TeX Live のイメージを用いて、作業ツリーの原稿を組版する `wravtex build` を追加した
- すぐに組版できるプロジェクトの雛形を出力する `wravtex init` を追加した
- 中間ファイルとフォントキャッシュを削除する `wravtex clean` を追加した
- `wravtex build --ref` で、Git のタグやコミットが指すバージョンの原稿を、そのバージョンの `wravtex.toml` に記録されたイメージとプロファイルで組版できるようにした。`--current-env` を指定すると、`wravtex.toml` のないバージョンも、不足する設定が作業ツリーのプロファイルから補われ、作業ツリーの `wravtex.toml` のイメージで組版される
