# WASM元ソース回収レポート

## 判定

**元のC++ソースを回収済み。Clangによる再ビルドと、保全バイナリとの完全一致を確認済み。**

逆アセンブルからの推測復元ではなく、過去のソースアーカイブに残っていた生成元コードを発見し、再ビルドで照合した結果です。

## 発見したソースアーカイブ

Library内の`KASF-Rev0.9.20-Temporal-Guards-SourcePackage-WASM-BuildFix.zip`。

回収した`kasf_wasm.cpp`のSHA-256：`19a7801fd363051fa6edb3c165e7a90b1c9cc5c8edfec4cf2bb5b6c188930f4d`。

収録されていた主なファイル：

- `KASF-Rev0.9.19-Three-Worker/src/kasf_wasm.cpp`
- `KASF-Rev0.9.19-Three-Worker/build-validate.sh`
- `KASF-Rev0.9.19-Three-Worker/build-emscripten.sh`
- `KASF-Rev0.9.19-Three-Worker/tools/embed_wasm.py`
- `KASF-Rev0.9.19-Three-Worker/WASM_BUILD_PIPELINE.md`
- `KASF-Rev0.9.19-Three-Worker/WASM_BUILD_PIPELINE_TEST_RESULTS.md`
- `KASF-Rev0.9.19-Three-Worker/tests/test-wasm-build-pipeline.cjs`

本パッケージの`wasm/recovered-source/`には、現在のRev.0.2.16ルートから実行できるように調整したビルドスクリプトと、元のC++ソース・埋め込みツール・検証記録を収録しています。

## バイナリ同一性

| 対象 | サイズ | SHA-256 |
|---|---:|---|
| Rev.0.9.20 HTMLから抽出したWASM | 17,706 bytes | `2a7724def5d3026d08d03a5c0fc0e958d9c627e1266f60e62e35dd06431d4bd4` |
| Rev.0.9.21 HTMLから抽出したWASM | 17,706 bytes | `2a7724def5d3026d08d03a5c0fc0e958d9c627e1266f60e62e35dd06431d4bd4` |
| Rev.0.2.16保全WASM | 17,706 bytes | `2a7724def5d3026d08d03a5c0fc0e958d9c627e1266f60e62e35dd06431d4bd4` |
| 回収C++ソースをClang 17で再ビルド | 17,706 bytes | `2a7724def5d3026d08d03a5c0fc0e958d9c627e1266f60e62e35dd06431d4bd4` |

4つの結果がバイト単位で一致しました。

## 再ビルド

Rev.0.2.16のプロジェクトルートから次を実行します。

```bash
bash wasm/recovered-source/build-validate.sh
```

既定では`KASF-v3.0-Rev0.2.16.html`にWASMを埋め込み、直後に`--check`で完全一致を検証します。出力先やHTMLは環境変数`KASF_WASM_OUT` / `KASF_HTML`で変更できます。

Clang検証ビルドはClang 17で実行し、上記SHA-256と一致しました。Emscriptenビルドスクリプトも回収しましたが、この環境には`em++`がないため、Emscripten版の再ビルドは未実行です。

## 回収範囲と残る注意点

- C++のWASM数値カーネルと、ビルド・HTML埋め込み手順を回収しました。
- 元バイナリと再ビルド結果のSHA-256およびバイト列が一致します。
- `wasm/ABI-ja.md`と`wasm/manifest.json`には、呼び出し規約と保全バイナリの検査結果を引き続き保存しています。
- ClangとEmscriptenは別ツールチェーンです。Emscripten版を使用する場合は、対応SDKで生成し、同じバイナリになるか別途確認してください。

## 回収元アーカイブの封入

今回の再パッケージでは、C++ソースと直接利用するビルドツールだけでなく、回収元の`KASF-Rev0.9.20-Temporal-Guards-SourcePackage-WASM-BuildFix.zip`全体も`wasm/recovered-source/provenance/`へ格納しました。元アーカイブ内のWASM関連テスト、履歴資料、比較用HTMLもそのまま参照できます。

元アーカイブSHA-256：`966d6f6ba93470b10d82954e2c88faf82f8f36e12d8aff4d092041d3db61ebd9`。
