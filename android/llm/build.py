#!/usr/bin/env python3
"""Builds the optional on-device model library (llama.cpp + vtllm.cpp) for each phone CPU.

    python3 android/llm/build.py --out android/app/build/llm-libs

llama.cpp comes from LLAMA_CPP_DIR if set, else is downloaded once, pinned to LLAMA_COMMIT.
arm64 phones get two builds: one for any 64-bit ARM phone, and a faster one for the CPUs
most phones since about 2018 have (dot product instructions). The app picks at runtime.
"""

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

LLAMA_COMMIT = "f5e6915c28f10330885fcb9243a93ae98d3115ab"
HERE = Path(__file__).resolve().parent

# (abi, library name, extra CMake settings)
VARIANTS = [
    ("arm64-v8a", "vtllm", ["-DGGML_CPU_ARM_ARCH=armv8-a"]),
    ("arm64-v8a", "vtllm_fast", ["-DGGML_CPU_ARM_ARCH=armv8.2-a+dotprod+fp16"]),
    # x86_64 is for the emulator: no AVX, so it runs on any x86_64 CPU
    ("x86_64", "vtllm", ["-DGGML_AVX=OFF", "-DGGML_AVX2=OFF", "-DGGML_FMA=OFF", "-DGGML_F16C=OFF",
                         "-DGGML_BMI2=OFF", "-DGGML_AVX512=OFF", "-DGGML_SSE42=ON"]),
]


def ndk_dir():
    for key in ("ANDROID_NDK_HOME", "ANDROID_NDK_ROOT", "ANDROID_NDK_LATEST_HOME"):
        if os.environ.get(key) and Path(os.environ[key]).is_dir():
            return Path(os.environ[key])
    for key in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        sdk = os.environ.get(key)
        if sdk and (Path(sdk) / "ndk").is_dir():
            found = sorted((Path(sdk) / "ndk").iterdir(), key=lambda p: [int(x) if x.isdigit() else 0 for x in p.name.split(".")])
            if found:
                return found[-1]
    props = HERE.parent / "local.properties"
    if props.exists():
        for line in props.read_text().splitlines():
            if line.startswith("sdk.dir="):
                found = sorted((Path(line[8:]) / "ndk").glob("*"))
                if found:
                    return found[-1]
    sys.exit("No Android NDK found: set ANDROID_NDK_HOME")


def llama_dir():
    if os.environ.get("LLAMA_CPP_DIR"):
        return Path(os.environ["LLAMA_CPP_DIR"])
    cache = HERE / ".cache" / f"llama.cpp-{LLAMA_COMMIT}"
    if (cache / "CMakeLists.txt").exists():
        return cache
    url = f"https://github.com/ggml-org/llama.cpp/archive/{LLAMA_COMMIT}.tar.gz"
    print(f"Downloading llama.cpp {LLAMA_COMMIT[:10]}", flush=True)
    cache.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        tgz = Path(tmp) / "llama.tgz"
        urllib.request.urlretrieve(url, tgz)
        with tarfile.open(tgz) as t:
            t.extractall(tmp, filter="data")
        shutil.move(str(Path(tmp) / f"llama.cpp-{LLAMA_COMMIT}"), cache)
    return cache


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--abi", action="append", help="only these ABIs")
    a = ap.parse_args()
    out = Path(a.out)
    # nothing changed since the last build (CI keeps the output between runs): done
    h = hashlib.sha256(LLAMA_COMMIT.encode())
    for f in ("vtllm.cpp", "CMakeLists.txt", "build.py"):
        h.update((HERE / f).read_bytes())
    stamp = out / "built-from"
    if not a.abi and stamp.exists() and stamp.read_text() == h.hexdigest():
        print("The model runner is up to date", flush=True)
        return
    ndk = ndk_dir()
    src = llama_dir()
    gen = ["-G", "Ninja"] if shutil.which("ninja") else []
    for abi, name, extra in VARIANTS:
        if a.abi and abi not in a.abi:
            continue
        work = HERE.parent / "app" / "build" / "llm" / f"{abi}-{name}"
        cmd = ["cmake", "-S", str(HERE), "-B", str(work), *gen,
               f"-DCMAKE_TOOLCHAIN_FILE={ndk}/build/cmake/android.toolchain.cmake",
               f"-DANDROID_ABI={abi}", "-DANDROID_PLATFORM=android-26", "-DANDROID_STL=c++_static",
               "-DCMAKE_BUILD_TYPE=Release", f"-DLLAMA_DIR={src}", f"-DVTLLM_NAME={name}", *extra]
        print(f"Building {name} for {abi}", flush=True)
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)
        subprocess.run(["cmake", "--build", str(work), "--target", "vtllm", "-j", str(os.cpu_count() or 2)],
                       check=True, stdout=subprocess.DEVNULL)
        dest = out / abi
        dest.mkdir(parents=True, exist_ok=True)
        lib = work / f"lib{name}.so"
        shutil.copy2(lib, dest / lib.name)
        print(f"  {dest / lib.name}: {lib.stat().st_size / 1e6:.1f} MB", flush=True)
    if not a.abi:
        stamp.write_text(h.hexdigest())


if __name__ == "__main__":
    main()
