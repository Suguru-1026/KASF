#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <limits>

#if defined(_WIN32)
#define KPM_EXPORT __declspec(dllexport)
#else
#define KPM_EXPORT __attribute__((visibility("default")))
#endif

namespace {

int validate_bank_arguments(
    const double* main_pgc, const double* level_pgc, const double* level_hpaf,
    std::size_t streams, std::size_t n,
    double* output, double* raw_db, double* used_db,
    double* frequency_ratio, double* s1_track, double* s2_track,
    std::uint8_t* clipped, double sample_rate, const double* main_peak_hz,
    double b2, double c2, int sections,
    double fratio_intercept, double fratio_slope,
    double tau_level_ms, double w_level, double v1_level, double v2_level,
    double reference_level_db, double min_level_db, double max_level_db,
    double* state_s1, double* state_s2,
    double* x1, double* x2, double* y1, double* y2,
    int threads) {
    if (!main_pgc || !level_pgc || !level_hpaf || !main_peak_hz ||
        !output || !raw_db || !used_db || !frequency_ratio ||
        !s1_track || !s2_track || !clipped || !state_s1 || !state_s2 ||
        !x1 || !x2 || !y1 || !y2 || streams == 0 || n == 0 ||
        sections < 1 || sections > 64 || threads < 1) {
        return 1;
    }
    if (!(std::isfinite(sample_rate) && sample_rate > 0.0) ||
        !(std::isfinite(b2) && b2 > 0.0) || !std::isfinite(c2) ||
        !(std::isfinite(fratio_intercept)) || !std::isfinite(fratio_slope) ||
        !(std::isfinite(tau_level_ms) && tau_level_ms > 0.0) ||
        !(std::isfinite(w_level) && w_level >= 0.0 && w_level <= 1.0) ||
        !(std::isfinite(v1_level) && v1_level > 0.0) ||
        !(std::isfinite(v2_level) && v2_level > 0.0) ||
        !std::isfinite(reference_level_db) ||
        !std::isfinite(min_level_db) || !std::isfinite(max_level_db) ||
        min_level_db > max_level_db) {
        return 1;
    }

    const double p1 = 1.7818 * (1.0 - 0.0791 * b2) *
                      (1.0 - 0.1655 * std::abs(c2));
    const double p2 = 0.5689 * (1.0 - 0.1620 * b2) *
                      (1.0 - 0.0857 * std::abs(c2));
    if (!(p1 > 0.0 && p2 > 0.0)) return 1;

    const double ratio_a = fratio_intercept + fratio_slope * min_level_db;
    const double ratio_b = fratio_intercept + fratio_slope * max_level_db;
    const double ratio_min = std::min(ratio_a, ratio_b);
    const double ratio_max = std::max(ratio_a, ratio_b);
    if (!(ratio_min > 0.0 && std::isfinite(ratio_max))) return 2;

    for (std::size_t stream = 0; stream < streams; ++stream) {
        const double peak = main_peak_hz[stream];
        if (!(std::isfinite(peak) && peak > 0.0 && peak < sample_rate * 0.5)) {
            return 2;
        }
        const double center_min = ratio_min * peak;
        const double center_max = ratio_max * peak;
        if (!(center_min > 0.0 && center_max < sample_rate * 0.5 &&
              std::isfinite(center_max))) {
            return 2;
        }
    }
    if (streams > static_cast<std::size_t>(
            std::numeric_limits<std::int64_t>::max())) return 1;
    if (n > std::numeric_limits<std::size_t>::max() / streams) return 1;
    if (static_cast<std::size_t>(sections) >
        std::numeric_limits<std::size_t>::max() / streams) return 1;
    return 0;
}

}  // namespace

extern "C" KPM_EXPORT int kpm_dcgc_control_bank(
    const double* main_pgc, const double* level_pgc, const double* level_hpaf,
    std::size_t streams, std::size_t n,
    double* output, double* raw_db, double* used_db,
    double* frequency_ratio, double* s1_track, double* s2_track,
    std::uint8_t* clipped, double sample_rate, const double* main_peak_hz,
    double b2, double c2, int sections,
    double fratio_intercept, double fratio_slope,
    double tau_level_ms, double w_level, double v1_level, double v2_level,
    double reference_level_db, double min_level_db, double max_level_db,
    double* state_s1, double* state_s2,
    double* x1, double* x2, double* y1, double* y2,
    int threads) {
    const int validation = validate_bank_arguments(
        main_pgc, level_pgc, level_hpaf, streams, n,
        output, raw_db, used_db, frequency_ratio, s1_track, s2_track,
        clipped, sample_rate, main_peak_hz, b2, c2, sections,
        fratio_intercept, fratio_slope, tau_level_ms, w_level,
        v1_level, v2_level, reference_level_db, min_level_db,
        max_level_db, state_s1, state_s2, x1, x2, y1, y2, threads);
    if (validation != 0) return validation;

    const double decay = std::exp(-std::log(2.0) /
                                  (tau_level_ms * 1e-3 * sample_rate));
    const double a_reference = std::pow(10.0, reference_level_db / 20.0);
    constexpr double pi = 3.141592653589793238462643383279502884;
    constexpr double p0 = 2.0;
    constexpr double p4 = 1.0724;
    const double p1 = 1.7818 * (1.0 - 0.0791 * b2) *
                      (1.0 - 0.1655 * std::abs(c2));
    const double p2 = 0.5689 * (1.0 - 0.1620 * b2) *
                      (1.0 - 0.0857 * std::abs(c2));
    double radius_erb_scale[64]{};
    double delta_erb_scale[64]{};
    for (int section = 0; section < sections; ++section) {
        const double factor = static_cast<double>(section);
        radius_erb_scale[section] =
            p1 * std::pow(p0 / p4, factor) * 2.0 * pi * b2 / sample_rate;
        delta_erb_scale[section] =
            std::pow(p0 * p4, factor) * p2 * c2 * b2;
    }
    const double angular_scale = 2.0 * pi / sample_rate;

#if defined(_OPENMP)
#pragma omp parallel for schedule(static) num_threads(threads)
#endif
    for (std::int64_t stream_i = 0;
         stream_i < static_cast<std::int64_t>(streams); ++stream_i) {
        const std::size_t stream = static_cast<std::size_t>(stream_i);
        const std::size_t offset = stream * n;
        const std::size_t history_offset = stream *
                                           static_cast<std::size_t>(sections);
        const double main_peak = main_peak_hz[stream];
        double s1 = state_s1[stream];
        double s2 = state_s2[stream];

        for (std::size_t i = 0; i < n; ++i) {
            const std::size_t index = offset + i;
            s1 = std::max(s1 * decay, std::max(level_pgc[index], 0.0));
            s2 = std::max(s2 * decay, std::max(level_hpaf[index], 0.0));
            const double mix =
                w_level * a_reference * std::pow(s1 / a_reference, v1_level) +
                (1.0 - w_level) * a_reference *
                    std::pow(s2 / a_reference, v2_level);
            const double raw = 20.0 * std::log10(std::max(mix, 1e-15));
            const double used = std::min(max_level_db,
                                         std::max(min_level_db, raw));
            const double ratio = fratio_intercept + fratio_slope * used;
            const double center = ratio * main_peak;
            const double erb = 24.7 * (1.0 + 0.00437 * center);

            double value = main_pgc[index];
            for (int section = 0; section < sections; ++section) {
                const double radius = std::exp(-radius_erb_scale[section] * erb);
                const double delta_fr = delta_erb_scale[section] * erb;
                const double upper = center + delta_fr;
                const double lower = center - delta_fr;
                const double phi = upper >= 0.0 ? angular_scale * upper : 0.0;
                const double varphi = lower >= 0.0 ? angular_scale * lower : 0.0;
                const double radius2 = radius * radius;
                const double b1c = -2.0 * radius * std::cos(varphi);
                const double b2c = radius2;
                const double a1c = -2.0 * radius * std::cos(phi);
                const double a2c = radius2;
                const std::size_t h = history_offset +
                                      static_cast<std::size_t>(section);
                const double out = value + b1c * x1[h] + b2c * x2[h] -
                                   a1c * y1[h] - a2c * y2[h];
                x2[h] = x1[h];
                x1[h] = value;
                y2[h] = y1[h];
                y1[h] = out;
                value = out;
            }

            output[index] = value;
            raw_db[index] = raw;
            used_db[index] = used;
            frequency_ratio[index] = ratio;
            s1_track[index] = s1;
            s2_track[index] = s2;
            clipped[index] = static_cast<std::uint8_t>(used != raw);
        }
        state_s1[stream] = s1;
        state_s2[stream] = s2;
    }
    return 0;
}

// Backward-compatible one-stream entry point retained for Rev.0.1.4 tests.
extern "C" KPM_EXPORT int kpm_dcgc_control(
    const double* main_pgc, const double* level_pgc, const double* level_hpaf,
    std::size_t n, double* output, double* raw_db, double* used_db,
    double* frequency_ratio, double* s1_track, double* s2_track,
    std::uint8_t* clipped, double sample_rate, double main_peak_hz,
    double b2, double c2, int sections, double fratio_intercept,
    double fratio_slope, double tau_level_ms, double w_level,
    double v1_level, double v2_level, double reference_level_db,
    double min_level_db, double max_level_db, double* state_s1,
    double* state_s2, double* x1, double* x2, double* y1, double* y2) {
    return kpm_dcgc_control_bank(
        main_pgc, level_pgc, level_hpaf, 1, n,
        output, raw_db, used_db, frequency_ratio, s1_track, s2_track,
        clipped, sample_rate, &main_peak_hz, b2, c2, sections,
        fratio_intercept, fratio_slope, tau_level_ms, w_level,
        v1_level, v2_level, reference_level_db, min_level_db,
        max_level_db, state_s1, state_s2, x1, x2, y1, y2, 1);
}
