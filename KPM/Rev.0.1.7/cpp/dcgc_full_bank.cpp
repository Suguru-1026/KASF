#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <fstream>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <string>
#include <vector>

// Minimal FFTW declarations: runtime library is available even when the
// development header package is not installed.
extern "C" {
    typedef double fftw_complex[2];
    typedef struct fftw_plan_s *fftw_plan;
    void* fftw_malloc(std::size_t n);
    void fftw_free(void* p);
    fftw_plan fftw_plan_dft_r2c_1d(int n, double* in, fftw_complex* out, unsigned flags);
    fftw_plan fftw_plan_dft_c2r_1d(int n, fftw_complex* in, double* out, unsigned flags);
    void fftw_execute_dft_r2c(const fftw_plan p, double* in, fftw_complex* out);
    void fftw_execute_dft_c2r(const fftw_plan p, fftw_complex* in, double* out);
    void fftw_destroy_plan(fftw_plan p);
}


extern "C" int kpm_dcgc_control_bank(
    const double*, const double*, const double*, std::size_t, std::size_t,
    double*, double*, double*, double*, double*, double*, std::uint8_t*,
    double, const double*, double, double, int, double, double, double,
    double, double, double, double, double, double, double*, double*,
    double*, double*, double*, double*, int);

namespace {
using Clock = std::chrono::steady_clock;
struct Complex2 { double re; double im; };

std::size_t checked_mul(std::size_t a, std::size_t b, const char* what) {
    if (a && b > std::numeric_limits<std::size_t>::max() / a)
        throw std::runtime_error(std::string("size overflow: ") + what);
    return a * b;
}

std::size_t next_power_of_two(std::size_t value) {
    if (!value) return 1;
    std::size_t result = 1;
    while (result < value) {
        if (result > std::numeric_limits<std::size_t>::max() / 2)
            throw std::runtime_error("FFT size overflow");
        result <<= 1U;
    }
    return result;
}

void read_exact(std::istream& in, char* data, std::size_t bytes, const char* what) {
    if (bytes > static_cast<std::size_t>(std::numeric_limits<std::streamsize>::max()))
        throw std::runtime_error(std::string("read too large: ") + what);
    in.read(data, static_cast<std::streamsize>(bytes));
    if (!in || static_cast<std::size_t>(in.gcount()) != bytes)
        throw std::runtime_error(std::string("truncated input: ") + what);
}

void write_exact(std::ostream& out, const char* data, std::size_t bytes, const char* what) {
    if (bytes > static_cast<std::size_t>(std::numeric_limits<std::streamsize>::max()))
        throw std::runtime_error(std::string("write too large: ") + what);
    out.write(data, static_cast<std::streamsize>(bytes));
    if (!out) throw std::runtime_error(std::string("write failed: ") + what);
}

struct StreamConfig {
    std::size_t input_channel = 0;
    double main_peak_hz = 0.0;
    std::vector<double> main_taps;
    std::vector<double> level_taps;
    std::vector<double> level_sos; // sections x [b0,b1,b2,a0,a1,a2]
};

struct Parameters {
    double sample_rate = 0.0;
    int sections = 0;
    double b2 = 0.0, c2 = 0.0;
    double fratio_intercept = 0.0, fratio_slope = 0.0;
    double tau_level_ms = 0.0, w_level = 0.0;
    double v1_level = 0.0, v2_level = 0.0;
    double reference_level_db = 0.0;
    double min_level_db = 0.0, max_level_db = 0.0;
};

std::size_t load_config(const std::string& path, std::size_t expected_streams,
                        Parameters& p, std::vector<StreamConfig>& cfg) {
    std::ifstream in(path, std::ios::binary);
    if (!in) throw std::runtime_error("cannot open config file");
    char magic[8]{};
    read_exact(in, magic, sizeof(magic), "config magic");
    const char expected[8] = {'K','P','M','D','G','C','0','1'};
    if (!std::equal(std::begin(magic), std::end(magic), std::begin(expected)))
        throw std::runtime_error("unsupported config magic/version");
    std::uint64_t streams64 = 0, sections64 = 0;
    read_exact(in, reinterpret_cast<char*>(&streams64), sizeof(streams64), "stream count");
    read_exact(in, reinterpret_cast<char*>(&sections64), sizeof(sections64), "section count");
    read_exact(in, reinterpret_cast<char*>(&p.sample_rate), sizeof(double), "sample rate");
    if (streams64 != expected_streams || streams64 == 0 || streams64 > 100000 ||
        sections64 == 0 || sections64 > 64)
        throw std::runtime_error("config dimensions do not match command line");
    p.sections = static_cast<int>(sections64);
    double* scalar_fields[] = {
        &p.b2, &p.c2, &p.fratio_intercept, &p.fratio_slope,
        &p.tau_level_ms, &p.w_level, &p.v1_level, &p.v2_level,
        &p.reference_level_db, &p.min_level_db, &p.max_level_db
    };
    for (double* field : scalar_fields)
        read_exact(in, reinterpret_cast<char*>(field), sizeof(double), "dcGC parameter");
    for (double value : {p.sample_rate, p.b2, p.c2, p.fratio_intercept,
                         p.fratio_slope, p.tau_level_ms, p.w_level, p.v1_level,
                         p.v2_level, p.reference_level_db, p.min_level_db,
                         p.max_level_db}) {
        if (!std::isfinite(value)) throw std::runtime_error("non-finite config parameter");
    }
    if (!(p.sample_rate > 0.0 && p.b2 > 0.0 && p.tau_level_ms > 0.0 &&
          p.w_level >= 0.0 && p.w_level <= 1.0 && p.v1_level > 0.0 &&
          p.v2_level > 0.0 && p.min_level_db <= p.max_level_db))
        throw std::runtime_error("invalid dcGC parameter values");

    cfg.resize(expected_streams);
    std::size_t max_taps = 0;
    for (std::size_t s = 0; s < expected_streams; ++s) {
        std::uint32_t channel32 = 0;
        std::uint64_t main_len64 = 0, level_len64 = 0;
        StreamConfig& item = cfg[s];
        read_exact(in, reinterpret_cast<char*>(&channel32), sizeof(channel32), "stream channel");
        read_exact(in, reinterpret_cast<char*>(&item.main_peak_hz), sizeof(double), "main peak");
        read_exact(in, reinterpret_cast<char*>(&main_len64), sizeof(main_len64), "main tap count");
        read_exact(in, reinterpret_cast<char*>(&level_len64), sizeof(level_len64), "level tap count");
        if (main_len64 == 0 || level_len64 == 0 || main_len64 > 10000000ULL || level_len64 > 10000000ULL)
            throw std::runtime_error("invalid pGC tap count");
        item.input_channel = static_cast<std::size_t>(channel32);
        item.main_taps.resize(static_cast<std::size_t>(main_len64));
        item.level_taps.resize(static_cast<std::size_t>(level_len64));
        item.level_sos.resize(static_cast<std::size_t>(p.sections) * 6U);
        read_exact(in, reinterpret_cast<char*>(item.main_taps.data()),
                   item.main_taps.size() * sizeof(double), "main pGC taps");
        read_exact(in, reinterpret_cast<char*>(item.level_taps.data()),
                   item.level_taps.size() * sizeof(double), "level pGC taps");
        read_exact(in, reinterpret_cast<char*>(item.level_sos.data()),
                   item.level_sos.size() * sizeof(double), "fixed level SOS");
        if (!(std::isfinite(item.main_peak_hz) && item.main_peak_hz > 0.0 &&
              item.main_peak_hz < p.sample_rate * 0.5))
            throw std::runtime_error("invalid main pGC peak");
        for (double v : item.main_taps) if (!std::isfinite(v)) throw std::runtime_error("non-finite main tap");
        for (double v : item.level_taps) if (!std::isfinite(v)) throw std::runtime_error("non-finite level tap");
        for (int section = 0; section < p.sections; ++section) {
            const double* sos = item.level_sos.data() + static_cast<std::size_t>(section) * 6U;
            for (int j = 0; j < 6; ++j) if (!std::isfinite(sos[j])) throw std::runtime_error("non-finite SOS coefficient");
            if (std::abs(sos[3] - 1.0) > 1e-12) throw std::runtime_error("level SOS must have normalized a0=1");
        }
        max_taps = std::max(max_taps, std::max(item.main_taps.size(), item.level_taps.size()));
    }
    char extra = 0;
    if (in.read(&extra, 1)) throw std::runtime_error("unexpected trailing bytes in config");
    return max_taps;
}

} // namespace

int main(int argc, char** argv) {
    if (argc != 9) {
        std::cerr << "Usage: dcgc_full_bank NSAMPLES NCHANNELS NSTREAMS BLOCKSIZE THREADS INPUT.bin CONFIG.bin OUTPUT.bin\n";
        return 2;
    }
    try {
        const std::size_t ns = std::stoull(argv[1]);
        const std::size_t nc = std::stoull(argv[2]);
        const std::size_t streams = std::stoull(argv[3]);
        const std::size_t block_size = std::stoull(argv[4]);
        const int threads = std::stoi(argv[5]);
        const std::string input_path = argv[6];
        const std::string config_path = argv[7];
        const std::string output_path = argv[8];
        if (!ns || !nc || !streams || !block_size || threads < 1 || threads > 256)
            throw std::runtime_error("invalid dimensions or options");
        if (input_path == output_path || config_path == output_path)
            throw std::runtime_error("input/config/output paths must be distinct");

        Parameters p;
        std::vector<StreamConfig> cfg;
        const std::size_t max_taps = load_config(config_path, streams, p, cfg);
        for (const auto& s : cfg) if (s.input_channel >= nc) throw std::runtime_error("stream channel index out of range");
        const std::size_t input_values = checked_mul(ns, nc, "input samples");
        const std::size_t input_bytes = checked_mul(input_values, sizeof(double), "input bytes");
        std::ifstream input(input_path, std::ios::binary);
        if (!input) throw std::runtime_error("cannot open input file");
        input.seekg(0, std::ios::end);
        const std::streamoff actual_bytes = input.tellg();
        if (actual_bytes < 0 || static_cast<std::uint64_t>(actual_bytes) != input_bytes)
            throw std::runtime_error("input file size mismatch");
        input.seekg(0, std::ios::beg);

        const std::size_t overlap = max_taps - 1;
        if (overlap > (std::numeric_limits<std::size_t>::max() - block_size) / 2)
            throw std::runtime_error("block/overlap overflow");
        const std::size_t nfft_size = next_power_of_two(block_size + 2 * overlap);
        if (nfft_size > (1U << 25U)) throw std::runtime_error("FFT size exceeds configured safety limit");
        const int nfft = static_cast<int>(nfft_size);
        const std::size_t nf = nfft_size / 2 + 1;

        const auto setup_start = Clock::now();
        double* time_in = static_cast<double*>(fftw_malloc(sizeof(double) * nfft_size));
        double* time_out = static_cast<double*>(fftw_malloc(sizeof(double) * nfft_size));
        fftw_complex* spectrum_in = static_cast<fftw_complex*>(fftw_malloc(sizeof(fftw_complex) * nf));
        fftw_complex* spectrum_work = static_cast<fftw_complex*>(fftw_malloc(sizeof(fftw_complex) * nf));
        if (!time_in || !time_out || !spectrum_in || !spectrum_work)
            throw std::runtime_error("FFTW allocation failed");
        constexpr unsigned FFTW_ESTIMATE = 1U << 6U;
        fftw_plan forward = fftw_plan_dft_r2c_1d(nfft, time_in, spectrum_in, FFTW_ESTIMATE);
        fftw_plan inverse = fftw_plan_dft_c2r_1d(nfft, spectrum_work, time_out, FFTW_ESTIMATE);
        if (!forward || !inverse) throw std::runtime_error("FFTW plan creation failed");

        const std::size_t filter_count = checked_mul(streams, 2U, "filter count");
        std::vector<Complex2> filter_spectra(checked_mul(filter_count, nf, "filter spectra"));
        for (std::size_t s = 0; s < streams; ++s) {
            const std::vector<double>* taps[2] = {&cfg[s].main_taps, &cfg[s].level_taps};
            for (std::size_t kind = 0; kind < 2; ++kind) {
                std::fill(time_in, time_in + nfft_size, 0.0);
                std::copy(taps[kind]->begin(), taps[kind]->end(), time_in);
                fftw_execute_dft_r2c(forward, time_in, spectrum_in);
                const std::size_t filter_index = s * 2U + kind;
                for (std::size_t k = 0; k < nf; ++k) {
                    filter_spectra[filter_index * nf + k] = {spectrum_in[k][0], spectrum_in[k][1]};
                }
            }
        }
        const double setup_seconds = std::chrono::duration<double>(Clock::now() - setup_start).count();

        std::vector<Complex2> input_spectra(checked_mul(nc, nf, "input spectra"));
        std::vector<double> history(checked_mul(nc, overlap, "input history"), 0.0);
        std::vector<double> input_block(checked_mul(block_size, nc, "input block"), 0.0);
        std::vector<double> main_block(checked_mul(streams, block_size, "main block"), 0.0);
        std::vector<double> level_block(checked_mul(streams, block_size, "level block"), 0.0);
        std::vector<double> hpaf_block(checked_mul(streams, block_size, "fixed level block"), 0.0);
        std::vector<double> fixed_z1(checked_mul(streams, static_cast<std::size_t>(p.sections), "fixed SOS state"), 0.0);
        std::vector<double> fixed_z2(fixed_z1.size(), 0.0);
        std::vector<double> state_s1(streams, 0.0), state_s2(streams, 0.0);
        std::vector<double> x1(fixed_z1.size(), 0.0), x2(fixed_z1.size(), 0.0);
        std::vector<double> y1(fixed_z1.size(), 0.0), y2(fixed_z1.size(), 0.0);
        std::vector<double> peaks(streams, 0.0);
        for (std::size_t s = 0; s < streams; ++s) peaks[s] = cfg[s].main_peak_hz;
        std::vector<double> interleaved(checked_mul(streams, block_size, "interleaved output"), 0.0);
        std::vector<double> raw_compact(checked_mul(streams, block_size, "raw diagnostics"), 0.0);
        std::vector<double> used_compact(raw_compact.size(), 0.0);
        std::vector<double> ratio_compact(raw_compact.size(), 0.0);
        std::vector<double> s1_compact(raw_compact.size(), 0.0);
        std::vector<double> s2_compact(raw_compact.size(), 0.0);
        std::vector<std::uint8_t> clipped_compact(raw_compact.size(), 0U);
        std::vector<double> out_compact(raw_compact.size(), 0.0);
        std::vector<double> timing_fir;
        std::vector<double> timing_post;
        std::ofstream output(output_path, std::ios::binary | std::ios::trunc);
        if (!output) throw std::runtime_error("cannot open output file");
        const double scale = 1.0 / static_cast<double>(nfft_size);
        double checksum = 0.0;
        std::size_t blocks = 0;
        const auto process_start = Clock::now();

        for (std::size_t offset = 0; offset < ns; offset += block_size) {
            const std::size_t count = std::min(block_size, ns - offset);
            ++blocks;
            const std::size_t values = checked_mul(count, nc, "input block values");
            read_exact(input, reinterpret_cast<char*>(input_block.data()), values * sizeof(double), "PCM block");

            auto fir_start = Clock::now();
            for (std::size_t c = 0; c < nc; ++c) {
                std::fill(time_in, time_in + nfft_size, 0.0);
                if (overlap) {
                    const double* hist = history.data() + c * overlap;
                    std::copy(hist, hist + overlap, time_in);
                }
                for (std::size_t n = 0; n < count; ++n)
                    time_in[overlap + n] = input_block[n * nc + c];
                fftw_execute_dft_r2c(forward, time_in, spectrum_in);
                for (std::size_t k = 0; k < nf; ++k)
                    input_spectra[c * nf + k] = {spectrum_in[k][0], spectrum_in[k][1]};
            }

            for (std::size_t s = 0; s < streams; ++s) {
                const std::size_t c = cfg[s].input_channel;
                for (std::size_t kind = 0; kind < 2; ++kind) {
                    const std::size_t filter_index = s * 2U + kind;
                    for (std::size_t k = 0; k < nf; ++k) {
                        const Complex2 a = filter_spectra[filter_index * nf + k];
                        const Complex2 b = input_spectra[c * nf + k];
                        spectrum_work[k][0] = a.re * b.re - a.im * b.im;
                        spectrum_work[k][1] = a.re * b.im + a.im * b.re;
                    }
                    fftw_execute_dft_c2r(inverse, spectrum_work, time_out);
                    double* target = (kind == 0 ? main_block.data() : level_block.data()) + s * count;
                    for (std::size_t n = 0; n < count; ++n)
                        target[n] = time_out[overlap + n] * scale;
                }
            }
            // Preserve the previous input samples for the next overlap-save block.
            for (std::size_t c = 0; c < nc; ++c) {
                if (!overlap) continue;
                double* hist = history.data() + c * overlap;
                if (count >= overlap) {
                    const std::size_t start = count - overlap;
                    for (std::size_t n = 0; n < overlap; ++n)
                        hist[n] = input_block[(start + n) * nc + c];
                } else {
                    std::move(hist + count, hist + overlap, hist);
                    for (std::size_t n = 0; n < count; ++n)
                        hist[overlap - count + n] = input_block[n * nc + c];
                }
            }
            timing_fir.push_back(std::chrono::duration<double>(Clock::now() - fir_start).count());

            const auto post_start = Clock::now();
            // Fixed level-path compensation: scipy.signal.sosfilt-compatible DF-II-transposed state.
            for (std::size_t s = 0; s < streams; ++s) {
                const double* sos = cfg[s].level_sos.data();
                for (std::size_t n = 0; n < count; ++n) {
                    double value = level_block[s * count + n];
                    for (int section = 0; section < p.sections; ++section) {
                        const std::size_t si = s * static_cast<std::size_t>(p.sections) + static_cast<std::size_t>(section);
                        const double* coeff = sos + static_cast<std::size_t>(section) * 6U;
                        const double out = coeff[0] * value + fixed_z1[si];
                        fixed_z1[si] = coeff[1] * value - coeff[4] * out + fixed_z2[si];
                        fixed_z2[si] = coeff[2] * value - coeff[5] * out;
                        value = out;
                    }
                    hpaf_block[s * count + n] = value;
                }
            }

            const int control_rc = kpm_dcgc_control_bank(
                main_block.data(), level_block.data(), hpaf_block.data(),
                streams, count, out_compact.data(), raw_compact.data(), used_compact.data(),
                ratio_compact.data(), s1_compact.data(), s2_compact.data(), clipped_compact.data(),
                p.sample_rate, peaks.data(), p.b2, p.c2, p.sections,
                p.fratio_intercept, p.fratio_slope, p.tau_level_ms, p.w_level,
                p.v1_level, p.v2_level, p.reference_level_db, p.min_level_db,
                p.max_level_db, state_s1.data(), state_s2.data(), x1.data(), x2.data(),
                y1.data(), y2.data(), threads);
            if (control_rc != 0) throw std::runtime_error("dynamic dcGC control bank returned status " + std::to_string(control_rc));
            for (std::size_t n = 0; n < count; ++n) {
                for (std::size_t s = 0; s < streams; ++s) {
                    const double value = out_compact[s * count + n];
                    interleaved[n * streams + s] = value;
                    checksum += std::abs(value);
                }
            }
            write_exact(output, reinterpret_cast<const char*>(interleaved.data()),
                        checked_mul(checked_mul(count, streams, "output block values"), sizeof(double), "output block bytes"), "output block");
            timing_post.push_back(std::chrono::duration<double>(Clock::now() - post_start).count());
        }
        output.flush();
        if (!output) throw std::runtime_error("output flush failed");
        const double total_seconds = std::chrono::duration<double>(Clock::now() - process_start).count();
        auto median = [](std::vector<double> v) {
            if (v.empty()) return 0.0;
            const std::size_t m = v.size() / 2U;
            std::nth_element(v.begin(), v.begin() + static_cast<std::ptrdiff_t>(m), v.end());
            double value = v[m];
            if ((v.size() & 1U) == 0U) {
                std::nth_element(v.begin(), v.begin() + static_cast<std::ptrdiff_t>(m - 1U), v.end());
                value = 0.5 * (value + v[m - 1U]);
            }
            return value;
        };
        std::cout << "status=PASS\n"
                  << "samples=" << ns << "\nchannels=" << nc << "\nstreams=" << streams
                  << "\nblock_size=" << block_size << "\nfft_size=" << nfft_size
                  << "\nblocks=" << blocks << "\nthreads=" << threads
                  << "\nsetup_seconds=" << setup_seconds
                  << "\nmedian_fir_block_seconds=" << median(timing_fir)
                  << "\nmedian_post_block_seconds=" << median(timing_post)
                  << "\ntotal_process_seconds=" << total_seconds
                  << "\nstream_samples_per_second=" << (static_cast<double>(streams) * static_cast<double>(ns) / total_seconds)
                  << "\nchecksum=" << checksum << "\n";
        fftw_destroy_plan(forward);
        fftw_destroy_plan(inverse);
        fftw_free(time_in); fftw_free(time_out); fftw_free(spectrum_in); fftw_free(spectrum_work);
        return 0;
    } catch (const std::exception& ex) {
        std::cerr << "dcgc_full_bank_error: " << ex.what() << "\n";
        return 1;
    }
}
