from __future__ import annotations
import ctypes as ct
import math
from pathlib import Path
import subprocess
import time
import numpy as np
from scipy import signal
from kpm.dcgc import DCGCChannel, asymmetric_compensation_sos

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "cpp" / "libkpm_dcgc_control.so"
SRC = ROOT / "cpp" / "dcgc_control.cpp"
subprocess.run(["g++", "-O3", "-march=native", "-std=c++17", "-fPIC", "-shared", str(SRC), "-o", str(LIB)], check=True)
lib = ct.CDLL(str(LIB)); fn = lib.kpm_dcgc_control
P = ct.POINTER(ct.c_double); U8 = ct.POINTER(ct.c_uint8)
fn.argtypes = [P,P,P,ct.c_size_t,P,P,P,P,P,P,U8,
    ct.c_double,ct.c_double,ct.c_double,ct.c_double,ct.c_int,
    ct.c_double,ct.c_double,ct.c_double,ct.c_double,ct.c_double,ct.c_double,
    ct.c_double,ct.c_double,ct.c_double,P,P,P,P,P,P]
fn.restype = ct.c_int
def ptr(a): return a.ctypes.data_as(P)

def prepare(fs, f0, x):
    model = DCGCChannel(fs, f0)
    main, _ = signal.lfilter(model.main_pgc_taps, [1.0], x, zi=np.zeros(len(model.main_pgc_taps)-1))
    lev, _ = signal.lfilter(model.level_pgc_taps, [1.0], x, zi=np.zeros(len(model.level_pgc_taps)-1))
    lev2, _ = signal.sosfilt(model.level_hpaf_sos, lev, zi=np.zeros((model.params.compensation_sections,2)))
    return model, *(np.ascontiguousarray(a) for a in (main,lev,lev2))

def python_control(model, main, lev, lev2):
    p=model.params; n=len(main); fs=model.sample_rate
    out=np.empty(n); raw_a=np.empty(n); used_a=np.empty(n); ratio_a=np.empty(n)
    s1a=np.empty(n); s2a=np.empty(n); clipped=np.zeros(n,dtype=bool)
    s1=s2=0.0; decay=math.exp(-math.log(2)/(p.tau_level_ms*1e-3*fs)); ar=10**(p.reference_level_db/20)
    x1=np.zeros(p.compensation_sections); x2=x1.copy(); y1=x1.copy(); y2=x1.copy()
    for i in range(n):
        s1=max(s1*decay,max(float(lev[i]),0.0)); s2=max(s2*decay,max(float(lev2[i]),0.0))
        mix=p.w_level*ar*(s1/ar)**p.v1_level+(1-p.w_level)*ar*(s2/ar)**p.v2_level
        raw=20*math.log10(max(mix,1e-15)); used=min(p.max_control_level_db,max(p.min_control_level_db,raw))
        ratio=p.fratio_intercept+p.fratio_slope_per_db*used; center=ratio*model.main_peak_hz
        sos=asymmetric_compensation_sos(fs,center,p.b2,p.c2,p.compensation_sections)
        value=float(main[i])
        for j in range(p.compensation_sections):
            _,b1,b2,_,a1,a2=sos[j]
            v=value+b1*x1[j]+b2*x2[j]-a1*y1[j]-a2*y2[j]
            x2[j]=x1[j];x1[j]=value;y2[j]=y1[j];y1[j]=v;value=v
        out[i]=value;raw_a[i]=raw;used_a[i]=used;ratio_a[i]=ratio;s1a[i]=s1;s2a[i]=s2;clipped[i]=used!=raw
    return out,raw_a,used_a,ratio_a,s1a,s2a,clipped

def cpp_control(model, main, lev, lev2, state=None, hist=None):
    p=model.params;n=len(main); outs=[np.empty(n) for _ in range(6)]; clipped=np.empty(n,dtype=np.uint8)
    if state is None: state=np.zeros(2)
    if hist is None: hist=[np.zeros(p.compensation_sections) for _ in range(4)]
    rc=fn(ptr(main),ptr(lev),ptr(lev2),n,*[ptr(a) for a in outs],clipped.ctypes.data_as(U8),
        model.sample_rate,model.main_peak_hz,p.b2,p.c2,p.compensation_sections,
        p.fratio_intercept,p.fratio_slope_per_db,p.tau_level_ms,p.w_level,p.v1_level,p.v2_level,
        p.reference_level_db,p.min_control_level_db,p.max_control_level_db,
        ptr(state[:1]),ptr(state[1:]),*[ptr(a) for a in hist])
    if rc: raise RuntimeError(f"C++ dcGC control failed: {rc}")
    return (*outs,clipped.astype(bool))

rng=np.random.default_rng(20261203); fs=48000; f0=1000.0
for seconds in (0.1,1.0):
    n=int(fs*seconds); t=np.arange(n)/fs
    x=np.ascontiguousarray((10**(45/20)*np.sqrt(2)*np.sin(2*np.pi*997*t)+rng.normal(0,0.02,n)).astype(np.float64))
    model,main,lev,lev2=prepare(fs,f0,x); py=python_control(model,main,lev,lev2); cpp=cpp_control(model,main,lev,lev2)
    reference=DCGCChannel(fs,f0).process(x)
    np.testing.assert_allclose(cpp[0], reference["output"], rtol=1e-10, atol=5e-11)
    np.testing.assert_allclose(cpp[1], reference["control_level_raw_db_spl"], rtol=1e-13, atol=5e-13)
    # Stateful chunk processing: reuse controller and compensation histories across calls.
    state=np.zeros(2); hist=[np.zeros(model.params.compensation_sections) for _ in range(4)]
    chunked=[[] for _ in range(7)]
    for start in range(0,n,997):
        stop=min(n,start+997)
        part=cpp_control(model,main[start:stop],lev[start:stop],lev2[start:stop],state,hist)
        for j,a in enumerate(part): chunked[j].append(a)
    chunked=[np.concatenate(parts) for parts in chunked]
    for j,(whole,parts) in enumerate(zip(cpp,chunked)):
        if whole.dtype==bool: np.testing.assert_array_equal(parts,whole)
        else: np.testing.assert_allclose(parts,whole,rtol=1e-12,atol=1e-10)
    print(f"\n[{seconds:.1f}s parity]")
    print("full_DCgcChannel_output=PASS; stateful_997_sample_chunks=PASS")
    for label,a,b in zip(("output","raw_db","used_db","ratio","s1","s2","clipped"),py,cpp):
        if a.dtype==bool: print(label,"exact=",bool(np.array_equal(a,b)))
        else: print(label,"max_abs=",float(np.max(np.abs(a-b))),"rmse=",float(np.sqrt(np.mean((a-b)**2))))
    cpp_control(model,main,lev,lev2); ctimes=[]; ptimes=[]
    for _ in range(7):
        st=time.perf_counter();cpp_control(model,main,lev,lev2);ctimes.append(time.perf_counter()-st)
    for _ in range(3):
        st=time.perf_counter();python_control(model,main,lev,lev2);ptimes.append(time.perf_counter()-st)
    cm=float(np.median(ctimes)); pm=float(np.median(ptimes))
    print("python_control_median_s=",pm,"cpp_control_median_s=",cm,"speedup=",pm/cm)
LIB.unlink(missing_ok=True)
