#ifndef KPM_DCGC_STREAM_API_H
#define KPM_DCGC_STREAM_API_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct KpmDcgcStreamConfig {
    uint64_t input_channels;
    uint64_t streams;
    uint64_t max_chunk_samples;
    uint64_t sections;
    int32_t threads;
    double sample_rate;
    /* b2, c2, fratio_intercept, fratio_slope, tau_level_ms, w_level,
       v1_level, v2_level, reference_level_db, min_level_db, max_level_db */
    double parameters[11];
    const uint32_t* stream_channels;
    const double* main_peak_hz;
    const uint64_t* main_tap_lengths;
    const uint64_t* level_tap_lengths;
    const double* main_taps;
    uint64_t main_tap_count;
    const double* level_taps;
    uint64_t level_tap_count;
    const double* level_sos; /* streams x sections x [b0,b1,b2,a0,a1,a2] */
} KpmDcgcStreamConfig;

void* kpm_dcgc_stream_create(const KpmDcgcStreamConfig* config,
                             char* error_buffer, size_t error_capacity);
int kpm_dcgc_stream_process(void* handle, const double* input_interleaved,
                            size_t sample_count, double* output_interleaved,
                            char* error_buffer, size_t error_capacity);
int kpm_dcgc_stream_reset(void* handle, char* error_buffer,
                          size_t error_capacity);
int kpm_dcgc_stream_checkpoint_size(void* handle, size_t* output_size,
                                    char* error_buffer, size_t error_capacity);
int kpm_dcgc_stream_export_checkpoint(void* handle, uint8_t* output,
                                      size_t capacity, size_t* written,
                                      char* error_buffer, size_t error_capacity);
int kpm_dcgc_stream_import_checkpoint(void* handle, const uint8_t* input,
                                      size_t input_size, char* error_buffer,
                                      size_t error_capacity);
int kpm_dcgc_stream_get_processed_samples(void* handle, uint64_t* output,
                                          char* error_buffer, size_t error_capacity);
void kpm_dcgc_stream_destroy(void* handle);

#ifdef __cplusplus
}
#endif
#endif