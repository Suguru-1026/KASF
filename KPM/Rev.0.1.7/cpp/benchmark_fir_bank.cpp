#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdlib>
#include <iostream>
#include <iomanip>
#include <numeric>
#include <vector>
#include <array>
#ifdef _OPENMP
#include <omp.h>
#endif

static double erb(double f) { return 24.7 * (1.0 + 0.00437 * f); }
static double erb_rate(double f) { return 21.4 * std::log10(1.0 + 0.00437 * f); }
static double inv_erb_rate(double e) { return (std::pow(10.0, e/21.4)-1.0)/0.00437; }

static std::vector<double> centers(int fs) {
    const double lo=20.0, nyq=fs/2.0;
    const double hi=std::min(20000.0, nyq-erb(nyq)/2.0);
    const double elo=erb_rate(lo), ehi=erb_rate(hi);
    const int n=std::max(2, static_cast<int>(std::floor(ehi-elo))+1);
    std::vector<double> c(n);
    for(int i=0;i<n;++i) c[i]=inv_erb_rate(elo+(ehi-elo)*i/(n-1));
    return c;
}

static std::vector<double> design_fir(int fs, double fc) {
    constexpr int order=4; constexpr double tail_db=90.0;
    const double bw=1.019*erb(fc);
    const double decay=2.0*M_PI*bw/fs;
    const double n_peak=(order-1)/decay;
    const double n_tail=-std::log(std::pow(10.0,-tail_db/20.0))/decay;
    const int nmax=static_cast<int>(std::ceil(n_peak+n_tail+10));
    std::vector<double> h(nmax+1);
    for(int n=0;n<=nmax;++n) {
        const double t=static_cast<double>(n)/fs;
        h[n]=std::pow(t,order-1)*std::exp(-decay*n)*std::cos(2.0*M_PI*fc*n/fs);
    }
    // Normalize at the requested center frequency using the complex response.
    double re=0.0, im=0.0;
    for(size_t n=0;n<h.size();++n) {
        const double a=2.0*M_PI*fc*n/fs;
        re += h[n]*std::cos(a); im -= h[n]*std::sin(a);
    }
    const double gain=std::hypot(re,im);
    for(double &v:h) v/=gain;
    return h;
}

static double run_bank(const std::vector<double>& x,
                       const std::vector<std::vector<double>>& filters,
                       bool parallel) {
    std::vector<double> sums(filters.size(),0.0);
    const long long bands=static_cast<long long>(filters.size());
    #pragma omp parallel for if(parallel) schedule(static)
    for(long long b=0;b<bands;++b) {
        const auto &h=filters[static_cast<size_t>(b)];
        std::vector<double> y(x.size());
        for(size_t n=0;n<x.size();++n) {
            double acc=0.0;
            const size_t lim=std::min(n,h.size()-1);
            #pragma omp simd reduction(+:acc)
            for(size_t k=0;k<=lim;++k) acc += h[k]*x[n-k];
            y[n]=acc;
        }
        double sum=0.0;
        for(double v:y) sum += std::abs(v);
        sums[static_cast<size_t>(b)]=sum;
    }
    return std::accumulate(sums.begin(),sums.end(),0.0);
}

int main(int argc,char**argv) {
    std::cout << std::setprecision(12);
    const int fs=48000; const int count=fs/4; const int repeats=9;
    std::vector<double> x(count);
    for(int i=0;i<count;++i) {
        const double t=static_cast<double>(i)/fs;
        x[i]=std::sin(2*M_PI*440*t)+0.2*std::sin(2*M_PI*997*t)+0.05*std::cos(2*M_PI*12000*t);
    }
    auto cs=centers(fs);
    std::vector<std::vector<double>> filters; filters.reserve(cs.size());
    for(double fc:cs) filters.push_back(design_fir(fs,fc));
    std::cout << "bands=" << filters.size() << " samples=" << count << " taps_total=";
    size_t taps=0; for(const auto& h:filters)taps+=h.size(); std::cout<<taps<<"\n";
    for(bool parallel:{false,true}) {
        (void)run_bank(x,filters,parallel); // warm-up, excluded from timing
        std::vector<double> times; times.reserve(repeats);
        double checksum=0.0;
        for(int r=0;r<repeats;++r) {
            auto t0=std::chrono::steady_clock::now();
            checksum=run_bank(x,filters,parallel);
            auto t1=std::chrono::steady_clock::now();
            times.push_back(std::chrono::duration<double>(t1-t0).count());
        }
        std::sort(times.begin(),times.end());
        const double median=times[times.size()/2];
        std::cout << (parallel?"cpp_openmp":"cpp_single") << "_median_seconds=" << median
                  << " min=" << times.front() << " max=" << times.back()
                  << " checksum=" << checksum << "\n";
    }
}
