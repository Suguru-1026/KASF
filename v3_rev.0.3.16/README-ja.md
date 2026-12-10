# KASF v3.0 — Rev.0.2.16

**Rev.0.1.3 storage baseline + KRM-IF / Stage11 / Stage12 browser integration development package**

KASF 2.0 Evolution Rev.0.9.21のOPFSストレージ強化と、Rev.0.9.20で実装されていた物理ディスク保存経路・直接逐次保存を統合した開発プロトタイプです。Rev.0.2.12ではRev.0.2.2系列のUI配置と操作体系を現行内部Feature Policyへ接続し、Rev.0.2.13ではv2物理ディスクチェックポイントからの設定復元と大容量A/Bジャーナル読込を修正し、Rev.0.2.14ではブラウザー再起動後のチャンク追記継続を模擬する回帰テストを追加し、Rev.0.2.16ではKRM-IF Float32生成UIと版番号整合性を修正しました。

## 正本・統合方針

- **正本はKASF v3.0 Rev.0.1.3**。Rev.0.2.5以降はRev.0.1.3のHTML・保存層・Worker構成を直接継承したKRM統合開発系列です。Rev.0.2.7ではStage12ブラウザーエンジンのメモリ効率を改善し、Rev.0.2.8では外部KRM-IF/KASF読込とStage11 JSON生成、Rev.0.2.10ではKRM-IF v0.1/v0.2の逐次読み込みとStage11正規化JSON Viewerを追加し、Rev.0.2.11ではKCP1のv2互換メタデータを追加し、Rev.0.2.12ではRev.0.2.2系UIを現行内部機能へ接続しています。
- Rev.0.2.2はKRM/JARS/KASE等の機能・試験資料を参照する資料であり、HTML本体や保存層のベースにはしていません。
- `opfs` / `disk-folder` / `disk`の3つの永続保存経路、KCP、KASF v1、Reader v1.2、元WASM保全物はRev.0.1.3から維持します。

## Rev.0.1.3の継承内容

- 物理ディスク・フォルダー保存（`disk-folder`）を維持。区間ファイル＋二重チェックポイント＋完了時`active.kasf`結合の構成を保持。
- OPFS（`opfs`）はRev.0.9.21の二重データバンク・二重ジャーナル経路を維持。
- 完成`.kasf`ファイルへの直接逐次保存（`disk`）を維持。低RAM向けだが中断後の再開は不可。
- Blob組み立て・ダウンロード（`blob`）を独立したメモリ方式として維持。
- `.kcp`を保存方式ではなく、OPFS / 物理ディスク間で運べるポータブルなチェックポイント形式として扱う。
- 物理ディスク側にメタデータ構造検証・CRC32C・書き込み後読み戻し・前世代フォールバック・孤立データ保護を追加。
- 物理ディスク側のKCP読み書きと、参照中ファイルの誤削除防止を強化。
- チェックポイントの設定比較を入れ子まで正規化し、HPSS / Kalman / JARS等のネストしたFeature Policy変更も再開時に検出。
- 新しい音源や非永続保存ジョブを開始した際、古いチェックポイントのメモリ上の参照が誤って残らないよう修正。ディスク上の既存データは削除しない。
- Rev.0.9.20 HTMLから埋め込みWASMを無変更で抽出し、Rev.0.1.2内のWASMとSHA-256が一致することを確認。
- WASMのexport/import・Linear Memory・SIMD marker・allocator resetを検査する監査ツールとテストを追加。
- LLVM逆アセンブル、export ABI、由来調査レポートを`wasm/`へ格納。元C/C++ソースは未回収であることを明記。

## ZIPの構成

- `KASF-v3.0-Rev0.2.16.html` — KASF本体（HTML + JavaScript + 埋め込みWASM）
- `tests/` — OPFS・物理ディスク・KCP・Reader・Worker・Feature Policy・Runtime Configuration・WASM provenance・外部KRM/KASF Stage11・Stage12 JS移植の回帰試験
- `RUN_TESTS.sh` — Node.jsによるテスト一括実行
- `wasm/` — 元WASMの保全コピー、ABI manifest、逆アセンブル、ソース回収状況
- `KRM/krm-browser.js` — KRM-IF v0.2整数PCMブラウザー試験実装（外部CDNなし）
- KRM-IF v0.3 Float32の生成・検証・bit-exact復元は`KASF/Browser/krm-external-stage11.js`のコンテナ実装をKRM UIから利用
- `KASF/Browser/krm-external-stage11.js` — 外部KRM-IF/KASF Reader入力とStage11 Browser Port
- `KRM/Backend/` — KRM Complete v1.1.0のPython研究バックエンド、Stage11/12、TEA、TD-CSC/CDL、JavaScript Stage12移植エンジン、Workbench、テスト、資料
- `tools/audit-wasm.cjs` — HTML内WASMと保全コピーの同一性・Module検査
- `README-ja.md` — 本ファイル
- `AUDIT_REPORT-ja.md` — 実装内容・検証結果・未解決事項
- `CHANGELOG.md` — 変更履歴
- `KRM-INTERNAL-HANDOFF-REV0.2.16-ja.md` — 生成KASFからStage11への内部引き継ぎ仕様
- `CONTRIBUTING.md` — GitHubでの並列開発・PR運用
- `KASF-v3.0-Rev0.2.5.patch` — Rev.0.1.3正本からのRev.0.2.5統合差分
- `LICENSE` — GNU GPL version 3（GPL-3.0-only表記）
- `SHA256SUMS.txt` — 配布ファイルのSHA-256

ZIPは**単一のルートフォルダ `KASF-v3.0-Rev0.2.16/` の中にすべてを格納**します。展開して、そのフォルダ内の中身をGitリポジトリのルートにそのままPushできます。KASF本体の既存スクリプト構成・Worker埋め込み方式は維持し、KRMブラウザー試験コードだけをローカルJSファイルとして追加しています。

## 起動と保存方式

`KASF-v3.0-Rev0.2.16.html`をChrome / Chromiumで開いてください。外部CDN・外部ライブラリは追加していません。KRMパネルを使用する場合は、`KRM/krm-browser.js`と`KASF/Browser/krm-external-stage11.js`を含むフォルダー構成を維持してください。

| UI値 | 保存方式 | 中断後の再開 | 保存の仕組み |
|---|---|---:|---|
| `opfs` | OPFS | 対応 | Origin専用領域にデータバンクと二重ジャーナルを保存 |
| `disk-folder` | 物理ディスク・フォルダー | 対応 | 選択フォルダーの`KASF_Rev099/`にヘッダー・区間ファイル・二重ジャーナルを保存し、完了時に`active.kasf`へ結合 |
| `disk` | 完成KASFファイルへの直接逐次保存 | 非対応 | ユーザーが選択した`.kasf`ファイルへ順次書き込み。中断後の続行不可 |
| `blob` | Blob組み立て | 非対応 | ブラウザー内で完成データを保持し、ダウンロード |

3つの永続保存経路は`opfs` / `disk-folder` / `disk`です。`blob`はメモリ内フォールバックであり、永続チェックポイント方式ではありません。

`.kcp`は保存方式ではありません。OPFSまたは物理ディスク・フォルダーにある部分KASFデータと再開情報を持ち運ぶためのKCP1ファイルです。物理ディスク方式はFile System Access APIの`showDirectoryPicker()`を使用するため、ブラウザーと実行コンテキストが対応している必要があります。`file:///`でフォルダー選択が使えない場合は、対応する`localhost` / HTTPS環境から開くか、直接逐次保存（再開不可）を選択してください。

OPFSの利用可否はブラウザーと実行コンテキストに依存します。OPFSが使えないときに、既存チェックポイントを黙って破棄してBlobへ切り替える動作はしません。

## Rev.0.2.2系統のUIと内部Feature Policy

Rev.0.2.12は、Rev.0.2.2のUI構成を基準にしています。主な設定は「02 — エンコード設定」にまとめ、02-Bの独立パネルは表示しません。Detail Recovery、Hybrid Analysis Experiment、Spectral Balance、MRA、KASE、Dual-Window、GPO/GFREは、Rev.0.2.2と同じ種類のチェックボックス・選択欄から操作できます。

| Rev.0.2.2系UI | 内部設定への変換 |
|---|---|
| Detail Recovery | QRPのON / OFF |
| Hybrid Analysis Experiment A | HPSSのみ |
| Hybrid Analysis Experiment B | Kalmanのみ |
| Hybrid Analysis Experiment C | HPSS + Kalman + JARS |
| Spectral Balance | SBD OFF / Diagnostic / Safe / Full |
| MRA | OFF / Balanced / Deep / Research |
| KASE checkbox | Precision / ExtremeでKASEを許可（Optimizedで強制実行しない） |
| Dual-Window checkbox | Dual-Window ADMMのON / OFF |
| GPO/GFRE checkbox | Reader基準の周波数・位相精密化のON / OFF |

内部では従来のFeature Policy状態、KCP復元用の状態、処理予算・Reader検証ガードを引き続き使用します。旧UIにないv3専用の独立HPSS + Kalman設定は、v3チェックポイントから復元した場合だけ復元専用表示を行います。v2には同値の設定がないため、KCPの旧設定キーに非等価モードを明示し、JARSと誤認して再開されるのを防ぎます。

KRM / KRM-IF / Stage11のパネルはRev.0.2.2系列と同様、05診断の後、06 MRAレポート・07出力の前に配置しています。保存領域管理は主操作列の後ろに分離しています。

## KCP1とKASF v2 Rev.0.9.21の互換性

- KCP1のバイナリヘッダー、部分KASFペイロード、`KASF-KCP-1`メタデータ形式は変更していません。
- `configKey`はKASF v2 Rev.0.9.21の旧設定オブジェクトと**同じ項目・同じ挿入順**で生成します。v3固有の詳細設定スナップショットは追加メタデータ`engineConfigKey`へ分離しました。v2 Rev.0.9.21の構造検証は未知の追加メタデータ項目を許容し、メタデータ全体のCRC-32Cも検証します。
- v2互換の物理ディスク保存先では、`checkpoint.a.json` / `checkpoint.b.json`の旧`configKey`から設定を画面へ復元します。v3もこの流れを踏襲し、旧v2の設定値を共通設定・内部Feature Policy・Rev.0.2.2系UIへ変換します。A/Bのpayload CRCや音源照合は再開時に実施し、設定復元とは別段階です。
- v3の独立HPSS + Kalman（JARS統合OFF）はv2の単一`experimentMode`では表現できません。この場合もKCP1ファイル自体は読めますが、旧`configKey`にv2では選択できない識別値を記録し、v2がJARSとして誤って続行しないよう再開照合を意図的に失敗させます。
- v3は旧v2 KCP1の`configKey`を読み取り、対応する内部AUTO要求を復元します。旧KCPに`engineConfigKey`がない場合は旧設定キーの一致を使って再開判定します。v3自身のKCPでは`engineConfigKey`も照合し、内部設定の違う再開を防ぎます。

詳細は`KCP-V2-COMPATIBILITY-REV0.2.11-ja.md`を参照してください。

## KRM Stage12 Browser Port v0.1.1

Rev.0.2.7のStage12メモリ最適化詳細は`KRM/Backend/docs/REV0.2.7-VALIDATION.md`を参照してください。Rev.0.2.10のKRM-IF逐次入力・Stage11 Viewerの詳細は`KASF/Browser/README-ja.md`および`KRM/Backend/docs/KRMI-STREAMING-IMPORT-REV0.2.10-ja.md`を参照してください。

Python版 `krm_stage12/core.py`（KRM Complete v1.1.0 / Stage12 Draft 0.5）を、オフライン動作するJavaScriptへ移植しました。

- Stage12-A：S2/S3のframe-local run抽出、Original Region生成
- Stage12-B1：4近傍の直接接続
- Stage12-B2：時間方向bridge
- Stage12-B3：周波数方向bridge
- Stage12-B4：S1経路探索・競合解決
- Stage12-B5：Union-Find、成長率制限、セル保存・系譜検証
- Stage12-C/D：特徴量抽出とTransient / Tonal / Diffuse / Unclassifiedの複数ラベル分類
- RLE encode/decode、全体/領域単位Rollback、Replay、JSON結果出力

### 実データ照合（Python v1.1.0との比較）

| 指標 | Ch0 | Ch1 |
|---|---:|---:|
| Active cells | 100,709 | 72,695 |
| Original regions | 36,647 | 20,045 |
| Final regions | 7,180 | 3,381 |
| B2 accepted edges | 13 | 11 |
| B3 accepted edges | 68 | 22 |
| B4 accepted S1 paths | 2,777 | 1,084 |
| Cell conservation | PASS | PASS |
| Merged shape / IDs | 一致 | 一致 |
| Classification labels | 全件一致 | 全件一致 |

分類スコアの最大絶対差はCh0で約`1.15e-14`、Ch1で約`1.04e-14`。Draft 0.5 acceptance 16件＋partial rollback/schema 1.1 integration 2件＋large sparse-grid fallback 1件をJavaScript版で19/19 PASS。Python側Stage11/12関連テスト21件もPASS。

JS版の入力manifest hash・config hash・run ID・canonical result hashは、Python版とJSON数値の正規化およびsoftware versionが異なるため同一にはなりません。解析結果の同値性は領域・イベント・特徴量・分類の比較で検証しており、ハッシュ一致を主張しません。

### 接続範囲と制限

- Workbenchは正規化Stage11 JSON 1.0/1.1を読み込みます。KASF本体には外部`.krmi`/`.kasf`と原音WAVからStage11 JSON 1.1を生成するブラウザー導線を追加しました。KRM-IFは内部検証と原音WAV照合を行い、KASF経路はReader Baseを再構成します。
- HTTP/HTTPSではDedicated Worker、`file://`ではMain-thread fallbackで実行します。Stage12 v0.1.1はB1連結成分探索をTypedArray/numeric-index方式へ変更し、150,000セル合成ベンチマークでピークRSSを約13.0〜14.7%削減しました。これはLinux/Nodeの合成測定であり、Chromebook性能保証ではありません。
- Workbenchはactive S2/S3 cell 150,000件を初期上限とします。ストリーミング・チャンク境界継続・ハードRAM governorは未実装です。大規模データ・正式な研究実行ではPython版を使用してください。
- Browser portは独立した移植実装です。Python版の正本コード・出力は置き換えません。

### KRMライセンス状態

KRM Complete v1.1.0の元パッケージには独立したLICENSEファイルまたはpyprojectのlicense宣言が見当たりません。KASFルートのGPL-3.0-only表記をKRM研究バックエンドへ自動適用したとは扱わず、公開前にKRM側の権利・ライセンスを別途確定してください。

## テスト

Node.jsが利用できる環境で、展開後の`KASF-v3.0-Rev0.2.16/`から実行します。

```bash
./RUN_TESTS.sh
```

パッケージ作成時点で、次を自動試験します。

- OPFSマネージャー・操作対象制限・パストラバーサル対策
- OPFS二重ジャーナル・CRC・チャンク整合性・KCP Import / Export / Recovery
- HTML内JavaScriptブロック構文
- KRM-IF v0.3 Float32の生成・検証・サンプルデータ完全復元、v0.2/v0.3 UI振り分け
- 位相ジャンプ・Musical Noise Guard
- モノラル分割・ステレオ統合・多チャンネル整合性
- 内部AUTOの品質別解決、ポリシー関数のON/OFF互換、JARS依存関係、DOM ID整合性
- WASM / JavaScript設定固定、Worker再生成時の設定一貫性
- HTML埋め込みWASMとアーカイブWASMのSHA-256・バイト同一性・export/import・SIMD marker・memory・allocator reset
- 4方式のUI / 経路統合、設定キーの入れ子比較
- Stage12 JavaScript移植：Draft 0.5 acceptance 16件＋integration 2件＋large sparse-grid fallback 1件（19/19 PASS）
- Stage11全区間モード：KRM-IF v0.3 long-range照合、v0.1/v0.2旧上限内の照合、KASF indexed Reader、gzip JSON schema / frame geometry / sparse cell conservation
- 物理ディスク方式のreset / append / journal / CRC / 前世代復旧 / KCP import-export / KASF再構成 / 孤立データ保護

これらはNode.js上の自動試験です。実機Chrome / Chromebookでの音質・長時間保存・実ストレージ障害試験を代替しません。配布前には短い音源でエンコード、再生、中断、KCP復元、各保存方式の実動作を確認してください。

## GitHubへの登録

1. ZIPを展開します。
2. `KASF-v3.0-Rev0.2.16/`の中身をGitリポジトリのルートとして扱います。
3. その中身・`tests/`・ドキュメントをそのままPushします。HTMLの分割や追加の親フォルダ作成は不要です。
4. `main`を安定版、`develop`を統合先とし、機能別ブランチからPull Requestを作成します。

## WASMソースとビルドの回収状況

Rev.0.9.20のHTML内からWASM（17,706 bytes）を抽出し、SHA-256 `2a7724def5d3026d08d03a5c0fc0e958d9c627e1266f60e62e35dd06431d4bd4`で保全しました。Rev.0.1.2の埋め込みバイナリとも完全一致します。

ただし、元のC/C++ソース・ヘッダー・ビルドスクリプト・コンパイラ情報は回収できていません。Moduleにはcustom sectionがなく、producer/name/source-map等の情報もありません。逆アセンブルは命令解析資料であり、元ソースではありません。そのため、この版はWASMバイナリの由来保全と検査を行いますが、元WASMを再ビルドすることはまだできません。`wasm/SOURCE-RECOVERY-ja.md`を参照してください。

```bash
node tools/audit-wasm.cjs
```

## ライセンスと公開前の確認事項

このパッケージは`GPL-3.0-only`として整備しています。`LICENSE`を参照してください。

**公開前にWASMのソース由来確認が必要です。** Rev.0.9.21由来のWASMバイナリはHTML内にBase64で埋め込まれていますが、参照できた元ZIPには、そのWASMの生成元ソースとビルドスクリプトが含まれていません。GPLのCorresponding Sourceとして必要なソース・ビルド手順・由来・外部コードのライセンス互換性を確認するまで、完全な公開用ソースパッケージとは断定できません。

また、既存部分の著作権者・再許諾権限・外部由来部分のライセンス互換性は、公開者側で最終確認してください。

## KRM Stage12のKRM-IF入力経路（Rev.0.2.5）

KRM-IF v0.1/v0.2のResidualからStage11正本を再実行し、Workbench用JSONを生成できます。Python環境で次を実行します。

```bash
python -m krm_stage12.krmi_adapter --input residual.krmi --channel 0 --output stage11-ch0.json
```

44.1 kHz / NFFT 2048 / hop 512固定、1チャンネルずつ処理、既定4,000フレーム上限です。summary照合は行わず、その旨をmanifestへ記録します。JSONを`KRM/Backend/KRM_Workbench.html`で読み込んでください。HTTP/HTTPS配信ではJSONのArrayBufferをDedicated Workerへtransferし、入力全体はWorker側だけに保持します。UI側は縮小プレビューと返却結果を保持するため、入力オブジェクトの二重常駐を避けます。`file://`ではMain threadへフォールバックします。Worker内部の作業領域そのものを削減する機能や、ハードRAM上限を保証する機能ではありません。

## Rev.0.2.8 — 外部KRM/KASF読み込み・Stage11 JSON（前版）

- `.krmi` + 対応原音WAV、または `.kasf` + 対応原音WAVを外部から読み込めます。
- KRM-IFはコンテナ整合性に加え、原音WAVの先頭captured範囲を照合します。v0.3 Float32はデータバイト列、v0.1/v0.2整数PCMは復元PCMサンプル単位で比較します。
- KASF v1はヘッダーと本文を検証し、原音WAVのサンプルレート・サンプル数・チャンネル情報を補完してReaderを実行します。
- Stage11正規化JSON 1.1をブラウザ内で生成・保存できます。Stage11は44.1kHz固定、NFFT=2048 / hop=512、各実行で先頭最大65,536 samplesを解析します。ブラウザー読込サイズ上限はKRM-IF/KASF/WAV各128MiBです。
- KASF経路は公式アプリ全体の正規化・量子化後の書き出しとの一致が未証明のため、`canonical_kasf_export=false`を記録します。
- `file://`対応のクラシックスクリプト方式で、ES module/CDN/Python依存は追加していません。

## Rev.0.2.11 — 02-B UI廃止・KCP v2互換性

- 「02-B — 正式機能設定」パネルをUIから削除。内部AUTOポリシーと入力値は非表示DOMとして残し、品質プロファイルによる自動選択、KCP移行、再開時の設定固定を維持。
- KCP1ヘッダー・ペイロード形式は変更せず、`configKey`をKASF v2 Rev.0.9.21の旧設定スキーマ／挿入順に合わせた。v3の完全な内部スナップショットは追加フィールド`engineConfigKey`に分離。
- v2 Rev.0.9.21の実際の設定ビルダーとキー順、および実際の`structuralCheck()`で、v3追加フィールド付きKCPメタデータの受理を検証。
- v2に表現できない独立HPSS + Kalmanモードは、KCPの読み込みを保ったまま、v2でJARSとして誤再開されないよう旧`configKey`へ非選択可能な識別値を保存。
- v3は旧v2 KCP設定を内部AUTO要求へ移行し、v3固有キーがある場合は`engineConfigKey`も再開比較。
- `tests/test-kcp-v2-compat.cjs`を追加。KCP1 CRC・設定キー順・追加メタデータ・互換性境界を検査。

## Rev.0.2.10 — KRM-IF v0.1/v0.2逐次読み込み・Stage11 Viewer

- KRM-IF v0.1/v0.2のブラウザー外部入力を`Blob.slice()`によるブロック逐次読み込みへ変更しました。以前の65,536 samples/channelという**外部コンテナ読込上限**を撤廃し、Manifestに記録された全captured範囲を検証できます。
- KRM-IFファイル全体・全チャンネル分のBase/Residual配列を一括生成しません。1ブロックずつ読み、ブロック順序・範囲・サイズ・CRC-32C・Source/Base PCMの範囲・Source/Base SHA-256・v0.2のpayload SHA-256を検証します。
- 対応する原音WAVもRIFFチャンクをメタデータ解析したあと、同じ範囲のPCMだけを読みます。KRM-IFから復元したSource PCMとWAV PCMを全captured範囲でサンプル単位に比較します。8/16/24/32-bit整数PCM、最大8chを対象とし、RF64・Float WAV・複数data chunkは未対応です。
- Stage11標準プロファイルは従来どおり先頭最大65,536 samples/channelの全体中央値方式を維持します。新しい**全captured範囲の区間実験プロファイル**では、必要なResidual範囲だけをファイルから再読込し、5/10/15秒区間（既定5秒）を順次解析します。区間ローカル中央値のため、正規の全録音中央値とは数値同値ではなく、境界をまたぐ領域は分割される場合があります。
- `KRM/Backend/KRM_Workbench.html`に独立したStage11 Normalized JSON Viewerを追加しました。JSON/JSON.GZ読込直後に、グリッド先頭160 frames × 96 binsの縮小表示、S0–S3集計、Manifestを確認できます。Stage12の実行は不要です。Stage12用の完全な入力データ自体は保持されます。
- KRM-IF v0.3とKASF v1の既存外部読込経路は従来どおり各128MiB上限のメモリ内経路です。KASF Readerの公式アプリ全体の最終正規化・量子化との同値性は未証明です。
- 長尺の検証済みサンプル生成はチャンク単位ですが、Stage11の区間処理・gzip Blob・Workbench JSONはブラウザー内に保持されます。ハードRAM上限やChromebook実機性能は保証しません。



## Rev.0.2.16 — KRM-IF Float32生成・パッケージ整合性修正

- KRM Browser ToolsでIEEE Float32 WAVのSource/BaseペアをKRM-IF v0.3へ振り分け、Float32ビット列をXOR残差として可逆保存するUI経路を追加。整数PCM WAVは従来のKRM-IF v0.2経路を維持。
- 既存KRM-IFの検証・WAV復元をv0.2/v0.3の版番号に応じて分岐。v0.3はSource WAVのサンプルデータ部分をbit-exactに復元。
- Source/Baseの整数PCMとFloat32混在を明示的に拒否。
- Rev.0.2.15から残っていたHTMLファイル名・出力ファイル名・テスト参照・README/Manifestの版番号不整合を修正。
- Float32 v0.3の生成・検証・復元回帰試験とUIルーティング試験を追加。
- KASF v1、Reader v1.2、保存層Rev.0.1.3、既存KRM-IF v0.1/v0.2形式は変更しない。

## Rev.0.2.14 — v2互換の設定復元・物理ディスクA/Bジャーナル

- 物理ディスク保存先フォルダーを選択したとき、`checkpoint.a.json` / `checkpoint.b.json`を世代順に読み込み、構造検証に通った最新世代の`configKey`から先に設定を復元します。この段階ではpayloadファイルを変更しません。header / chunk CRC32C・音源指紋・処理計画・設定一致の本検証は「生成／再開」時に行い、最新世代のpayloadが破損していれば前世代へフォールバックします。
- v2 Rev.0.9.20/0.9.21系の旧`configKey`を、v3の共通設定と内部AUTO Feature Policyへ変換し、Rev.0.2.2系UIにも反映します。`engineConfigKey`を持つv3チェックポイントでは完全な内部設定を優先し、旧v2メタデータでは`configKey`から移行します。
- KASEの旧チェックボックスは「Precision / Extremeでの許可」という意味を維持し、強制ONへ変換しません。HPSS / Kalman / JARS、SBD、MRA、PPR、GPO、Dual-Windowも旧値の意味に沿って復元します。未対応項目は黙って置換せず、未反映として報告します。
- 添付の旧式A/Bジャーナルで確認したとおり、物理ディスク上の単独JSONファイルは8MiBを超える場合があります。物理ディスク側の読み込み・書き込み・参照削除検査から8MiB上限を外し、`metaCRC32C`がない旧形式も構造とpayload CRCで検証して読み込みます。
- 8MiB上限はOPFSとポータブルKCP1コンテナのメタデータに引き続き適用します。物理ディスクの`checkpoint.*.json`とKCP1の内部メタデータを混同しません。
- `tests/test-disk-store.cjs`に8MiB超の旧形式・新形式物理ジャーナル、CRCなし旧形式、依存chunk削除保護、KCP1上限のテストを追加。`tests/test-kcp-v2-compat.cjs`ではv2設定値の実際のv3内部設定・Rev.0.2.2 UIへの反映を確認します。
- 設定復元と保存データ検証は別段階です。フォルダー選択時はv2と同様に保存済み設定を先に画面へ反映し、元音源を選択した後の再開では、音源fingerprint・設定・planKey・全payload CRCの一致を改めて確認します。設定が画面に復元されたことだけで処理再開が保証されるわけではありません。



## Rev.0.2.12 UI方針
Rev.0.2.12はRev.0.2.2系列のUI配置を基準にしています。基本操作・詳細設定は「02 — エンコード設定」にまとめ、02-B独立パネルは表示しません。新しいFeature Policyは内部入力として維持し、Rev.0.2.2形式の操作値から変換します。KRM / Stage11は05診断の後、MRAレポート・出力より前に配置しています。

KASEチェックボックスは旧UIと同じくPrecision/Extreme時の許可設定です。Optimizedで強制実行する設定ではありません。AUTO状態はOptimizedでもチェック済みとして表示し、別の設定を変更してもKASEの強制／AUTO状態は上書きしません。v3内部でのみ表現できる独立HPSS+Kalmanは旧UIに復元専用オプションとして保持し、v2側では安全に再開照合不一致となります。


## Rev.0.2.12 — Rev.0.2.2系UIの復元
Rev.0.2.12ではRev.0.2.2の「02 — エンコード設定」内に詳細操作をまとめるUI構成へ戻しました。Detail Recovery、Hybrid Analysis、SBD、MRA、KASE、Dual-Window、GPO/GFREの操作を旧UI方式で表示し、内部Feature Policyへ変換します。02-Bの独立パネルは存在しません。KRM / Stage11パネルも05診断後・06 MRAレポート前の配置へ戻しています。

KASEチェックボックスは旧UIと同じくPrecision / Extremeでの許可設定です。AUTOはOptimized時もチェック済み表示とし、他のコントロールの変更で内部KASE設定が変わらないよう、アダプターは変更された項目だけを反映します。v3のみで表現可能な独立HPSS+Kalmanモードは復元時の識別用に保持し、v2で非等価なJARSとして再開されないようKCP configKeyに sentinel 値を残します。
