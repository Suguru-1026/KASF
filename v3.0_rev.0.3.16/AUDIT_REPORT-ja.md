# KASF v3.0 Rev.0.1.3 — 実装・回帰監査レポート

**監査日：2026-11-18**  
**統合基準：KASF 2.0 Evolution Rev.0.9.20の3保存経路 + Rev.0.9.21のOPFS強化 + KASF v3.0 Rev.0.1.1のFeature Policy**  
**対象：物理ディスク保存復元 / チェックポイント整合性 / Runtime Configuration**

## 1. Rev.0.1.3の追加変更

| 領域 | 変更 | 状態 |
|---|---|---|
| OPFS | Rev.0.9.21由来の二重データバンク・二重ジャーナル経路を維持 | 実装済み・既存回帰試験PASS |
| 物理ディスク | ユーザー指定フォルダーへheader + chunk files + dual journalを保存する経路を復元 | 実装済み・仮想FS試験PASS |
| 直接逐次保存 | 選択した最終`.kasf`への順次書き込みを維持 | 実装・静的経路試験済み。実機未確認 |
| Blob | メモリ上で完成KASFを組み立てる別方式を維持 | 実装・静的経路試験済み |
| KCP1 | OPFS / 物理ディスクの双方でImport / Export | 実装済み・仮想FS試験PASS |
| 物理メタデータ | 構造検証、任意旧形式CRC互換、新規metadata CRC32C | 実装済み・仮想FS試験PASS |
| 物理journal | 最新世代が無効なら旧世代のpayloadを検証してfallback | 実装済み・仮想FS試験PASS |
| Chunk書き込み | 書き込み後読み戻し・CRC、commit前の最新chunk確認 | 実装済み・仮想FS試験PASS |
| 孤立データ | ジャーナルなしでheader/chunkが残る場合に新規上書きを拒否 | 実装済み・仮想FS試験PASS |
| 手動削除 | 物理側で参照チェックポイントを残したままpayloadを消す操作をガード | 実装済み・静的試験PASS |
| Config Key | 入れ子のFeature Policyを再帰的にソートして比較 | 実装済み・動的試験PASS |
| Runtime Config | 新音源 / 非永続ジョブ時に古いメモリ上のcheckpoint参照を解除 | 実装済み・構文/統合試験PASS |

## 2. 保存方式の意味

| UI値 | 役割 | 再開 | 実装の概要 |
|---|---|---:|---|
| `opfs` | 永続保存方式1 | 対応 | Origin専用領域、active data banks、二重journal |
| `disk-folder` | 永続保存方式2 | 対応 | 選択フォルダーの`KASF_Rev099/`に`header.bin`、`chunk-*.bin`、二重checkpointを保存。完了時`active.kasf`へ結合 |
| `disk` | 永続保存方式3 | 非対応 | `showSaveFilePicker()`で選択した最終`.kasf`へ直接逐次書き込み |
| `blob` | メモリ方式 / fallback | 非対応 | Blobを組み立てて保存。永続中間checkpointを持たない |

`.kcp`は4番目の保存方法ではない。部分KASFデータとcheckpoint metadataを運搬するKCP1コンテナであり、読込時にOPFSまたは物理ディスクの保存先へ復元する。

## 3. 物理ディスク方式の安全性

- `KASF_Rev099/`以下の既知ファイルと`chunk-########.bin`だけを管理する。親フォルダーや他のファイルを列挙・変更しない。
- 書き込み後にファイルサイズとCRC32Cを読み戻す。
- 新規journalは`metaCRC32C`を持つ。Rev.0.9.20以前やKCP1由来でmetadata CRC fieldがない形式は、構造・payload CRCが正常な場合に互換読込する。
- `readMeta({verifyPayload:true})`では新しい世代から順にpayloadを検証し、無効であれば以前の有効世代を探す。
- 以前の世代へfallbackした場合、その世代の確定prefixより後ろにある許可済みchunkファイルだけを未確定tailとして削除する。
- journalがないのにheader / chunk / active dataが残っている場合、新規処理による上書きを拒否する。
- 物理KCPを書き出す前にもcheckpointとpayloadの検証を行う。
- 物理ディスクマネージャーは、journalが参照しているpayloadをjournalを残したまま単独削除できないようにする。

## 4. チェックポイント設定互換性

`configKey`に含まれるオブジェクトを再帰的にkey sortして比較します。たとえば、`featurePolicy.requested.hpss`の値だけが異なる場合も不一致として検出します。これにより、処理途中で異なるRecovery構成やWASM/JavaScript数値経路へ切り替えて再開することを防ぎます。

音源はファイルサイズとサンプル領域CRC32Cで照合します。処理計画は既存の保存済みchunk boundaryをRAM上限内で復元できる場合に再利用します。

## 5. 維持している不変条件

- KASF v1のヘッダーと成分シリアライズ形式は変更しない。
- Reader v1.2の合成処理は変更しない。
- OPFSのデータバンク・二重journal commit順は保持する。
- `.kcp`はKCP1のヘッダー構造を維持する。
- A/B encoder + C analysisのWorker構成を維持する。
- ZIPの単一ルートフォルダー形式と単一HTML本体を維持する。

## 6. 自動テスト結果

`RUN_TESTS.sh`をNode.js環境で実行し、全テストがPASSすることを確認。

- OPFS manual manager: file allowlist / deletion dependency / path traversal / unrelated files
- OPFS journal: structural integrity / CRC / torn-tail / fallback / recovery / KCP import-export
- HTML JavaScript syntax: 全6実行scriptブロック
- Temporal guards: phase jump / spike / attack / musical-noise guard
- Worker architecture: mono split / stereo order / surround merge / phase seam
- Feature Policy: AUTO / ON / OFF / quality profile / explicit overrides / JARS rules
- Runtime config: immutable WASM selection / Worker recycle / checkpoint config / UI lock / output names
- Storage routes: OPFS / physical folder / direct file / Blob / KCP handler routing
- Nested config identity: property order normalization and nested requested-feature mismatch
- Physical storage integration (fake File System Access API): reset / append / journal / metadata CRC / previous-generation fallback / chunk-tail cleanup / KCP export-import / KASF reconstruction / orphan protection

### 実機で未検証

この環境のNode.jsテストはブラウザーのFile System Access APIを完全に再現するものではありません。以下は実機試験が必要です。

1. Chrome / Chromebookで`showDirectoryPicker()`の実利用と、ブラウザー再起動後の再選択
2. 実フォルダーでの大量chunk保存と長時間KASF生成
3. OPFSの容量不足・ブラウザー終了・OS強制終了時の復旧
4. 直接逐次保存のファイル確定・中断時のファイル状態
5. 音源カテゴリ別の聴感品質・処理時間・出力サイズ

したがって、自動テストPASSは実機での音質や長時間処理の保証を意味しない。

## 8. WASMの由来・再ビルド可能性監査（Rev.0.1.3）

### 8.1 回収・同一性

ユーザー提供のRev.0.9.20 HTMLの`kasf-wasm-binary` Base64領域から17,706 bytesのWASMを抽出し、無変更で`wasm/kasf-kernel-original.wasm`へ保全しました。Rev.0.1.2のHTML内WASMともバイト単位で一致します。

SHA-256：`2a7724def5d3026d08d03a5c0fc0e958d9c627e1266f60e62e35dd06431d4bd4`

### 8.2 Module inspection

- WebAssembly Core Module version 1 / imports 0 / custom sections 0。
- 14 exports（memory 1、function 13）。
- `kasf_simd_enabled()`はNode.js環境で1を返す。
- Linear MemoryはNode.js実行時に16 MiB。`kasf_reset_heap()`後の先頭割り当ては65,576。
- LLVM `llvm-objdump`による命令逆アセンブルとsection一覧を保存。

### 8.3 回収した元ソースとビルド情報

Library内で`KASF-Rev0.9.20-Temporal-Guards-SourcePackage-WASM-BuildFix.zip`を発見しました。次の元ファイルが含まれています。

- `src/kasf_wasm.cpp` — KASF Rev.0.9.16 numerical kernelのC++実装。
- `build-validate.sh` — Clang / `wasm32-unknown-unknown`向け検証ビルド。
- `build-emscripten.sh` — Emscripten向けビルド設定。
- `tools/embed_wasm.py` — HTMLのWASM領域へBase64埋め込み・照合。
- `WASM_BUILD_PIPELINE.md` / `WASM_BUILD_PIPELINE_TEST_RESULTS.md` — ビルド経路と検証記録。

同梱のClang検証WASMは、Rev.0.9.20 HTML、Rev.0.9.21 HTML、Rev.0.2.16の保全WASMとすべてバイト単位で一致しました。サイズは17,706 bytes、SHA-256は`2a7724def5d3026d08d03a5c0fc0e958d9c627e1266f60e62e35dd06431d4bd4`です。

回収ソースをこのパッケージの`wasm/recovered-source/`へ格納しました。付属の`build-validate.sh`をClang 17で実行し、同じサイズ・SHA-256のWASMが再生成されることを確認しています。

### 8.4 自動検査

`tools/audit-wasm.cjs`と`tests/test-wasm-provenance.cjs`で、HTML埋め込みバイナリと保全コピーのバイト一致、SHA-256、WASM v1 header、import/export、SIMD marker、memory size、allocator resetを検査します。これは由来・ABI検査であり、元のC/C++ソースから再ビルド可能であることを証明しません。

### 8.5 未実施の検証

Clang検証ビルドはこの環境で再実行し、保全WASMとのバイト一致を確認しました。Emscripten版のビルドは`em++`がこの環境にないため未実行です。Emscripten版も使用する場合は、対応するEmscripten SDKで別途ビルド・照合してください。


## Rev.0.2.11 addendum — 02-B UI removal and KCP compatibility

- The visible 02-B feature-policy panel is removed. Internal AUTO policy controls remain hidden in DOM for deterministic feature resolution and KCP migration.
- KCP1 binary header/payload remain unchanged. `configKey` now follows the exact v2 Rev.0.9.21 legacy config field order; the full v3 snapshot is stored in additive `engineConfigKey`.
- Actual v2 Rev.0.9.21 config-builder field order and `structuralCheck()` were used for compatibility tests. v2 imports KCP1 metadata with the additive field when the whole-meta CRC is valid.
- Independent HPSS + Kalman with JARS disabled cannot be represented in v2, so those KCPs remain structurally readable but are intentionally blocked by v2's strict resume-key comparison.
- Root `RUN_TESTS.sh` passes. Full end-to-end cross-version render continuation and Chromebook performance remain unverified.
