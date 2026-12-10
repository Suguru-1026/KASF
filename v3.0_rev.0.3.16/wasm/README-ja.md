# KASF WASM kernel archive

このディレクトリには、実行時に使う保全WASM、ABI資料、Module解析資料、回収したC++元ソース、再ビルド用スクリプトが含まれます。

## 主なファイル

- `kasf-kernel-original.wasm` — HTMLから抽出した保全バイナリ。17,706 bytes。
- `manifest.json` — SHA-256、Module exports、関数型、由来、検査結果。
- `ABI-ja.md` — JavaScript adapterから確認できる呼び出し規約。
- `llvm-objdump-disassembly.txt` — LLVMによる命令レベルの逆アセンブル結果。
- `llvm-objdump-sections.txt` — セクション一覧。
- `SOURCE-RECOVERY-ja.md` — 元ソース回収と再ビルド照合の記録。
- `recovered-source/kasf_wasm.cpp` — 回収したC++元ソース。
- `recovered-source/build-validate.sh` — Clang検証ビルドとHTML埋め込み。
- `recovered-source/build-emscripten.sh` — Emscripten向けビルド。
- `recovered-source/embed_wasm.py` — HTML埋め込みと完全一致チェック。

## 再ビルド

プロジェクトルートから実行します。

```bash
bash wasm/recovered-source/build-validate.sh
```

Clang 17で生成した17,706 bytesのWASMは、保全バイナリとSHA-256・全バイトが一致しました。Emscripten版のビルドは別途確認が必要です。

## ランタイムとの関係

KASF本体は従来どおり単一HTMLです。ブラウザー実行時にはHTML内のBase64を読み、Workerごとに独立したWebAssembly Instanceを作成します。`kasf-kernel-original.wasm`は検証・再ビルド比較用の別保存コピーであり、実行時に外部ファイルとして読み込む構成には変更していません。

- `recovered-source/provenance/` — 回収元のRev.0.9.20ソースアーカイブ全体と出所記録。
- `recovered-source/SOURCE-PROVENANCE-ja.md` — 回収元アーカイブ、C++、WASMのハッシュと再生成結果。
