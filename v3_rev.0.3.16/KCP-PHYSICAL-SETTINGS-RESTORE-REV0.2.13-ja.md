# KASF v3.0 Rev.0.2.13 — 物理ディスク設定復元

## 目的

KASF v2.0 Rev.0.9.x系の物理ディスクチェックポイントから、保存時の設定をKASF v3.0へ復元する。UIレイアウトは変えず、Rev.0.2.2系の設定操作と内部Feature Policyの対応付けを使う。

## 読み込み対象

- `header.bin`
- `checkpoint.a.json`
- `checkpoint.b.json`
- `chunk-00000000.bin`以降の確定済みchunk

A/Bメタデータは独立したJSONファイルであり、世代番号の大きい候補から検証する。`format`, `generation`, `nextChunk`, `records`, `committedBytes`, record連続性とオフセットを検査し、`metaCRC32C`が存在する場合はCRCも検査する。CRC fieldのない旧形式は、構造検証とheader/chunkのCRC32C検証を行ったうえで互換読み込みする。

フォルダー選択時の`readMeta()`は、A/B両方のJSONを読み、構造的に有効な最新世代を選んで設定だけを復元する。ここではpayloadを変更・切り詰めしない。生成／再開時の`readMeta({verifyPayload:true})`ではheaderと全committed chunkのCRC32Cを検証し、最新世代が無効なら前世代へフォールバックする。無効データを新規処理で上書きせず、孤立データ・破損状態はエラーにする。KCP書き出し時もpayloadの検証を行う。

## 設定マッピング

旧v2の`configKey`を読み、次のように内部へ変換する。

| v2項目 | v3側の復元 |
|---|---|
| `quality`, `tceMode`, `frameMs`, `analysisWindowMode`, `rate` | 共通エンコード設定 |
| `workerBWindow`, `workerBAmpWindow`, `workerBPhaseWindow`, `workerBDensity`, `maxComponents` | Worker / Component設定 |
| `threshold`, `frequencyDetectGain`, `frequencyNoiseGuard`, `dcPolicy` | 検出設定 |
| `phaseMode`, `phaseJumpGuard`, `musicalNoiseGuard`, `phaseRefitWindows`, `phaseRefitPerFrame` | 位相処理設定 |
| `detailEnabled` | Detail Recovery / QRP |
| `experimentMode` | HPSS / Kalman / JARS |
| `balanceMode`, `balanceWindows` | SBD |
| `mraMode`, `mraWindows` | MRA |
| `kaseEnabled` | KASEの許可状態（Precision / Extreme） |
| `coherentFFT`, `upperRecovery`, `cacheFFT`, diagnostics | 対応する共通設定 |
| `jointRefineEnabled`, tuning | GPO / GFRE |
| `dualWindowEnabled` | Dual-Window |
| `workBudgetMode` | Work Budget |

KASEの旧チェックボックスは、Optimized時の強制実行ではなく、Precision / Extremeでの実行を許可する設定である。復元時は`auto`へ移行する。v3専用の`engineConfigKey`がある場合は、それを優先し、`configKey`はv2互換の再開照合に用いる。

値の変換先が存在しない、またはUIの選択肢に存在しない場合は未反映として報告し、別の処理モードへ黙って読み替えない。

## メタデータサイズの区別

物理ディスク上のA/B JSONは8 MiBを超えてもよい。Rev.0.2.13では、物理ディスク側の読込・書込・参照削除判定に8 MiB capを適用しない。旧v2フォルダーが大きな`reports` / `mraReports` / `chunkStats`を持つ場合も読み込める。

一方、OPFSメタデータとポータブルKCP1のメタデータには従来どおり8 MiB上限を維持する。`.kcp`への書き出しは別途この上限を検査するため、巨大な物理ジャーナルを含むすべてのフォルダーが必ずKCP1へ変換できるわけではない。

## 検証と制限

自動テストは次を確認する。

- 8 MiB超の物理ディスクjournal読込・書込
- `metaCRC32C`のない旧形式journal
- A/B generation順とpayload検証時の前世代fallback
- フォルダー選択時のメタデータのみの設定復元（payload検証は再開時）
- chunk CRCと参照中chunkの削除防止
- portable KCP1では8 MiB capを維持
- 実v2設定値をv3 Feature PolicyおよびRev.0.2.2系UIへ復元
- KASE / JARS / MRA / SBD / PPR / GPO / Dual-Windowの意味を維持

このNode.js仮想File Systemテストは、Chromebook実機のブラウザー権限・実ストレージ・長時間再開を完全に再現しない。実際の再開には元音源も必要で、settings restoreだけではresume compatibilityを保証しない。
