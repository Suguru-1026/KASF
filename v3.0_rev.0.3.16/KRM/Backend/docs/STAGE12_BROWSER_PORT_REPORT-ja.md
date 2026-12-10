# KRM Stage12 Browser Port v0.1.1 — 移植・照合レポート

Date: 2026-11-21
Reference: KRM Complete v1.1.0 / `krm_stage12/core.py` / Stage12 Design Draft 0.5

## 実装範囲

`stage12-engine.js`は、正規化Stage11 JSON 1.0/1.1を入力として、Stage12-A/B1/B2/B3/B4/B5/C/D、RLE、セル保存、系譜、Rollback、Replay、canonical analytical output hashを実装する。`KRM_Workbench.html`はJSON入力、設定、結果表示、Rollback/Replay、JSON出力を提供する。

## Synthetic tests

`tests/test-stage12-browser-port.cjs`：Draft 0.5 acceptance case 16件、partial rollback/schema 1.1 integration 2件、large sparse-grid fallback 1件を含み、19/19 PASS。無音、持続音、Impulse、Chirp、B2/B3/B4、誤統合回避、INVALID拒否、4近傍、RLE、cell conservation、event ID/lineageを検査。

## 実データ比較

Stage11 adapterで生成したnormalized JSONを、Python Stage12とJavaScript Stage12へ同じ条件で入力した。

| Metric | Ch0 Python | Ch0 JS | Ch1 Python | Ch1 JS |
|---|---:|---:|---:|---:|
| Active cells | 100,709 | 100,709 | 72,695 | 72,695 |
| Original regions | 36,647 | 36,647 | 20,045 | 20,045 |
| Final regions | 7,180 | 7,180 | 3,381 | 3,381 |
| B2 accepted edges | 13 | 13 | 11 | 11 |
| B3 accepted edges | 68 | 68 | 22 | 22 |
| B4 accepted S1 paths | 2,777 | 2,777 | 1,084 | 1,084 |
| Cell conservation | PASS | PASS | PASS | PASS |

- Final region ID sets and region payloads (observed shape RLE, cell counts, lineage, S1 cells, connectors) matched for both channels.
- Classification labels matched for all 7,180 Ch0 and 3,381 Ch1 regions.
- Maximum absolute classification score difference: Ch0 `1.15e-14`; Ch1 `1.04e-14`.
- Event counts and accepted/rejected decisions matched. A small number of bridge score values differ at floating-point rounding scale.
- Original region payloads matched except `input_manifest_hash`, because the JS canonical JSON serializer and Python `json.dumps` represent integer-valued floats differently.
- JS manifest/config hashes, run IDs and canonical result hashes are intentionally separate from Python's; hash equality is not claimed.


## Rev.0.2.7 — Stage12 browser memory optimization (JS port v0.1.1)

- Replaced the Stage12 B1 connected-component temporary string-key `Set` and pair-array BFS queue with numeric grid indices, a bounded dense `Uint8Array` visited/active mask, and a reusable `Uint32Array` queue. Dense mode is used only when `frame_count * bin_count <= 4,000,000`; larger sparse grids use numeric `Set` fallback to avoid allocating a huge dense mask.
- Replaced B1 owner string keys / region-ID values with numeric region indices. For dense grids this uses an `Int32Array` initialized to -1; sparse grids use a numeric-key `Map`. Output region IDs and ordering remain unchanged.
- Reduced Stage12 feature-extraction temporary arrays by accumulating weighted centroid and peak directly instead of materializing per-cell `freq` and `weights` arrays. Frame/bin occupancy structures remain because temporal/frequency continuity metrics require them.
- Added sparse-grid fallback acceptance coverage. Stage12 browser acceptance: 19/19 PASS; Worker wrapper PASS; KRM browser PCM/CRC tests PASS.
- Synthetic Node benchmark (150,000 active cells, three runs per case; medians): contiguous single-region peak RSS 208,808 → 178,120 KiB (14.7% lower), elapsed 2,000 → 1,499 ms (25.1% faster); fragmented 3,000-region peak RSS 214,984 → 186,976 KiB (13.0% lower), elapsed 2,338 → 1,535 ms (34.3% faster). Samples and runtime details are in `benchmarks/stage12-browser-memory-0.1.1.json`. These are Linux container synthetic measurements, not Chromebook measurements or a hard memory guarantee.
- No streaming/checkpointed continuation or hard RAM governor is claimed. Python KRM Stage12 remains the reference implementation.

## Runtime / resource measurements

Measured in this Linux container with Node.js, not on Chromebook hardware:

| Channel | Wall time | Maximum RSS |
|---|---:|---:|
| Ch0 | 13.17 s | 653,552 KiB |
| Ch1 | 6.47 s | 440,972 KiB |

Workbench currently rejects more than 150,000 S2/S3 active cells. This is a conservative UI guard, not a hard memory governor. The engine executes on the main thread; long tasks can temporarily block the UI. No streaming or chunk-boundary continuation is implemented. The v0.1.1 browser port reduces B1/feature-extraction temporary allocations, but does not yet provide chunk-boundary continuation or a hard memory governor.

## Not implemented / boundary

- Direct KRM-IF to Stage11 normalized-map conversion.
- KASF Reader / final export direct connection.
- Stage11 NPZ replay in browser.
- Worker offload, streaming, checkpointed continuation, hard memory budget.
- Python-compatible canonical hash/run IDs.

Python Stage12 remains the research reference implementation. The browser port is a separately versioned migration implementation and does not replace Python source or the Rev.0.1.3 KASF storage baseline.

## 追加統合 Rev.0.2.5 — KRM-IF入力ブリッジ / Worker実行

### KRM-IF → Stage11 → Stage12 Workbench

`krm_stage12.krmi_adapter` と CLI `krm-stage12-from-krmi` を追加した。KRM-IF v0.1/v0.2のResidualブロックを読み、ブロック順序・サイズ・CRC32Cを既存Readerで検証した後、保存済みのStage11 `analyze_signal()` をそのまま実行する。出力はStage12 normalized schema 1.1 JSONで、Workbenchへ読み込ませられる。

```bash
python -m krm_stage12.krmi_adapter --input residual.krmi --channel 0 --output stage11-ch0.json
```

制約と意味：
- Stage11正本の固定条件である44,100 Hz / NFFT 2048 / hop 512に一致しない入力は拒否する。暗黙のリサンプリングは行わない。
- 1回の実行で1チャンネルを処理する。
- デフォルト上限は4,000 Stage11 frames。超過時はRAM保護のため拒否し、`--max-stage11-frames`で明示的に変更できる。
- Residualの整数PCM値を`2^(bit_depth-1)`で正規化し、元のStage11処理へ渡す。
- KRM-IFファイルとPCMペイロードは読み取り専用。KRM-IFコンテナ全体のSHA-256とResidualペイロードSHA-256をnormalized manifestに記録する。
- 元のStage11保存済みsummaryとの照合は入力にsummaryがないため実施していない。`parity_with_saved_stage11_summary=false`を明記する。
- この経路はKRM-IFバイナリをブラウザー内で直接読む機能ではない。Python CLIでJSONを生成し、そのJSONをWorkbenchに渡す接続段階である。

### Worker実行

`stage12-worker.js`を追加し、Stage12 run / replay / rollbackをDedicated Workerで実行できるようにした。`stage12-engine.js`はWorker globalにもAPIを公開する。

- HTTP/HTTPS配信時はDedicated Workerを利用する。
- JSONファイルはArrayBufferとしてWorkerへtransferし、Worker内でdecode / parse / validateする。メインスレッドは縮小プレビューと結果だけを保持し、normalized input全体の構造化クローンを作らない。
- Workerは入力データを保持し、run結果はメインスレッドへ返した後にWorker側で参照を保持しない。Rollback時は結果を一時的にWorkerへ渡して処理する。
- `file://`ではブラウザーのWorker制約を考慮してMain thread実行へフォールバックする。
- Worker化はUI応答性を改善し、入力データの二重常駐を避けるが、Stage12アルゴリズム内部のMap / Set / region配列のRAM使用量そのものを削減するものではない。転送・結果返却時の一時メモリも含めたハード上限保証はない。
- Worker対応環境でのUI実機試験、およびChromebook実機でのRAM計測は未実施。

### 追加テスト

- KRM-IFからのResidual読込・Stage11再実行・normalized JSON生成：PASS
- 44.1 kHz以外を拒否：PASS
- Stage12 Worker wrapper run / cell conservation：PASS
- 既存Stage12 browser port acceptance：18/18 PASS
