# KASF WASM Kernel — ABI notes

この文書は、WASM export signatureとHTML内JavaScript adapterから読み取れる情報をまとめたものです。元ソースからの仕様書ではなく、観測できるABIの記録です。

すべての引数はWebAssembly関数レベルの型で表記します。`i32`のポインターはWASM32 Linear Memory内のbyte offsetです。実際の配列はJavaScript側で`Float64Array`として構築されています。

## Exports

| Export | WASM signature | JS adapter |
|---|---|---|
| `memory` | memory | 全kernel共有Linear Memory |
| `kasf_reset_heap` | `() -> ()` | workspace再確保前のallocator reset |
| `kasf_alloc` | `(i32) -> i32` | workspace byte数を割り当てる |
| `kasf_simd_enabled` | `() -> i32` | SIMD availability marker。実測値1 |
| `kasf_solve_ridge_qr` | `(i32,i32,i32,i32,i32,f64,i32,i32,i32) -> i32` | exportされるがadapterから直接呼ばれていない |
| `kasf_solve_ridge_qr_inplace` | `(i32,i32,i32,i32,i32,f64,i32,i32) -> i32` | `__KASF_WASM_SOLVE_READY`から呼び出す |
| `kasf_fft_inplace_scalar` | `(i32,i32,i32,i32) -> i32` | exportされるがadapterから直接呼ばれていない |
| `kasf_fft_inplace` | `(i32,i32,i32,i32,i32,i32) -> i32` | `__KASF_WASM_FFT`から呼び出す |
| `kasf_dpss_build_toeplitz` | `(i32,i32,i32) -> i32` | `__KASF_WASM_DPSS_TOEPLITZ`から呼び出す |
| `kasf_dpss_power_iteration` | `(i32,i32,i32,i32,i32,i32,i32,i32) -> i32` | `__KASF_WASM_DPSS_STEP`から呼び出す |
| `kasf_gpo_component_sse` | `(i32,i32,i32,i32,i32) -> i32` | `__KASF_WASM_GPO_SCORE`から呼び出す |
| `kasf_haar_best_update` | `(i32,i32,i32,i32,i32,i32,i32,f64,i32) -> i32` | `__KASF_WASM_HAAR_STEP`から呼び出す |
| `kasf_haar_residual_energy` | `(i32,i32) -> f64` | `__KASF_WASM_HAAR_FINISH`から呼び出す |
| `kasf_qrp_exact_gate` | `(i32,i32,i32,i32,i32,f64,f64,i32) -> i32` | `__KASF_WASM_QRP_GATE`から呼び出す |

## JavaScript adapterが公開する処理

### QR workspace

- `ensure(n,d)`は`rows = n + d`で、列ごとのFloat64Arrayを作る。
- 列は`rows`要素strideで配置される。
- targetは`n`要素、priorは`d`要素。
- `kasf_solve_ridge_qr_inplace`にはmatrix / target / prior / n / d / lambda / work pointersが渡される。
- 戻り値はrankとして扱われ、係数ベクトルはworkspaceのresult viewから取得される。

### FFT

`__KASF_WASM_FFT`は次の配列を渡します。

1. real Float64 buffer pointer
2. imag Float64 buffer pointer
3. stageごとのtwiddle values pointer（各stageのcos/sin pair）
4. twiddle real scratch pointer
5. twiddle imaginary scratch pointer
6. FFT length

adapterでWASM経路を使うサイズは2048、4096、および65536以上の2の累乗です。それ以外は呼び出し前にJS側で対象外となります。

### DPSS

- DPSS matrixは`n*n`要素。
- initial vectorは`n`要素。
- basis領域は最大`n*8`要素。
- previous vector count、output、scratch、n、iteration countが渡される。
- JS側では既定88 iterationを使用する。

### GPO / Haar / QRP

- GPOはoriginal / recon / deltaの範囲とcountを渡し、出力領域の先頭値をscoreとして読む。
- Haarはresidual、dictionary atom buffer、offset、length、hop、count、minScore、out bufferを渡す。出力領域はscore / dot / start / atomIndex / foundの順に読む。
- QRP gateはoriginal / recon / delta、sample count、hop、minFraction、energyLimit、outputを渡す。output先頭3値をaccept / gain / fractionとして読む。

## ABIで未確定なこと

- Ridge QRの数学的目的関数・正則化の完全な仕様。
- FFT scalar exportの内部利用箇所と詳細ABI。
- DPSSの行列正規化・固有ベクトル順序・符号規約。
- GPO SSE / Haar / QRPの全エラーコードと無効入力時の振る舞い。
- 元ソースのファイル構成、コンパイルマクロ、コンパイラ最適化条件。

これらは逆アセンブル、元ソース、または数値差分試験で追加確認が必要です。
