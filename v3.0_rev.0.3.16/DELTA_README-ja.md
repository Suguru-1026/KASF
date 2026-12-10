# KASF v3.0 Rev.0.2.16 差分パッケージ

適用先: KASF v3.0 Rev.0.2.15

この差分は、KRM Browser ToolsでIEEE Float32 WAVのSource/BaseペアをKRM-IF v0.3として生成し、版番号に応じて検証・WAV復元する経路を追加します。整数PCM WAVはKRM-IF v0.2の従来経路を維持します。加えて、Rev.0.2.15から残っていたHTML名・テスト参照・ドキュメントの版番号不整合を修正します。

差分ZIP内のファイルを同じ相対パスへ上書きし、`DELETE_FILES.txt`に列挙された旧HTML / 旧Manifestを削除してください。完全な置換にはフルZIPを使用してください。

検証: `bash RUN_TESTS.sh` — ALL TESTS PASSED。Chromebook実機検証は未実施です。
