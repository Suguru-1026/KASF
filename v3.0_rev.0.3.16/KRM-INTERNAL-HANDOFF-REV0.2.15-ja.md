# KRM Internal Handoff — Rev.0.2.16

- KASF生成完了後、生成済みKASF bytesとエンコーダへ渡した元チャンネル配列をメモリ内でKRM External Reader / Stage11へ引き継ぐ。
- 元PCMは整数化せずFloat32として保持し、Stage11残差計算用にFloat64 viewを構築する。
- チャンネル数・サンプル数・生成レートを引き継ぐ。Stage11 v1.1の44.1kHz制約に合わない場合は暗黙変換せず、自動導線のみ停止する。
- KRM JSONは生成完了時に作成し、既存のJSON保存ボタンから保存可能。外部ファイル選択UIは従来どおり残す。
- 入力PCMはAudioBufferデコード後の信号であり、元WAVのバイト列そのものではない。元WAVの形式・ビット深度を偽装せず、Float32内部PCMとしてmanifestに記録する。
- Rev.0.2.16ではKRM-IF v0.3 Float32 Source/Baseの生成・検証・WAV復元試験と、KRM UIのv0.2/v0.3振り分け試験を追加。
- Node.js回帰テストはPASS。実ブラウザー / Chromebookでの操作・長時間メモリ挙動は未確認。
