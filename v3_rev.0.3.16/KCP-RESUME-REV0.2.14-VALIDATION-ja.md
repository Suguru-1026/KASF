# KASF v3.0 Rev.0.2.14 — KCP再開経路の追加検証

## 変更

Rev.0.2.13の物理ディスク保存実装に対し、ブラウザー再起動後を模擬する回帰テストを追加した。アプリ本体の保存形式・UI・エンコード処理は変更していない。

## テスト手順

1. 新規物理ディスク保存先を作成し、32 byte KASF headerを保存する。
2. generation 1の空チェックポイントを保存する。
3. chunk 0を書き込み、generation 2として`nextChunk=1`を確定する。
4. 元のStoreインスタンスを破棄し、同じディレクトリに対して新しいStoreインスタンスを生成する。
5. `readMeta({verifyPayload:true})`でA/Bジャーナルと確定済みchunkを再検証する。
6. 再開後の`append()`がchunk 1へ書き込み、chunk 0を保持することを確認する。
7. 2チャンクのレコード・committedBytes・CRC32Cを含む新しいチェックポイントを確定し、全体検証する。

## 結果

- 新しいStoreインスタンスでgenerationと`nextChunk=1`を復元できた。
- 再開後の追加データは`chunk-00000001.bin`へ保存され、`chunk-00000000.bin`は保持された。
- 2チャンクを含むチェックポイントの`verify()`が成功した。
- `bash RUN_TESTS.sh`は`ALL TESTS PASSED`で終了した。

## 検証範囲と未確認事項

これはNode.js上のFake File System Access APIによるストレージ層の再起動模擬である。保存済みチャンクの選択・カーソル復元・次チャンクへの追記を検証するが、実際のブラウザーでの音声Worker再生成、元音源fingerprint照合、全処理状態の連続性までを一括したエンドツーエンド試験ではない。実際の中断音声からの再開確認には、対応する元WAVと保存フォルダーを使ったブラウザー実行が必要。
