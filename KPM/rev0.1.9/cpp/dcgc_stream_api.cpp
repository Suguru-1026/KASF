#include "dcgc_stream_api.h"

#include <algorithm>
#include <cmath>
#include <array>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <limits>
#include <type_traits>
#include <mutex>
#include <memory>
#include <new>
#include <stdexcept>
#include <string>
#include <vector>

extern "C" {
    typedef double fftw_complex[2];
    typedef struct fftw_plan_s* fftw_plan;
    void* fftw_malloc(std::size_t n);
    void fftw_free(void* p);
    fftw_plan fftw_plan_dft_r2c_1d(int n, double* in, fftw_complex* out, unsigned flags);
    fftw_plan fftw_plan_dft_c2r_1d(int n, fftw_complex* in, double* out, unsigned flags);
    void fftw_execute_dft_r2c(const fftw_plan p, double* in, fftw_complex* out);
    void fftw_execute_dft_c2r(const fftw_plan p, fftw_complex* in, double* out);
    void fftw_destroy_plan(fftw_plan p);

    int kpm_dcgc_control_bank(
        const double*, const double*, const double*, std::size_t, std::size_t,
        double*, double*, double*, double*, double*, double*, std::uint8_t*,
        double, const double*, double, double, int, double, double, double,
        double, double, double, double, double, double, double*, double*,
        double*, double*, double*, double*, int);
}

#if defined(_WIN32)
#define KPM_EXPORT __declspec(dllexport)
#else
#define KPM_EXPORT __attribute__((visibility("default")))
#endif

namespace {
struct Complex2 { double re; double im; };
std::mutex& fftw_planner_mutex() { static std::mutex value; return value; }

constexpr std::array<uint8_t, 8> kStateMagic{{'K', 'P', 'M', 'D', 'G', 'C', 'S', '1'}};
constexpr uint32_t kStateVersion = 1U;
constexpr uint64_t kFnvOffset = 14695981039346656037ULL;
constexpr uint64_t kFnvPrime = 1099511628211ULL;

void hash_u64(uint64_t& hash, uint64_t value) noexcept {
    for (unsigned shift = 0; shift < 64U; shift += 8U) {
        hash ^= static_cast<uint8_t>((value >> shift) & 0xffU);
        hash *= kFnvPrime;
    }
}

void hash_double(uint64_t& hash, double value) noexcept {
    static_assert(sizeof(double) == sizeof(uint64_t), "checkpoint requires 64-bit double");
    uint64_t bits = 0;
    std::memcpy(&bits, &value, sizeof(bits));
    hash_u64(hash, bits);
}

void append_u32(std::vector<uint8_t>& output, uint32_t value) {
    for (unsigned shift = 0; shift < 32U; shift += 8U)
        output.push_back(static_cast<uint8_t>((value >> shift) & 0xffU));
}

void append_u64(std::vector<uint8_t>& output, uint64_t value) {
    for (unsigned shift = 0; shift < 64U; shift += 8U)
        output.push_back(static_cast<uint8_t>((value >> shift) & 0xffU));
}

void append_double(std::vector<uint8_t>& output, double value) {
    uint64_t bits = 0;
    std::memcpy(&bits, &value, sizeof(bits));
    append_u64(output, bits);
}

struct StateReader {
    const uint8_t* data;
    size_t size;
    size_t position = 0;

    void require(size_t amount) {
        if (amount > size - position) throw std::runtime_error("checkpoint is truncated");
    }
    uint32_t read_u32() {
        require(4U);
        uint32_t value = 0;
        for (unsigned i = 0; i < 4U; ++i)
            value |= static_cast<uint32_t>(data[position++]) << (8U * i);
        return value;
    }
    uint64_t read_u64() {
        require(8U);
        uint64_t value = 0;
        for (unsigned i = 0; i < 8U; ++i)
            value |= static_cast<uint64_t>(data[position++]) << (8U * i);
        return value;
    }
    double read_double() {
        const uint64_t bits = read_u64();
        double value = 0.0;
        std::memcpy(&value, &bits, sizeof(value));
        if (!std::isfinite(value)) throw std::runtime_error("checkpoint contains non-finite state");
        return value;
    }
};

void set_error(char* output, size_t capacity, const std::string& message) noexcept {
    if (!output || capacity == 0) return;
    const size_t count = std::min(capacity - 1, message.size());
    std::memcpy(output, message.data(), count);
    output[count] = '\0';
}

size_t checked_mul(size_t a, size_t b, const char* label) {
    if (a != 0 && b > std::numeric_limits<size_t>::max() / a)
        throw std::runtime_error(std::string("size overflow: ") + label);
    return a * b;
}

size_t checked_add(size_t a, size_t b, const char* label) {
    if (b > std::numeric_limits<size_t>::max() - a)
        throw std::runtime_error(std::string("size overflow: ") + label);
    return a + b;
}

size_t next_power_of_two(size_t value) {
    if (value == 0) return 1;
    size_t result = 1;
    while (result < value) {
        if (result > std::numeric_limits<size_t>::max() / 2)
            throw std::runtime_error("FFT size overflow");
        result <<= 1U;
    }
    return result;
}

struct StreamState {
    size_t input_channel = 0;
    double main_peak_hz = 0.0;
    std::vector<double> main_taps;
    std::vector<double> level_taps;
    std::vector<double> level_sos;
};

struct DcgcStreamBank {
    size_t input_channels = 0;
    size_t streams = 0;
    size_t max_chunk = 0;
    size_t sections = 0;
    size_t overlap = 0;
    size_t nfft_size = 0;
    size_t nf = 0;
    int threads = 1;
    double sample_rate = 0.0;
    double b2 = 0.0, c2 = 0.0;
    double fratio_intercept = 0.0, fratio_slope = 0.0;
    double tau_level_ms = 0.0, w_level = 0.0;
    double v1_level = 0.0, v2_level = 0.0;
    double reference_level_db = 0.0;
    double min_level_db = 0.0, max_level_db = 0.0;
    uint64_t config_fingerprint = 0;
    uint64_t processed_samples = 0;

    std::vector<StreamState> config;
    std::vector<double> peaks;
    std::vector<Complex2> filter_spectra;
    std::vector<Complex2> input_spectra;
    std::vector<double> history;
    std::vector<double> main_block, level_block, hpaf_block;
    std::vector<double> fixed_z1, fixed_z2;
    std::vector<double> state_s1, state_s2;
    std::vector<double> x1, x2, y1, y2;
    std::vector<double> out_compact, raw_compact, used_compact;
    std::vector<double> ratio_compact, s1_compact, s2_compact;
    std::vector<uint8_t> clipped_compact;

    double* time_in = nullptr;
    double* time_out = nullptr;
    fftw_complex* spectrum_in = nullptr;
    fftw_complex* spectrum_work = nullptr;
    fftw_plan forward = nullptr;
    fftw_plan inverse = nullptr;

    ~DcgcStreamBank() { release_fftw(); }

    void release_fftw() noexcept {
        {
            std::lock_guard<std::mutex> guard(fftw_planner_mutex());
            if (forward) fftw_destroy_plan(forward);
            if (inverse) fftw_destroy_plan(inverse);
            forward = nullptr;
            inverse = nullptr;
        }
        if (time_in) fftw_free(time_in);
        if (time_out) fftw_free(time_out);
        if (spectrum_in) fftw_free(spectrum_in);
        if (spectrum_work) fftw_free(spectrum_work);
        time_in = nullptr; time_out = nullptr;
        spectrum_in = nullptr; spectrum_work = nullptr;
    }

    void initialize_fftw() {
        time_in = static_cast<double*>(fftw_malloc(sizeof(double) * nfft_size));
        time_out = static_cast<double*>(fftw_malloc(sizeof(double) * nfft_size));
        spectrum_in = static_cast<fftw_complex*>(fftw_malloc(sizeof(fftw_complex) * nf));
        spectrum_work = static_cast<fftw_complex*>(fftw_malloc(sizeof(fftw_complex) * nf));
        if (!time_in || !time_out || !spectrum_in || !spectrum_work)
            throw std::runtime_error("FFTW allocation failed");
        constexpr unsigned FFTW_ESTIMATE = 1U << 6U;
        {
            std::lock_guard<std::mutex> guard(fftw_planner_mutex());
            forward = fftw_plan_dft_r2c_1d(static_cast<int>(nfft_size), time_in,
                                           spectrum_in, FFTW_ESTIMATE);
            inverse = fftw_plan_dft_c2r_1d(static_cast<int>(nfft_size), spectrum_work,
                                           time_out, FFTW_ESTIMATE);
        }
        if (!forward || !inverse) throw std::runtime_error("FFTW plan creation failed");
    }

    void reset() {
        std::fill(history.begin(), history.end(), 0.0);
        std::fill(fixed_z1.begin(), fixed_z1.end(), 0.0);
        std::fill(fixed_z2.begin(), fixed_z2.end(), 0.0);
        std::fill(state_s1.begin(), state_s1.end(), 0.0);
        std::fill(state_s2.begin(), state_s2.end(), 0.0);
        std::fill(x1.begin(), x1.end(), 0.0);
        std::fill(x2.begin(), x2.end(), 0.0);
        std::fill(y1.begin(), y1.end(), 0.0);
        std::fill(y2.begin(), y2.end(), 0.0);
        processed_samples = 0;
    }

    size_t checkpoint_size() const {
        const std::vector<const std::vector<double>*> arrays{
            &history, &fixed_z1, &fixed_z2, &state_s1, &state_s2,
            &x1, &x2, &y1, &y2
        };
        size_t total = 8U + 4U + 4U + 6U * 8U;
        for (const auto* values : arrays) {
            total = checked_add(total, 8U, "checkpoint array length");
            total = checked_add(total, checked_mul(values->size(), sizeof(double), "checkpoint state array"), "checkpoint size");
        }
        return total;
    }

    std::vector<uint8_t> export_checkpoint() const {
        std::vector<uint8_t> output;
        output.reserve(checkpoint_size());
        output.insert(output.end(), kStateMagic.begin(), kStateMagic.end());
        append_u32(output, kStateVersion);
        append_u32(output, 0U);
        append_u64(output, config_fingerprint);
        append_u64(output, static_cast<uint64_t>(input_channels));
        append_u64(output, static_cast<uint64_t>(streams));
        append_u64(output, static_cast<uint64_t>(sections));
        append_u64(output, static_cast<uint64_t>(overlap));
        append_u64(output, processed_samples);
        const std::array<const std::vector<double>*, 9> arrays{{
            &history, &fixed_z1, &fixed_z2, &state_s1, &state_s2,
            &x1, &x2, &y1, &y2
        }};
        for (const auto* values : arrays) {
            append_u64(output, static_cast<uint64_t>(values->size()));
            for (double value : *values) append_double(output, value);
        }
        if (output.size() != checkpoint_size())
            throw std::runtime_error("internal checkpoint size calculation mismatch");
        return output;
    }

    void import_checkpoint(const uint8_t* data, size_t size) {
        if (!data) throw std::runtime_error("checkpoint pointer is null");
        if (size < 8U + 4U + 4U + 6U * 8U)
            throw std::runtime_error("checkpoint is truncated");
        StateReader reader{data, size};
        reader.require(kStateMagic.size());
        for (uint8_t expected : kStateMagic)
            if (reader.data[reader.position++] != expected) throw std::runtime_error("invalid native checkpoint magic");
        if (reader.read_u32() != kStateVersion) throw std::runtime_error("unsupported native checkpoint version");
        if (reader.read_u32() != 0U) throw std::runtime_error("unsupported native checkpoint flags");
        if (reader.read_u64() != config_fingerprint) throw std::runtime_error("checkpoint model configuration does not match this stream bank");
        if (reader.read_u64() != static_cast<uint64_t>(input_channels) ||
            reader.read_u64() != static_cast<uint64_t>(streams) ||
            reader.read_u64() != static_cast<uint64_t>(sections) ||
            reader.read_u64() != static_cast<uint64_t>(overlap))
            throw std::runtime_error("checkpoint dimensions do not match this stream bank");
        if (size != checkpoint_size())
            throw std::runtime_error("checkpoint size does not match this stream configuration");
        const uint64_t restored_samples = reader.read_u64();

        std::array<std::vector<double>*, 9> targets{{
            &history, &fixed_z1, &fixed_z2, &state_s1, &state_s2,
            &x1, &x2, &y1, &y2
        }};
        std::array<std::vector<double>, 9> restored;
        for (size_t i = 0; i < targets.size(); ++i) {
            const uint64_t count64 = reader.read_u64();
            if (count64 != static_cast<uint64_t>(targets[i]->size()))
                throw std::runtime_error("checkpoint state-array dimensions do not match");
            const size_t count = static_cast<size_t>(count64);
            restored[i].reserve(count);
            for (size_t j = 0; j < count; ++j) restored[i].push_back(reader.read_double());
        }
        if (reader.position != reader.size) throw std::runtime_error("checkpoint contains trailing data");
        for (size_t i = 0; i < targets.size(); ++i) targets[i]->swap(restored[i]);
        processed_samples = restored_samples;
    }

    void process(const double* input, size_t count, double* output) {
        if (!input || !output) throw std::runtime_error("input/output pointer is null");
        if (count == 0 || count > max_chunk)
            throw std::runtime_error("sample_count must be within (0, max_chunk_samples]");
        if (count > static_cast<size_t>(std::numeric_limits<uint64_t>::max() - processed_samples))
            throw std::runtime_error("processed sample counter would overflow uint64");
        const size_t input_values = checked_mul(count, input_channels, "input block");
        for (size_t i = 0; i < input_values; ++i)
            if (!std::isfinite(input[i])) throw std::runtime_error("input contains NaN or Inf");

        for (size_t c = 0; c < input_channels; ++c) {
            std::fill(time_in, time_in + nfft_size, 0.0);
            if (overlap != 0) {
                const double* hist = history.data() + c * overlap;
                std::copy(hist, hist + overlap, time_in);
            }
            for (size_t n = 0; n < count; ++n)
                time_in[overlap + n] = input[n * input_channels + c];
            fftw_execute_dft_r2c(forward, time_in, spectrum_in);
            for (size_t k = 0; k < nf; ++k)
                input_spectra[c * nf + k] = {spectrum_in[k][0], spectrum_in[k][1]};
        }

        const double fft_scale = 1.0 / static_cast<double>(nfft_size);
        for (size_t s = 0; s < streams; ++s) {
            const size_t channel = config[s].input_channel;
            for (size_t kind = 0; kind < 2; ++kind) {
                const size_t filter_offset = (s * 2U + kind) * nf;
                const size_t input_offset = channel * nf;
                for (size_t k = 0; k < nf; ++k) {
                    const Complex2 a = filter_spectra[filter_offset + k];
                    const Complex2 b = input_spectra[input_offset + k];
                    spectrum_work[k][0] = a.re * b.re - a.im * b.im;
                    spectrum_work[k][1] = a.re * b.im + a.im * b.re;
                }
                fftw_execute_dft_c2r(inverse, spectrum_work, time_out);
                double* target = (kind == 0 ? main_block.data() : level_block.data()) + s * count;
                for (size_t n = 0; n < count; ++n)
                    target[n] = time_out[overlap + n] * fft_scale;
            }
        }

        // Maintain the input history across arbitrary external chunk boundaries.
        for (size_t c = 0; c < input_channels; ++c) {
            if (overlap == 0) continue;
            double* hist = history.data() + c * overlap;
            if (count >= overlap) {
                const size_t start = count - overlap;
                for (size_t n = 0; n < overlap; ++n)
                    hist[n] = input[(start + n) * input_channels + c];
            } else {
                std::move(hist + count, hist + overlap, hist);
                for (size_t n = 0; n < count; ++n)
                    hist[overlap - count + n] = input[n * input_channels + c];
            }
        }

        // Fixed level-path SOS in scipy.signal.sosfilt-compatible DF-II-transposed form.
        for (size_t s = 0; s < streams; ++s) {
            const double* sos = config[s].level_sos.data();
            for (size_t n = 0; n < count; ++n) {
                double value = level_block[s * count + n];
                for (size_t section = 0; section < sections; ++section) {
                    const size_t si = s * sections + section;
                    const double* coeff = sos + section * 6U;
                    const double filtered = coeff[0] * value + fixed_z1[si];
                    fixed_z1[si] = coeff[1] * value - coeff[4] * filtered + fixed_z2[si];
                    fixed_z2[si] = coeff[2] * value - coeff[5] * filtered;
                    value = filtered;
                }
                hpaf_block[s * count + n] = value;
            }
        }

        const int control_status = kpm_dcgc_control_bank(
            main_block.data(), level_block.data(), hpaf_block.data(),
            streams, count, out_compact.data(), raw_compact.data(), used_compact.data(),
            ratio_compact.data(), s1_compact.data(), s2_compact.data(), clipped_compact.data(),
            sample_rate, peaks.data(), b2, c2, static_cast<int>(sections),
            fratio_intercept, fratio_slope, tau_level_ms, w_level,
            v1_level, v2_level, reference_level_db, min_level_db, max_level_db,
            state_s1.data(), state_s2.data(), x1.data(), x2.data(), y1.data(), y2.data(), threads);
        if (control_status != 0)
            throw std::runtime_error("dynamic control bank rejected stream state, code=" + std::to_string(control_status));

        for (size_t n = 0; n < count; ++n)
            for (size_t s = 0; s < streams; ++s)
                output[n * streams + s] = out_compact[s * count + n];
        processed_samples += static_cast<uint64_t>(count);
    }
};

std::unique_ptr<DcgcStreamBank> make_bank(const KpmDcgcStreamConfig& source) {
    if (source.input_channels == 0 || source.streams == 0 || source.max_chunk_samples == 0 ||
        source.sections == 0 || source.sections > 64 || source.threads < 1 || source.threads > 256)
        throw std::runtime_error("invalid stream dimensions or thread count");
    if (source.input_channels > 65536 || source.streams > 100000 || source.max_chunk_samples > (1U << 22U))
        throw std::runtime_error("stream dimensions exceed configured safety limits");
    if (!source.stream_channels || !source.main_peak_hz || !source.main_tap_lengths ||
        !source.level_tap_lengths || !source.main_taps || !source.level_taps || !source.level_sos)
        throw std::runtime_error("configuration contains a null pointer");
    if (!(std::isfinite(source.sample_rate) && source.sample_rate > 0.0))
        throw std::runtime_error("sample_rate must be finite and positive");
    for (double v : source.parameters)
        if (!std::isfinite(v)) throw std::runtime_error("non-finite dcGC parameter");

    auto bank = std::make_unique<DcgcStreamBank>();
    bank->input_channels = static_cast<size_t>(source.input_channels);
    bank->streams = static_cast<size_t>(source.streams);
    bank->max_chunk = static_cast<size_t>(source.max_chunk_samples);
    bank->sections = static_cast<size_t>(source.sections);
    bank->threads = source.threads;
    bank->sample_rate = source.sample_rate;
    bank->b2 = source.parameters[0];
    bank->c2 = source.parameters[1];
    bank->fratio_intercept = source.parameters[2];
    bank->fratio_slope = source.parameters[3];
    bank->tau_level_ms = source.parameters[4];
    bank->w_level = source.parameters[5];
    bank->v1_level = source.parameters[6];
    bank->v2_level = source.parameters[7];
    bank->reference_level_db = source.parameters[8];
    bank->min_level_db = source.parameters[9];
    bank->max_level_db = source.parameters[10];

    if (!(bank->b2 > 0.0 && bank->tau_level_ms > 0.0 && bank->w_level >= 0.0 && bank->w_level <= 1.0 &&
          bank->v1_level > 0.0 && bank->v2_level > 0.0 && bank->min_level_db <= bank->max_level_db))
        throw std::runtime_error("invalid dcGC parameter values");
    const double ratio_a = bank->fratio_intercept + bank->fratio_slope * bank->min_level_db;
    const double ratio_b = bank->fratio_intercept + bank->fratio_slope * bank->max_level_db;
    const double ratio_min = std::min(ratio_a, ratio_b);
    const double ratio_max = std::max(ratio_a, ratio_b);
    if (!(ratio_min > 0.0 && std::isfinite(ratio_max)))
        throw std::runtime_error("dynamic frequency ratio is invalid");

    bank->config.resize(bank->streams);
    bank->peaks.resize(bank->streams);
    size_t main_total = 0, level_total = 0, max_taps = 0;
    for (size_t s = 0; s < bank->streams; ++s) {
        const uint64_t main_len64 = source.main_tap_lengths[s];
        const uint64_t level_len64 = source.level_tap_lengths[s];
        if (main_len64 == 0 || level_len64 == 0 || main_len64 > 10000000ULL || level_len64 > 10000000ULL)
            throw std::runtime_error("invalid pGC FIR tap count");
        const size_t main_len = static_cast<size_t>(main_len64);
        const size_t level_len = static_cast<size_t>(level_len64);
        main_total = checked_add(main_total, main_len, "main tap total");
        level_total = checked_add(level_total, level_len, "level tap total");
        StreamState& item = bank->config[s];
        item.input_channel = static_cast<size_t>(source.stream_channels[s]);
        item.main_peak_hz = source.main_peak_hz[s];
        if (item.input_channel >= bank->input_channels)
            throw std::runtime_error("stream input channel index is out of range");
        if (!(std::isfinite(item.main_peak_hz) && item.main_peak_hz > 0.0 && item.main_peak_hz < bank->sample_rate * 0.5))
            throw std::runtime_error("invalid main pGC peak frequency");
        const double center_max = ratio_max * item.main_peak_hz;
        const double center_min = ratio_min * item.main_peak_hz;
        if (!(center_min > 0.0 && center_max < bank->sample_rate * 0.5))
            throw std::runtime_error("dynamic compensation center leaves the supported Nyquist range");
        item.main_taps.assign(source.main_taps + (main_total - main_len), source.main_taps + main_total);
        item.level_taps.assign(source.level_taps + (level_total - level_len), source.level_taps + level_total);
        item.level_sos.resize(bank->sections * 6U);
        std::copy(source.level_sos + s * bank->sections * 6U,
                  source.level_sos + (s + 1U) * bank->sections * 6U, item.level_sos.begin());
        for (double v : item.main_taps) if (!std::isfinite(v)) throw std::runtime_error("non-finite main pGC tap");
        for (double v : item.level_taps) if (!std::isfinite(v)) throw std::runtime_error("non-finite level pGC tap");
        for (size_t section = 0; section < bank->sections; ++section) {
            const double* coeff = item.level_sos.data() + section * 6U;
            for (size_t j = 0; j < 6; ++j) if (!std::isfinite(coeff[j])) throw std::runtime_error("non-finite level SOS coefficient");
            if (std::abs(coeff[3] - 1.0) > 1e-12) throw std::runtime_error("level SOS a0 must be normalized to 1");
        }
        max_taps = std::max(max_taps, std::max(main_len, level_len));
        bank->peaks[s] = item.main_peak_hz;
    }
    if (main_total != source.main_tap_count || level_total != source.level_tap_count)
        throw std::runtime_error("flattened FIR tap count does not match stream lengths");

    // Fingerprint every signal-model-defining value. Thread count and maximum
    // external chunk size are intentionally excluded so checkpoints can resume
    // with a different execution configuration.
    uint64_t fingerprint = kFnvOffset;
    hash_u64(fingerprint, static_cast<uint64_t>(bank->input_channels));
    hash_u64(fingerprint, static_cast<uint64_t>(bank->streams));
    hash_u64(fingerprint, static_cast<uint64_t>(bank->sections));
    hash_double(fingerprint, bank->sample_rate);
    hash_double(fingerprint, bank->b2);
    hash_double(fingerprint, bank->c2);
    hash_double(fingerprint, bank->fratio_intercept);
    hash_double(fingerprint, bank->fratio_slope);
    hash_double(fingerprint, bank->tau_level_ms);
    hash_double(fingerprint, bank->w_level);
    hash_double(fingerprint, bank->v1_level);
    hash_double(fingerprint, bank->v2_level);
    hash_double(fingerprint, bank->reference_level_db);
    hash_double(fingerprint, bank->min_level_db);
    hash_double(fingerprint, bank->max_level_db);
    for (const StreamState& item : bank->config) {
        hash_u64(fingerprint, static_cast<uint64_t>(item.input_channel));
        hash_double(fingerprint, item.main_peak_hz);
        hash_u64(fingerprint, static_cast<uint64_t>(item.main_taps.size()));
        for (double value : item.main_taps) hash_double(fingerprint, value);
        hash_u64(fingerprint, static_cast<uint64_t>(item.level_taps.size()));
        for (double value : item.level_taps) hash_double(fingerprint, value);
        hash_u64(fingerprint, static_cast<uint64_t>(item.level_sos.size()));
        for (double value : item.level_sos) hash_double(fingerprint, value);
    }
    bank->config_fingerprint = fingerprint;

    bank->overlap = max_taps - 1U;
    const size_t padded_overlap = checked_mul(bank->overlap, 2U, "FIR overlap");
    bank->nfft_size = next_power_of_two(checked_add(bank->max_chunk, padded_overlap, "FFT input size"));
    if (bank->nfft_size > (1U << 25U) || bank->nfft_size > static_cast<size_t>(std::numeric_limits<int>::max()))
        throw std::runtime_error("FFT size exceeds configured safety limit");
    bank->nf = bank->nfft_size / 2U + 1U;

    const size_t state_count = checked_mul(bank->streams, bank->sections, "SOS state count");
    bank->filter_spectra.resize(checked_mul(checked_mul(bank->streams, 2U, "filter count"), bank->nf, "filter spectra"));
    bank->input_spectra.resize(checked_mul(bank->input_channels, bank->nf, "input spectra"));
    bank->history.resize(checked_mul(bank->input_channels, bank->overlap, "FIR history"), 0.0);
    bank->fixed_z1.resize(state_count, 0.0); bank->fixed_z2.resize(state_count, 0.0);
    bank->state_s1.resize(bank->streams, 0.0); bank->state_s2.resize(bank->streams, 0.0);
    bank->x1.resize(state_count, 0.0); bank->x2.resize(state_count, 0.0);
    bank->y1.resize(state_count, 0.0); bank->y2.resize(state_count, 0.0);
    bank->initialize_fftw();

    for (size_t s = 0; s < bank->streams; ++s) {
        const std::vector<double>* taps[2] = {&bank->config[s].main_taps, &bank->config[s].level_taps};
        for (size_t kind = 0; kind < 2; ++kind) {
            std::fill(bank->time_in, bank->time_in + bank->nfft_size, 0.0);
            std::copy(taps[kind]->begin(), taps[kind]->end(), bank->time_in);
            fftw_execute_dft_r2c(bank->forward, bank->time_in, bank->spectrum_in);
            const size_t target = (s * 2U + kind) * bank->nf;
            for (size_t k = 0; k < bank->nf; ++k)
                bank->filter_spectra[target + k] = {bank->spectrum_in[k][0], bank->spectrum_in[k][1]};
        }
    }

    bank->main_block.resize(checked_mul(bank->streams, bank->max_chunk, "main block"));
    bank->level_block.resize(bank->main_block.size());
    bank->hpaf_block.resize(bank->main_block.size());
    bank->out_compact.resize(bank->main_block.size());
    bank->raw_compact.resize(bank->main_block.size());
    bank->used_compact.resize(bank->main_block.size());
    bank->ratio_compact.resize(bank->main_block.size());
    bank->s1_compact.resize(bank->main_block.size());
    bank->s2_compact.resize(bank->main_block.size());
    bank->clipped_compact.resize(bank->main_block.size());
    return bank;
}
} // namespace

extern "C" KPM_EXPORT void* kpm_dcgc_stream_create(const KpmDcgcStreamConfig* config,
                                                     char* error_buffer, size_t error_capacity) {
    try {
        if (!config) throw std::runtime_error("config pointer is null");
        auto bank = make_bank(*config);
        return bank.release();
    } catch (const std::exception& error) {
        set_error(error_buffer, error_capacity, error.what());
        return nullptr;
    } catch (...) {
        set_error(error_buffer, error_capacity, "unknown error creating dcGC stream bank");
        return nullptr;
    }
}

extern "C" KPM_EXPORT int kpm_dcgc_stream_process(void* handle, const double* input_interleaved,
                                                    size_t sample_count, double* output_interleaved,
                                                    char* error_buffer, size_t error_capacity) {
    try {
        if (!handle) throw std::runtime_error("stream handle is null");
        static_cast<DcgcStreamBank*>(handle)->process(input_interleaved, sample_count, output_interleaved);
        return 0;
    } catch (const std::exception& error) {
        set_error(error_buffer, error_capacity, error.what());
        return 1;
    } catch (...) {
        set_error(error_buffer, error_capacity, "unknown dcGC stream processing error");
        return 2;
    }
}

extern "C" KPM_EXPORT int kpm_dcgc_stream_reset(void* handle, char* error_buffer,
                                                  size_t error_capacity) {
    try {
        if (!handle) throw std::runtime_error("stream handle is null");
        static_cast<DcgcStreamBank*>(handle)->reset();
        return 0;
    } catch (const std::exception& error) {
        set_error(error_buffer, error_capacity, error.what());
        return 1;
    } catch (...) {
        set_error(error_buffer, error_capacity, "unknown dcGC stream reset error");
        return 2;
    }
}

extern "C" KPM_EXPORT int kpm_dcgc_stream_checkpoint_size(void* handle, size_t* output_size,
                                                               char* error_buffer, size_t error_capacity) {
    try {
        if (!handle || !output_size) throw std::runtime_error("stream handle or output_size pointer is null");
        *output_size = static_cast<DcgcStreamBank*>(handle)->checkpoint_size();
        return 0;
    } catch (const std::exception& error) {
        set_error(error_buffer, error_capacity, error.what());
        return 1;
    } catch (...) {
        set_error(error_buffer, error_capacity, "unknown checkpoint size error");
        return 2;
    }
}

extern "C" KPM_EXPORT int kpm_dcgc_stream_export_checkpoint(void* handle, uint8_t* output,
                                                               size_t capacity, size_t* written,
                                                               char* error_buffer, size_t error_capacity) {
    try {
        if (!handle || !output || !written) throw std::runtime_error("stream handle, output or written pointer is null");
        const auto payload = static_cast<DcgcStreamBank*>(handle)->export_checkpoint();
        if (capacity < payload.size()) throw std::runtime_error("checkpoint output buffer is too small");
        std::copy(payload.begin(), payload.end(), output);
        *written = payload.size();
        return 0;
    } catch (const std::exception& error) {
        set_error(error_buffer, error_capacity, error.what());
        return 1;
    } catch (...) {
        set_error(error_buffer, error_capacity, "unknown checkpoint export error");
        return 2;
    }
}

extern "C" KPM_EXPORT int kpm_dcgc_stream_import_checkpoint(void* handle, const uint8_t* input,
                                                               size_t input_size, char* error_buffer,
                                                               size_t error_capacity) {
    try {
        if (!handle) throw std::runtime_error("stream handle is null");
        static_cast<DcgcStreamBank*>(handle)->import_checkpoint(input, input_size);
        return 0;
    } catch (const std::exception& error) {
        set_error(error_buffer, error_capacity, error.what());
        return 1;
    } catch (...) {
        set_error(error_buffer, error_capacity, "unknown checkpoint import error");
        return 2;
    }
}

extern "C" KPM_EXPORT int kpm_dcgc_stream_get_processed_samples(void* handle, uint64_t* output,
                                                                  char* error_buffer, size_t error_capacity) {
    try {
        if (!handle || !output) throw std::runtime_error("stream handle or output pointer is null");
        *output = static_cast<DcgcStreamBank*>(handle)->processed_samples;
        return 0;
    } catch (const std::exception& error) {
        set_error(error_buffer, error_capacity, error.what());
        return 1;
    } catch (...) {
        set_error(error_buffer, error_capacity, "unknown processed-sample query error");
        return 2;
    }
}

extern "C" KPM_EXPORT void kpm_dcgc_stream_destroy(void* handle) {
    delete static_cast<DcgcStreamBank*>(handle);
}