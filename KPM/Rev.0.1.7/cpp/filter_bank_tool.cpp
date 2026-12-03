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
#ifdef _OPENMP
#include <omp.h>
#endif

static void read_exact(std::ifstream& in, char* p, std::streamsize n) {
    in.read(p, n);
    if (in.gcount() != n) throw std::runtime_error("unexpected end of input file");
}

int main(int argc, char** argv) {
    if (argc != 10) {
        std::cerr << "usage: filter_bank_tool NSAMPLES NCHANNELS NBANDS THREADS REPEATS INPUT.bin COEFFS.bin OUTPUT.bin| -\n";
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
#ifdef _OPENMP
        omp_set_num_threads(threads);
#else
        if (threads != 1) throw std::runtime_error("compiled without OpenMP; THREADS must be 1");
#endif
        std::ifstream input(input_path, std::ios::binary);
        if (!input) throw std::runtime_error("cannot open input file");
        std::vector<double> x(ns * nc);
        read_exact(input, reinterpret_cast<char*>(x.data()), static_cast<std::streamsize>(x.size() * sizeof(double)));

        std::ifstream coeff_in(coeff_path, std::ios::binary);
        if (!coeff_in) throw std::runtime_error("cannot open coefficient file");
        std::vector<std::vector<double>> filters(nb);
        for (std::size_t b = 0; b < nb; ++b) {
            std::uint64_t length = 0;
            read_exact(coeff_in, reinterpret_cast<char*>(&length), sizeof(length));
            if (length == 0 || length > 10000000ULL) throw std::runtime_error("invalid filter length");
            filters[b].resize(static_cast<std::size_t>(length));
            read_exact(coeff_in, reinterpret_cast<char*>(filters[b].data()),
                       static_cast<std::streamsize>(length * sizeof(double)));
        }

        std::vector<double> y(nb * nc * ns, 0.0);
        std::vector<double> times;
        times.reserve(static_cast<std::size_t>(repeats));
        for (int rep = 0; rep < repeats; ++rep) {
            const auto t0 = std::chrono::steady_clock::now();
            #pragma omp parallel for collapse(2) schedule(static)
            for (long long bb = 0; bb < static_cast<long long>(nb); ++bb) {
                for (long long cc = 0; cc < static_cast<long long>(nc); ++cc) {
                    const auto& h = filters[static_cast<std::size_t>(bb)];
                    const std::size_t b = static_cast<std::size_t>(bb);
                    const std::size_t c = static_cast<std::size_t>(cc);
                    const std::size_t base = (b * nc + c) * ns;
                    for (std::size_t n = 0; n < ns; ++n) {
                        double acc = 0.0;
                        const std::size_t limit = std::min(n, h.size() - 1);
                        #pragma omp simd reduction(+:acc)
                        for (std::size_t k = 0; k <= limit; ++k)
                            acc += h[k] * x[(n - k) * nc + c];
                        y[base + n] = acc;
                    }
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
                  << " channels=" << nc << " bands=" << nb << " repeats=" << repeats
                  << " median_seconds=" << median_seconds
                  << " min_seconds=" << times.front() << " max_seconds=" << times.back()
                  << " checksum=" << checksum << "\n";
    } catch (const std::exception& e) {
        std::cerr << "error: " << e.what() << "\n";
        return 1;
    }
    return 0;
}
