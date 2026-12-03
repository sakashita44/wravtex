# wravtex

wravtex は、Git で管理する LaTeX の論文リポジトリで、過去のバージョンの組版とバージョン間の差分 PDF の生成を、それぞれ 1 つのコマンドで実行する CLI である。

過去のバージョンの原稿を組版する場合や、過去のバージョンとの差分 PDF を生成する場合には、本来、複数のツールを段階的に実行する必要がある。wravtex は、Git、DVC、Docker を呼び出して、これらの処理を 1 つのコマンドで実行する。latexdiff の出力が組版を壊す既知の不具合も、wravtex が補正する。

組版に用いる TeX Live のイメージは、論文リポジトリの `wravtex.toml` にダイジェストで記録する。wravtex は、そのイメージのコンテナで組版を実行する。過去のバージョンは、そのバージョンの `wravtex.toml` に記録されたイメージと原稿の配置で組版されるため、原稿ディレクトリを移動した後でも、当時の構成のまま組版できる。

組版の手順（エンジン、文献処理、実行回数）は、wravtex 独自の設定ではなく、原稿ディレクトリの `.latexmkrc` に定義する。そのため、wravtex を用いない環境でも、TeX Live と latexmk があれば同じ手順で原稿を組版できる。

wravtex 自体を開発する場合は、[開発環境のセットアップ](#開発環境のセットアップ)を参照のこと。

## 前提とするツール

- Docker: 組版はすべて TeX Live のコンテナで実行されるため、その実行環境として用いる。イメージのダイジェストの確認には buildx プラグインを用いる
- uv: wravtex を論文リポジトリの開発用の依存として導入し、実行するために用いる
- Git: 過去のバージョンを組版する操作と、差分 PDF を生成する操作に用いる

過去のバージョンの図版は、Git で管理していれば原稿とともに取り出される。DVC で管理していれば、wravtex が PATH 上の `dvc` コマンドで図版を復元する。DVC で図版を管理する場合は、DVC とリモート用のプラグイン（dvc-ssh など）を、論文リポジトリの依存に追加するか、ホストに導入しておくこと。

## 導入手順

論文リポジトリに wravtex を導入する手順は次のとおりである。

1. 論文リポジトリを uv の管理下に置く（`pyproject.toml` がない場合）
1. wravtex を開発用の依存に追加する
1. `wravtex.toml` を作成する
1. 原稿ディレクトリに `.latexmkrc` を作成する

### 論文リポジトリを uv の管理下に置く

wravtex は、論文リポジトリの開発用の依存として uv で導入する。論文リポジトリのルートに `pyproject.toml` がない場合は、ルートで次のコマンドを実行して作成する。`pyproject.toml` がすでにある場合、この手順を実行する必要はない。

```bash
uv init --bare
```

### wravtex を開発用の依存に追加する

論文リポジトリのルートで次のコマンドを実行すると、wravtex が開発用の依存に追加される。

```bash
uv add --dev git+https://github.com/sakashita44/wravtex
```

導入後は `uv run wravtex` で実行する。サブコマンドの一覧は次のコマンドで確認のこと。

```bash
uv run wravtex --help
```

※ uv が作成する `.venv` は、Git の管理から除外することが推奨される。

### `wravtex.toml` を作成する

wravtex は TeX Live のコンテナで組版する。コンテナ内の TeX からは、コンテナにマウントされたファイルしか参照できない。そのため、組版に用いるファイル（`.tex`、`.latexmkrc`、クラスファイル、文献ファイル、図版など）は、すべてマウントの範囲に含める必要がある。

wravtex は、`wravtex.toml` があるディレクトリをプロジェクトのルートとして扱い、ルート以下をすべてコンテナにマウントする。そのため、`wravtex.toml` は、組版に用いるファイルをすべて含むディレクトリに配置すること。通常は論文リポジトリのルートに配置する。

`wravtex.toml` には、最低限、TeX Live のイメージ（`images.texlive`）と、1 つ以上の原稿のプロファイル（`profiles.<名前>`）を定義する必要がある。例を次に示す。

```toml
[images]
texlive = "texlive/texlive:latest@sha256:<64 桁の 16 進数>"

[profiles.paper]
dir = "paper"
main = "paper/main.tex"
out = "out/paper"
```

`wravtex.toml` に記載するパスは、すべてプロジェクトのルートからの相対パスで指定する。

各項目に記載する内容は次のとおり。

#### TeX Live のイメージ（`[images]`）

`images.texlive` には、組版に用いる TeX Live のイメージを、ダイジェストを含む参照で指定する。

イメージのタグは、Docker Hub の [texlive/texlive のタグ一覧](https://hub.docker.com/r/texlive/texlive/tags)から選ぶ。`latest` は最新の TeX Live を、`TL2025-historic` のように年を含むタグは過去の年の TeX Live を指す。名前に `-doc` や `-src` を含むタグは、文書やソースのファイルを追加したイメージであり、組版には不要である。

選んだタグのダイジェストは、次のコマンドで確認する。出力の先頭にある `Digest` の値（`sha256:` で始まる）を、`@` の後にそのまま記載する。タグは省略してもよい（例: `texlive/texlive@sha256:<64 桁の 16 進数>`）。

```bash
docker buildx imagetools inspect texlive/texlive:latest
```

タグの付いたイメージは定期的に作り直されるため、同じタグが指すイメージは時期によって変わる（`latest` は毎週、年を含むタグは毎月）。ダイジェストを記載すると、タグにかかわらずそのダイジェストのイメージで組版されるため、後からでも記録した時点と同じ環境で組版できる。ただし、そのイメージを Docker Hub から取得できる場合に限られる。

#### 原稿のプロファイル（`[profiles.<名前>]`）

wravtex では、原稿ごとにプロファイルを作成すると、1 つのリポジトリにある複数の原稿を切り替えて組版できる。たとえば、日本語版と英語版、または投稿先ごとのスタイルに合わせた原稿を、それぞれ別のプロファイルとして登録すれば、コマンドの実行時にプロファイル名を変えるだけで、組版する原稿を切り替えられる。

プロファイルは、`wravtex.toml` に `[profiles.<名前>]` のテーブルを追加して登録する。`<名前>` は、組版するときに指定する名前である（[原稿の組版方法](#原稿の組版方法)を参照のこと）。

`[profiles.<名前>]` には、原稿ごとに次の項目を指定する必要がある。

- `dir`: 原稿ディレクトリ。プロジェクトのルートの内側を指定する。latexmk はこのディレクトリで実行され、ディレクトリ内の `.latexmkrc` が読み込まれる
- `main`: LaTeX のルートファイル（`\documentclass` を含むファイル）。原稿ディレクトリ内のファイルを指定する
- `out`: 中間ファイルと PDF の出力先。プロジェクトのルートの内側を指定し、`out/<プロファイル名>` とすることが推奨される。原稿ディレクトリ自体と、原稿ディレクトリを含むディレクトリは指定できないが、原稿ディレクトリ内の専用のディレクトリ（例: `dir = "."`、`out = "out"`）は指定できる。Git の管理から除外することが推奨される

### 原稿ディレクトリに `.latexmkrc` を作成する

組版の手順は、原稿ディレクトリの `.latexmkrc` に、latexmk の通常の書き方で定義する。記述方法は [latexmk のマニュアル](https://ctan.org/pkg/latexmk)を参照のこと。wravtex で組版する場合に注意が必要な点は次のとおりである。

- 出力先: wravtex は出力先を latexmk の `-outdir` で指定する。`.latexmkrc` で `$out_dir` を設定しても、wravtex の指定が優先される。エンジンや biber などのコマンドを定義する場合は、そのコマンドに `-outdir` の指定を受け渡す `%O` を含めなければならない
- PDF の出力: `wravtex build` は、組版の結果として PDF が出力先に作成されることを前提とする。`$pdf_mode` を指定しないなどの理由で PDF が作成されない場合、wravtex はエラーで終了する
- BibTeX の文献ファイル: latexmk は出力先のディレクトリで bibtex を実行し、原稿ディレクトリを文献ファイルの検索パスに加える。そのため、`\bibliography{../bibliography/refs}` のように `../` で始まるパスで文献ファイルを指定しても、bibtex はそのファイルを見つけられない。原稿ディレクトリの外の文献ファイルを参照する場合は、`\bibliography` にはファイル名だけを指定し、`.latexmkrc` で `BIBINPUTS` に絶対パスを追加すること（例: `use Cwd 'abs_path'; ensure_path('BIBINPUTS', abs_path('../bibliography'));`）
- EPS の図版: pdfLaTeX の epstopdf が EPS を自動変換すると、変換後の PDF が原稿ディレクトリに作成される。原稿ディレクトリに生成物を残さないようにする場合は、EPS をあらかじめ PDF に変換して配置すること

`.latexmkrc` の例を示す。

1. LuaLaTeX（luatexja による日本語の組版を含む）の例

    ```perl
    $pdf_mode = 4;
    $lualatex = 'lualatex -interaction=nonstopmode -halt-on-error -file-line-error %O %S';
    ```

1. upLaTeX と upbibtex の例

    ```perl
    $pdf_mode = 3;
    $latex = 'uplatex -interaction=nonstopmode -halt-on-error -file-line-error %O %S';
    $bibtex = 'upbibtex %O %B';
    $dvipdf = 'dvipdfmx %O -o %D %S';
    ```

    ※ pLaTeX では `uplatex` を `platex` に、`upbibtex` を `pbibtex` に置き換える。

1. pdfLaTeX と BibTeX の例

    ```perl
    $pdf_mode = 1;
    $pdflatex = 'pdflatex -interaction=nonstopmode -halt-on-error -file-line-error %O %S';
    ```

## 原稿の組版方法

プロジェクトのルート、またはその配下の任意のディレクトリで、プロファイル名を指定して次のコマンドを実行する。

```bash
uv run wravtex build paper
```

このコマンドを実行すると、`[profiles.paper]` に指定した原稿ディレクトリを作業ディレクトリとして latexmk が実行され、中間ファイルと PDF が `out` に出力される。出力される PDF の名前は、ルートファイルの拡張子を `.pdf` に置き換えたものになる（例: `main.pdf`）。また、`\include` で読み込むファイルの `.aux` を出力できるよう、`.tex` を含むサブディレクトリと同じ構成のディレクトリが `out` に作成される。`-o <パス>` を指定すると、PDF がそのパスにも保存される。組版に失敗した場合、`-o` で指定した保存先にある既存のファイルは変更されない。

`wravtex build` は、作業ディレクトリから上位へたどって最も近い `wravtex.toml` を探し、そのディレクトリをプロジェクトのルートとして扱う。プロジェクトのルートの外から実行する場合は、`--project <ディレクトリ>` で `wravtex.toml` のあるディレクトリを指定する必要がある。`--project` はサブコマンドの後に指定しなければならない（例: `uv run wravtex build --project ../paper-repo paper`）。

## 組版環境の注意

wravtex は、ホストの TeX の設定を組版に用いない。ホストの `~/.latexmkrc`、およびホストの `TEXMFHOME`（`~/texmf` など）に配置したクラスファイルとスタイルファイルは、コンテナから参照されない。ホストに配置したクラスファイルやスタイルファイルを用いる原稿では、それらのファイルをプロジェクトのルートの内側に移すこと。

LuaLaTeX では、初回の組版でフォントキャッシュが生成されるため、処理に時間がかかる。フォントキャッシュは、イメージごとの Docker ボリューム（`wravtex-texmf-` で始まる名前）に保存され、次回以降の組版で再利用される。フォントキャッシュを削除する場合は、次のコマンドでボリュームを確認し、`docker volume rm <ボリューム名>` で削除する。削除しても、次回の組版で再生成される。

```bash
docker volume ls --filter label=io.github.sakashita44.wravtex.image
```

## 開発環境のセットアップ

wravtex のリポジトリ（`https://github.com/sakashita44/wravtex`）をクローンして、リポジトリのルートで次のコマンドを実行すると、開発環境が構築され、フックが有効化される。この節のコマンドは bash の構文で記載しており、Windows では Git Bash などで実行する。

```bash
bash scripts/setup.sh
```

TeX Live のコンテナで組版を実行するテストは、環境変数 `WRAVTEX_TEST_IMAGE` にイメージを指定した場合に限り実行される。CI で用いるイメージは `.github/workflows/ci.yml` で確認のこと。

```bash
WRAVTEX_TEST_IMAGE=texlive/texlive@sha256:<ダイジェスト> uv run pytest
```
