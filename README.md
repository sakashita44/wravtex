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
1. プロジェクトの雛形を出力する（新しく原稿を書き始める場合）

既存の原稿に wravtex を導入する場合は、「プロジェクトの雛形を出力する」の代わりに、[プロジェクトの設定](#プロジェクトの設定)に従って `wravtex.toml` と `.latexmkrc` を作成する。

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

### プロジェクトの雛形を出力する

論文リポジトリのルートで次のコマンドを実行すると、すぐに組版できる最小の構成が出力される。

```bash
uv run wravtex init
```

出力されるファイルは次のとおり。

- `wravtex.toml`: TeX Live のイメージとプロファイル `paper` を定義した設定ファイル
- `paper/main.tex`、`paper/refs.bib`: 文献を 1 件引用するサンプル原稿
- `paper/.latexmkrc`: 選択したエンジンで組版する latexmk の設定
- `.gitattributes`: `.tex` などの改行コードを LF に統一する設定

`--engine` には、サンプル原稿の組版に用いるエンジンとして `lualatex`（LuaLaTeX と biber、既定）、`pdflatex`（pdfLaTeX と BibTeX）、`uplatex`（upLaTeX と upBibTeX）のいずれかを指定する。

TeX Live のイメージは、実行時点の `texlive/texlive:latest` のダイジェストで `wravtex.toml` に記録される。ダイジェストを取得できない場合は警告が表示され、wravtex に組み込まれた既定のイメージ（TeX Live 2025）が記録される。任意のイメージを記録する場合は、`--image` にダイジェストを含む参照を指定する。

`.gitattributes` 以外の出力ファイルのいずれかがすでに存在する場合、`init` は何も書き込まずに、該当するファイルを表示して終了する。`.gitattributes` がすでに存在する場合、そのファイルは変更されず、追記を推奨する行が表示される。

雛形が出力された後は、そのまま次のコマンドでサンプル原稿を組版できる（[原稿の組版方法](#原稿の組版方法)を参照のこと）。

```bash
uv run wravtex build paper
```

## プロジェクトの設定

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
out = "out"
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
- `out`: 組版した PDF の保存先ディレクトリ。プロジェクトのルートの内側で、`.wravtex/` の外側を指定する。PDF を Git で管理するかどうかは任意に選択できる

プロファイル名は、中間ファイルを格納するディレクトリ（`.wravtex/build/<プロファイル名>/`）の名前になる。そのため、`/ \ : * ? " < > |` や制御文字を含む名前、ピリオドまたは空白で終わる名前、Windows の予約名（`CON`、`NUL` など）は指定できない。

### 原稿ディレクトリに `.latexmkrc` を作成する

組版の手順は、原稿ディレクトリの `.latexmkrc` に、latexmk の通常の書き方で定義する。記述方法は [latexmk のマニュアル](https://ctan.org/pkg/latexmk)を参照のこと。wravtex で組版する場合に注意が必要な点は次のとおりである。

- 中間ファイルの出力先: wravtex は、出力先のディレクトリ（`.wravtex/build/<プロファイル名>/`）を latexmk の `-outdir` で指定する。`.latexmkrc` で `$out_dir` を設定しても、wravtex の指定が優先される。エンジンや biber などのコマンドを定義する場合は、`-outdir` の指定を渡す `%O` をそのコマンドに含めなければならない
- PDF の出力: `wravtex build` は、組版によって中間ファイルの出力先に PDF が作成されることを前提に動作する。`$pdf_mode` を指定しないなどの理由で PDF が作成されない場合、`wravtex build` はエラーで終了する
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

プロジェクトのルートまたはその配下の任意のディレクトリで、プロファイル名を指定して次のコマンドを実行する。

```bash
uv run wravtex build paper
```

このコマンドを実行すると、`[profiles.paper]` に指定した原稿ディレクトリを作業ディレクトリとして latexmk が実行される。組版に成功した場合は、PDF が `out` に保存される。出力される PDF のファイル名は、ルートファイルの拡張子を `.pdf` に置き換えた名前になる（例: `main.pdf`）。`-o <パス>` を指定した場合は、`out` の代わりに指定したパスに PDF が保存される。組版に失敗した場合、保存先の既存の PDF は変更されない。

中間ファイル（`.aux`、`.log`、`.bbl` など）は、プロジェクトのルートの `.wravtex/build/<プロファイル名>/` に出力され、次回の組版で再利用される。組版に失敗した場合は、エラーメッセージに表示される、このディレクトリ内のログを確認すること。`\include` で読み込むファイルの `.aux` を出力できるよう、このディレクトリには `.tex` を含むサブディレクトリと同じ階層構成のディレクトリが作成される。

※ `.wravtex/` は wravtex が管理するディレクトリであり、その配下に配置される `.gitignore` によって Git の管理から除外される。

`wravtex build` は、作業ディレクトリから上位へたどって最も近い `wravtex.toml` を探し、そのディレクトリをプロジェクトのルートとして扱う。プロジェクトのルートの外から実行する場合は、`--project <ディレクトリ>` で `wravtex.toml` のあるディレクトリを指定する必要がある。`--project` はサブコマンドの後に指定しなければならない（例: `uv run wravtex build --project ../paper-repo paper`）。

## 生成物の削除

中間ファイルを削除する場合は、プロファイル名を指定して次のコマンドを実行する。このコマンドは、エンジンを変更した後など、前回の中間ファイルが原因で組版に失敗する場合に用いる。実行すると `.wravtex/build/<プロファイル名>/` だけが削除され、`out` や `-o` で保存した PDF と原稿ディレクトリは変更されない。

```bash
uv run wravtex clean paper
```

`--cache` を指定すると、wravtex が作成したフォントキャッシュの Docker ボリューム（[組版環境の注意](#組版環境の注意)を参照のこと）がすべて削除される。このボリュームはすべてのプロジェクトで共有されているため、`wravtex.toml` がなくてもこのコマンドを実行できる。実行中または停止中のコンテナが使用しているボリュームは削除されず、理由が表示される。この場合、終了コードは 1 になる。

```bash
uv run wravtex clean --cache
```

## 組版環境の注意

wravtex は、ホストの TeX の設定を組版に用いない。ホストの `~/.latexmkrc`、およびホストの `TEXMFHOME`（`~/texmf` など）に配置したクラスファイルとスタイルファイルは、コンテナから参照されない。ホストに配置したクラスファイルやスタイルファイルを用いる原稿では、それらのファイルをプロジェクトのルートの内側に移すこと。

LuaLaTeX では、初回の組版でフォントキャッシュが生成されるため、処理に時間がかかる。生成されたキャッシュは、イメージごとの Docker ボリューム（名前は `wravtex-texmf-` で始まる）に保存され、次回以降の組版で再利用される。削除した場合は次回の組版で再生成される（削除方法は[生成物の削除](#生成物の削除)を参照のこと）。

## 開発環境のセットアップ

wravtex のリポジトリ（`https://github.com/sakashita44/wravtex`）をクローンして、リポジトリのルートで次のコマンドを実行すると、開発環境が構築され、フックが有効化される。この節のコマンドは bash の構文で記載しており、Windows では Git Bash などで実行する。

```bash
bash scripts/setup.sh
```

TeX Live のコンテナで組版するテストは、環境変数 `WRAVTEX_TEST_IMAGE` にイメージを指定した場合に限り実行される。このテストでは `wravtex clean --cache` が実行されるため、ホスト上にある wravtex のフォントキャッシュの Docker ボリュームはすべて削除される。CI で用いるイメージは `.github/workflows/ci.yml` で確認のこと。

```bash
WRAVTEX_TEST_IMAGE=texlive/texlive@sha256:<ダイジェスト> uv run pytest
```
