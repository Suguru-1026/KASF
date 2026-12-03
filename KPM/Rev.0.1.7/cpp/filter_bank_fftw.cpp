#include <array>
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

// Minimal FFTW declarations are used because this research container has the
// FFTW runtime library but not its development header package.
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

struct AlignedBuffers {
    double* time_in = nullptr;
    double* time_out = nullptr;
    fftw_complex* spec_in = nullptr;
    fftw_complex* spec_work = nullptr;
    fftw_plan forward = nullptr;
    fftw_plan inverse = nullptr;
    ~AlignedBuffers() {
        if (forward) fftw_destroy_plan(forward);
        if (inverse) fftw_destroy_plan(inverse);
        if (time_in) fftw_free(time_in);
        if (time_out) fftw_free(time_out);
        if (spec_in) fftw_free(spec_in);
        if (spec_work) fftw_free(spec_work);
    }
};

static void read_exact(std::ifstream& in, char* p, std::streamsize n) {
    in.read(p, n);
    if (in.gcount() != n) throw std::runtime_error("unexpected end of input file");
}

int main(int argc, char** argv) {
    if (argc != 10) {
        std::cerr << "usage: filter_bank_fftw NSAMPLES NCHANNELS NBANDS THREADS REPEATS INPUT.bin COEFFS.bin OUTPUT.bin| TAG\n";
        return 2;
    }
    try {
        const std::size_t ns = std::stoull(argv[1]);
        const std::size_t nc = std::stoull(argv[2]);
        const std::size_t nb = std::stoull(argv[3]);
        const int threads = std::stoi(argv[4]);
        const int repeats = std::stoi(argv[5]);
        const std::string input_path = argv[6];
        const std::string coeff_path = argv[7];
        const std::string output_path = argv[8];
        const std::string tag = argv[9];
        if (!ns || !nc || !nb || threads < 1 || repeats < 1) throw std::runtime_error("invalid dimensions/options");

        std::ifstream input(input_path, std::ios::binary);
        if (!input) throw std::runtime_error("cannot open input file");
        std::vector<double> x(ns * nc);
        read_exact(input, reinterpret_cast<char*>(x.data()), static_cast<std::streamsize>(x.size() * sizeof(double)));

        std::ifstream coeff_in(coeff_path, std::ios::binary);
        if (!coeff_in) throw std::runtime_error("cannot open coefficient file");
        std::vector<std::vector<double>> filters(nb);
        std::size_t max_len = 0;
        for (std::size_t b = 0; b < nb; ++b) {
            std::uint64_t length = 0;
            read_exact(coeff_in, reinterpret_cast<char*>(&length), sizeof(length));
            if (length == 0 || length > 10000000ULL) throw std::runtime_error("invalid filter length");
            filters[b].resize(static_cast<std::size_t>(length));
            read_exact(coeff_in, reinterpret_cast<char*>(filters[b].data()),
                       static_cast<std::streamsize>(length * sizeof(double)));
            max_len = std::max(max_len, static_cast<std::size_t>(length));
        }

        std::size_t nfft_size = 1;
        while (nfft_size < ns + max_len - 1) nfft_size <<= 1;
        if (nfft_size > static_cast<std::size_t>(1U << 30)) throw std::runtime_error("FFT size too large");
        const int nfft = static_cast<int>(nfft_size);
        const std::size_t nf = nfft_size / 2 + 1;
        const auto setup_t0 = std::chrono::steady_clock::now();
        if (!fftw_init_threads()) throw std::runtime_error("FFTW thread initialization failed");
        fftw_plan_with_nthreads(threads);

        AlignedBuffers work;
        work.time_in = static_cast<double*>(fftw_malloc(sizeof(double) * nfft_size));
        work.time_out = static_cast<double*>(fftw_malloc(sizeof(double) * nfft_size));
        work.spec_in = static_cast<fftw_complex*>(fftw_malloc(sizeof(fftw_complex) * nf));
        work.spec_work = static_cast<fftw_complex*>(fftw_malloc(sizeof(fftw_complex) * nf));
        if (!work.time_in || !work.time_out || !work.spec_in || !work.spec_work)
            throw std::runtime_error("FFTW allocation failed");
        constexpr unsigned FFTW_ESTIMATE = 1U << 6;
        work.forward = fftw_plan_dft_r2c_1d(nfft, work.time_in, work.spec_in, FFTW_ESTIMATE);
        work.inverse = fftw_plan_dft_c2r_1d(nfft, work.spec_work, work.time_out, FFTW_ESTIMATE);
        if (!work.forward || !work.inverse) throw std::runtime_error("FFTW plan creation failed");

        // Filter spectra are invariant between input blocks, so compute once.
        std::vector<std::vector<std::array<double, 2>>> filter_spectra(nb, std::vector<std::array<double, 2>>(nf));
        for (std::size_t b = 0; b < nb; ++b) {
            std::fill(work.time_in, work.time_in + nfft_size, 0.0);
            std::copy(filters[b].begin(), filters[b].end(), work.time_in);
            fftw_execute_dft_r2c(work.forward, work.time_in, work.spec_in);
            for (std::size_t k = 0; k < nf; ++k) {
                filter_spectra[b][k][0] = work.spec_in[k][0];
                filter_spectra[b][k][1] = work.spec_in[k][1];
            }
        }

        const auto setup_t1 = std::chrono::steady_clock::now();
        const double setup_seconds = std::chrono::duration<double>(setup_t1 - setup_t0).count();

        std::vector<double> y(nb * nc * ns, 0.0);
        std::vector<std::vector<std::array<double, 2>>> input_spectra(nc, std::vector<std::array<double, 2>>(nf));
        std::vector<double> times;
        times.reserve(static_cast<std::size_t>(repeats));
        for (int rep = 0; rep < repeats; ++rep) {
            const auto t0 = std::chrono::steady_clock::now();
            // Transform each input channel once.
            for (std::size_t c = 0; c < nc; ++c) {
                std::fill(work.time_in, work.time_in + nfft_size, 0.0);
                for (std::size_t n = 0; n < ns; ++n) work.time_in[n] = x[n * nc + c];
                fftw_execute_dft_r2c(work.forward, work.time_in, work.spec_in);
                for (std::size_t k = 0; k < nf; ++k) {
                    input_spectra[c][k][0] = work.spec_in[k][0];
                    input_spectra[c][k][1] = work.spec_in[k][1];
                }
            }
            // Each band/channel pair requires one spectral product and inverse FFT.
            for (std::size_t b = 0; b < nb; ++b) {
                for (std::size_t c = 0; c < nc; ++c) {
                    for (std::size_t k = 0; k < nf; ++k) {
                        const double ar = filter_spectra[b][k][0];
                        const double ai = filter_spectra[b][k][1];
                        const double br = input_spectra[c][k][0];
                        const double bi = input_spectra[c][k][1];
                        work.spec_work[k][0] = ar * br - ai * bi;
                        work.spec_work[k][1] = ar * bi + ai * br;
                    }
                    fftw_execute_dft_c2r(work.inverse, work.spec_work, work.time_out);
                    const std::size_t base = (b * nc + c) * ns;
                    const double scale = 1.0 / static_cast<double>(nfft_size);
                    for (std::size_t n = 0; n < ns; ++n) y[base + n] = work.time_out[n] * scale;
                }
            }
            const auto t1 = std::chrono::steady_clock::now();
            times.push_back(std::chrono::duration<double>(t1 - t0).count());
        }

        std::sort(times.begin(), times.end());
        const double median_seconds = times[times.size() / 2];
        double checksum = 0.0;
        for (double v : y) checksum += std::abs(v);
        if (output_path != "-") {
            std::ofstream output(output_path, std::ios::binary);
            if (!output) throw std::runtime_error("cannot open output file");
            output.write(reinterpret_cast<const char*>(y.data()),
                         static_cast<std::streamsize>(y.size() * sizeof(double)));
            if (!output) throw std::runtime_error("failed writing output file");
        }
        std::cout << std::setprecision(12)
                  << "tag=" << tag << " threads=" << threads << " samples=" << ns
                  << " channels=" << nc << " bands=" << nb << " nfft=" << nfft
                  << " repeats=" << repeats << " setup_seconds=" << setup_seconds
                  << " median_seconds=" << median_seconds
                  << " total_one_shot_seconds=" << (setup_seconds + median_seconds)
                  << " min_seconds=" << times.front() << " max_seconds=" << times.back()
                  << " checksum=" << checksum << "\n";
    } catch (const std::exception& e) {
        std::cerr << "error: " << e.what() << "\n";
        return 1;
    }
    return 0;
}
