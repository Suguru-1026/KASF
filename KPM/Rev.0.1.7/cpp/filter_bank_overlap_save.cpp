#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <string>
#include <vector>

// Minimal FFTW declarations: the runtime library is present in the Linux
// research image, while the development header package is not installed.
extern "C" {
    typedef double fftw_complex[2];
    typedef struct fftw_plan_s *fftw_plan;
    void* fftw_malloc(std::size_t n);
    void fftw_free(void* p);
    int fftw_init_threads(void);
    void fftw_plan_with_nthreads(int nthreads);
    fftw_plan fftw_plan_dft_r2c_1d(int n, double* in, fftw_complex* out, unsigned flags);
    fftw_plan fftw_plan_dft_c2r_1d(int n, fftw_complex* in, double* out, unsigned flags);
    void fftw_execute_dft_r2c(const fftw_plan p, double* in, fftw_complex* out);
    void fftw_execute_dft_c2r(const fftw_plan p, fftw_complex* in, double* out);
    void fftw_destroy_plan(fftw_plan p);
}

struct FftwWorkspace {
    double* time_in = nullptr;
    double* time_out = nullptr;
    fftw_complex* spectrum_in = nullptr;
    fftw_complex* spectrum_work = nullptr;
    fftw_plan forward = nullptr;
    fftw_plan inverse = nullptr;
    ~FftwWorkspace() {
        if (forward) fftw_destroy_plan(forward);
        if (inverse) fftw_destroy_plan(inverse);
        if (time_in) fftw_free(time_in);
        if (time_out) fftw_free(time_out);
        if (spectrum_in) fftw_free(spectrum_in);
        if (spectrum_work) fftw_free(spectrum_work);
    }
};

static void read_exact(std::ifstream& in, char* p, std::streamsize n) {
    in.read(p, n);
    if (in.gcount() != n) throw std::runtime_error("unexpected end of input file");
}

static std::size_t checked_mul(std::size_t a, std::size_t b, const char* what) {
    if (a != 0 && b > std::numeric_limits<std::size_t>::max() / a)
        throw std::runtime_error(std::string("size overflow: ") + what);
    return a * b;
}

static std::size_t next_power_of_two(std::size_t v) {
    if (v == 0) return 1;
    std::size_t n = 1;
    while (n < v) {
        if (n > (std::numeric_limits<std::size_t>::max() >> 1))
            throw std::runtime_error("FFT size overflow");
        n <<= 1;
    }
    return n;
}

int main(int argc, char** argv) {
    if (argc != 11) {
        std::cerr << "usage: filter_bank_overlap_save NSAMPLES NCHANNELS NBANDS THREADS BLOCKSIZE REPEATS INPUT.bin COEFFS.bin OUTPUT.bin|- TAG\n";
        return 2;
    }
    try {
        const std::size_t ns = std::stoull(argv[1]);
        const std::size_t nc = std::stoull(argv[2]);
        const std::size_t nb = std::stoull(argv[3]);
        const int threads = std::stoi(argv[4]);
        const std::size_t block_size = std::stoull(argv[5]);
        const int repeats = std::stoi(argv[6]);
        const std::string input_path = argv[7];
        const std::string coeff_path = argv[8];
        const std::string output_path = argv[9];
        const std::string tag = argv[10];
        if (!ns || !nc || !nb || threads < 1 || !block_size || repeats < 1)
            throw std::runtime_error("invalid dimensions/options");

        const std::size_t input_count = checked_mul(ns, nc, "input samples");
        (void)input_count; // validated for overflow even though input is streamed
        const std::size_t output_count = checked_mul(checked_mul(nb, nc, "output bands/channels"), ns, "output samples");
        if (output_path != "-" && output_path == input_path)
            throw std::runtime_error("input and output paths must be different");
        std::ifstream input(input_path, std::ios::binary);
        if (!input) throw std::runtime_error("cannot open input file");
        input.seekg(0, std::ios::end);
        const std::streamoff actual_input_bytes = input.tellg();
        const std::size_t expected_input_bytes = checked_mul(input_count, sizeof(double), "input bytes");
        if (actual_input_bytes < 0 || static_cast<std::uint64_t>(actual_input_bytes) != expected_input_bytes)
            throw std::runtime_error("input file size does not match NSAMPLES x NCHANNELS float64 values");
        input.seekg(0, std::ios::beg);
        if (!input) throw std::runtime_error("cannot rewind input file after size check");

        std::ifstream coeff_in(coeff_path, std::ios::binary);
        if (!coeff_in) throw std::runtime_error("cannot open coefficient file");
        std::vector<std::vector<double>> filters(nb);
        std::size_t max_len = 0;
        for (std::size_t b = 0; b < nb; ++b) {
            std::uint64_t length = 0;
            read_exact(coeff_in, reinterpret_cast<char*>(&length), sizeof(length));
            if (length == 0 || length > 10000000ULL)
                throw std::runtime_error("invalid filter length");
            filters[b].resize(static_cast<std::size_t>(length));
            read_exact(coeff_in, reinterpret_cast<char*>(filters[b].data()),
                       static_cast<std::streamsize>(length * sizeof(double)));
            max_len = std::max(max_len, static_cast<std::size_t>(length));
        }

        // A common maximum-filter history lets all bands share one forward
        // transform per channel and block. The larger overlap is deliberate:
        // it preserves every band's causal history while allowing reuse.
        const std::size_t overlap = max_len - 1;
        if (overlap > (std::numeric_limits<std::size_t>::max() - block_size) / 2)
            throw std::runtime_error("block/overlap size overflow");
        const std::size_t required_fft = block_size + 2 * overlap;
        const std::size_t nfft_size = next_power_of_two(required_fft);
        if (nfft_size > static_cast<std::size_t>(1U << 27))
            throw std::runtime_error("FFT size exceeds safety limit");
        const int nfft = static_cast<int>(nfft_size);
        const std::size_t nf = nfft_size / 2 + 1;

        const auto setup_start = std::chrono::steady_clock::now();
        if (!fftw_init_threads()) throw std::runtime_error("FFTW thread initialization failed");
        fftw_plan_with_nthreads(threads);
        FftwWorkspace work;
        work.time_in = static_cast<double*>(fftw_malloc(sizeof(double) * nfft_size));
        work.time_out = static_cast<double*>(fftw_malloc(sizeof(double) * nfft_size));
        work.spectrum_in = static_cast<fftw_complex*>(fftw_malloc(sizeof(fftw_complex) * nf));
        work.spectrum_work = static_cast<fftw_complex*>(fftw_malloc(sizeof(fftw_complex) * nf));
        if (!work.time_in || !work.time_out || !work.spectrum_in || !work.spectrum_work)
            throw std::runtime_error("FFTW allocation failed");

        constexpr unsigned FFTW_ESTIMATE = 1U << 6;
        work.forward = fftw_plan_dft_r2c_1d(nfft, work.time_in, work.spectrum_in, FFTW_ESTIMATE);
        work.inverse = fftw_plan_dft_c2r_1d(nfft, work.spectrum_work, work.time_out, FFTW_ESTIMATE);
        if (!work.forward || !work.inverse) throw std::runtime_error("FFTW plan creation failed");

        // Precompute all filter spectra once for the selected block size.
        std::vector<std::vector<std::array<double, 2>>> filter_spectra(
            nb, std::vector<std::array<double, 2>>(nf));
        for (std::size_t b = 0; b < nb; ++b) {
            std::fill(work.time_in, work.time_in + nfft_size, 0.0);
            std::copy(filters[b].begin(), filters[b].end(), work.time_in);
            fftw_execute_dft_r2c(work.forward, work.time_in, work.spectrum_in);
            for (std::size_t k = 0; k < nf; ++k) {
                filter_spectra[b][k][0] = work.spectrum_in[k][0];
                filter_spectra[b][k][1] = work.spectrum_in[k][1];
            }
        }
        const auto setup_end = std::chrono::steady_clock::now();
        const double setup_seconds = std::chrono::duration<double>(setup_end - setup_start).count();

        std::vector<std::vector<std::array<double, 2>>> input_spectra(
            nc, std::vector<std::array<double, 2>>(nf));
        std::vector<double> history(checked_mul(nc, overlap, "history"), 0.0);
        std::vector<double> input_block(checked_mul(block_size, nc, "input block"), 0.0);
        std::vector<double> output_chunk(block_size, 0.0);
        std::vector<double> timings;
        timings.reserve(static_cast<std::size_t>(repeats));
        const double scale = 1.0 / static_cast<double>(nfft_size);
        std::size_t block_count = 0;
        double checksum = 0.0;

        std::ofstream output;
        if (output_path != "-") {
            output.open(output_path, std::ios::binary | std::ios::trunc);
            if (!output) throw std::runtime_error("cannot open output file");
            const std::size_t output_bytes = checked_mul(output_count, sizeof(double), "output bytes");
            if (output_bytes > static_cast<std::size_t>(std::numeric_limits<std::streamoff>::max()))
                throw std::runtime_error("output file exceeds stream offset limit");
            if (output_bytes) {
                output.seekp(static_cast<std::streamoff>(output_bytes - 1));
                output.put('\0');
                if (!output) throw std::runtime_error("failed to size output file");
            }
            output.seekp(0);
        }

        for (int rep = 0; rep < repeats; ++rep) {
            std::fill(history.begin(), history.end(), 0.0);
            std::fill(input_block.begin(), input_block.end(), 0.0);
            input.clear();
            input.seekg(0);
            if (!input) throw std::runtime_error("cannot rewind input file");
            const auto t0 = std::chrono::steady_clock::now();
            block_count = 0;
            double rep_checksum = 0.0;
            for (std::size_t offset = 0; offset < ns; offset += block_size) {
                const std::size_t count = std::min(block_size, ns - offset);
                ++block_count;
                const std::size_t block_values = checked_mul(count, nc, "input block values");
                read_exact(input, reinterpret_cast<char*>(input_block.data()),
                           static_cast<std::streamsize>(checked_mul(block_values, sizeof(double), "input block bytes")));

                // Build [maximum history | current block | zero padding] and
                // transform each channel once, shared by all analysis bands.
                for (std::size_t c = 0; c < nc; ++c) {
                    std::fill(work.time_in, work.time_in + nfft_size, 0.0);
                    if (overlap) {
                        const double* hist = history.data() + c * overlap;
                        std::copy(hist, hist + overlap, work.time_in);
                    }
                    for (std::size_t n = 0; n < count; ++n)
                        work.time_in[overlap + n] = input_block[n * nc + c];
                    fftw_execute_dft_r2c(work.forward, work.time_in, work.spectrum_in);
                    for (std::size_t k = 0; k < nf; ++k) {
                        input_spectra[c][k][0] = work.spectrum_in[k][0];
                        input_spectra[c][k][1] = work.spectrum_in[k][1];
                    }
                }

                // Valid samples begin at 'overlap'; the common history length
                // is at least every filter's memory, so all bands are causal.
                for (std::size_t b = 0; b < nb; ++b) {
                    for (std::size_t c = 0; c < nc; ++c) {
                        for (std::size_t k = 0; k < nf; ++k) {
                            const double ar = filter_spectra[b][k][0];
                            const double ai = filter_spectra[b][k][1];
                            const double br = input_spectra[c][k][0];
                            const double bi = input_spectra[c][k][1];
                            work.spectrum_work[k][0] = ar * br - ai * bi;
                            work.spectrum_work[k][1] = ar * bi + ai * br;
                        }
                        fftw_execute_dft_c2r(work.inverse, work.spectrum_work, work.time_out);
                        const std::size_t base_value = (b * nc + c) * ns + offset;
                        for (std::size_t n = 0; n < count; ++n) {
                            const double value = work.time_out[overlap + n] * scale;
                            output_chunk[n] = value;
                            rep_checksum += std::abs(value);
                        }
                        if (output_path != "-") {
                            const std::size_t byte_offset = checked_mul(base_value, sizeof(double), "output offset");
                            if (byte_offset > static_cast<std::size_t>(std::numeric_limits<std::streamoff>::max()))
                                throw std::runtime_error("output offset exceeds stream limit");
                            output.seekp(static_cast<std::streamoff>(byte_offset));
                            output.write(reinterpret_cast<const char*>(output_chunk.data()),
                                         static_cast<std::streamsize>(count * sizeof(double)));
                            if (!output) throw std::runtime_error("failed writing output block");
                        }
                    }
                }

                // Retain the last maximum-filter-length history samples.
                // Handles block_size smaller than overlap as well.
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
            }
            const auto t1 = std::chrono::steady_clock::now();
            timings.push_back(std::chrono::duration<double>(t1 - t0).count());
            checksum = rep_checksum;
        }

        if (output_path != "-") {
            output.flush();
            if (!output) throw std::runtime_error("failed flushing output file");
        }
        std::sort(timings.begin(), timings.end());
        std::cout << std::setprecision(12)
                  << "tag=" << tag << " threads=" << threads << " samples=" << ns
                  << " channels=" << nc << " bands=" << nb << " block_size=" << block_size
                  << " blocks=" << block_count << " overlap=" << overlap << " nfft=" << nfft
                  << " repeats=" << repeats << " setup_seconds=" << setup_seconds
                  << " median_seconds=" << timings[timings.size() / 2]
                  << " min_seconds=" << timings.front() << " max_seconds=" << timings.back()
                  << " checksum=" << checksum << " output_values=" << output_count << "\n";
    } catch (const std::exception& e) {
        std::cerr << "error: " << e.what() << "\n";
        return 1;
    }
    return 0;
}
