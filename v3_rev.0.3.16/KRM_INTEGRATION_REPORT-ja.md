# KASF v3.0 Rev.0.2.10 — KRM統合監査

## 正本・継承範囲

KASF v3.0 Rev.0.1.3を保存層の正本として維持。KASF v1の32-byte header/body形式、Reader v1.2、OPFS/物理ディスク/KCP経路、埋め込みWASMを変更していない。KRM canonical package `KRM_Complete_v1.1.0.zip` も変更していない。

## KRM-IF v0.1/v0.2の逐次読み込み

- 外部`.krmi`と対応整数PCM WAVを`File.slice()`で範囲読み込み。コンテナ全体・WAV全体を`arrayBuffer()`に展開しない。
- 16-byte header／最大16MiB Manifestを先に検証し、40-byte BLK1 headerとBase/Residualを1ブロックずつ処理する。
- block index/start/count/channel/flags/length、CRC-32C、PCM整数安全範囲、Source PCM / Base PCM SHA-256を検証。v0.2はBase/Residual payload SHA-256も検証する。
- WAVの対応サンプルとKRM-IFから復元したSource PCMを全captured範囲でサンプル単位に比較する。RIFF PCM 8/16/24/32-bit、1–8chに対応。RF64、IEEE Float WAV、複数data chunkは対象外。
- 検証後はファイル参照とblock offsetだけを保持し、`readResidualRange()`でStage11区間に必要なチャンネル範囲だけを再読込する。旧65,536 samples/channelの**外部読込上限**はこの経路で撤廃。

## Stage11プロファイル

- 標準モードは従来どおり先頭最大65,536 samples/channelの全体中央値プロファイル。今回変更したのは外部入力可能範囲であり、標準Stage11の定義は変えていない。
- 全captured範囲は5/10/15秒区間（既定5秒）の区間実験プロファイルで処理する。`segment-local-median-experimental-v1`は全録音一括中央値と数値同値ではなく、区間境界をまたぐ候補領域は分割され得る。
- 解析時はResidualを必要範囲だけ読み込むが、Stage11のJSON生成・圧縮Blob自体をディスクストリーミングするものではない。メモリ上限は保証しない。

## Stage11正規化JSON Viewer

`KRM/Backend/KRM_Workbench.html`にStage11用の独立した入力ビューを追加。`.json` / `.json.gz`を読んだ時点で、先頭160 frames × 96 binsのセル状態、S0–S3カウント、チャンネル・グリッド寸法・Manifestを表示する。Stage12処理を実行する必要はない。プレビューは縮小表示であり、元のJSONデータを変更しない。

## 維持される制限

- Stage11は44.1 kHz固定、Hann NFFT=2048 / hop=512、自動リサンプリングなし。最低2,048 samples。
- KRM-IF v0.3とKASF v1は従来のメモリ内入力経路（各128MiB）。KASF v1はSource PCMハッシュを持たないため、原音の暗号学的同一性を証明できず、公式アプリ全体の正規化・量子化同値性も未証明。
- KRM-IF v0.1/v0.2のブロック検証はバッファ使用量をブロックサイズに抑えるが、長尺Stage11出力・gzip Blob・Workbench JSONのRAMは別途必要。ハードRAM governor、Stage11 Worker化、Chromebook実機認証なし。
- Stage12 Browser active S2/S3は150,000 cells上限。Stage12 JSはPython KRMの別実装であり、hash/run ID名前空間も異なる。

## 検証

- Root `RUN_TESTS.sh`: **ALL TESTS PASSED**。Stage11 Browser acceptance 9/9、Stage12 Browser acceptance 19/19。
- 新規`test-krmi-stream-reader.cjs`: v0.1/v0.2各100,000 samplesの複数ブロック検証、範囲再読込、標準prefix生成、全captured区間JSON生成、WAV不一致拒否、CRC破損拒否。
- 新規`test-stage11-viewer.cjs`: Viewerパネル、Canvas描画、Manifest・クラス集計、およびWorkerプレビューの検査。
- Python KRM Writerから実際に生成した100,000 samplesのv0.1/v0.2ファイルもブラウザー逐次Readerで受理。
- KRM Python backendのコードは変更しておらず、Python backend全体のテストスイートは本リビジョンでは再実行していない。
