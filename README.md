
# DAWN$^\prime$: Improved DAWN and Accelerated Implementation on ARM Cortex-M4

## Introduction
This repository aims to provide DAWN$^\prime$, an improved DAWN and accelerated implementation on ARM Cortex-M4.

--------------------
## Clone and Dependencies

```base
# Clone this repository recursively by
git clone --recursive https://github.com/JunhaoHuang/dawnprime.git
```

This repository relies on [libopencm3(@87a080c)](https://github.com/libopencm3/libopencm3/tree/87a080c94ce67643216464821c752c1c406c6414) to provide M4-related supports.

## Set-up/Installation

The makefile system requires a few host tools to be installed:

- `make`
- `python3`
- `arm-none-eabi-gcc`, `arm-none-eabi-cpp`, `arm-none-eabi-objcopy`, `arm-none-eabi-size` (Results obtained with Arm GNU Toolchain 13.2.rel1)
- `qemu-system-arm` for `PLATFORM=mps2-an386` and `qemu-run`
- `openocd` only if you want to flash and debug on real hardware

On Ubuntu/Debian, install them with the executable helper:

```bash
./install-deps-ubuntu.sh
```

If you do not need hardware flashing, omit `openocd`:

```bash
./install-deps-ubuntu.sh --no-openocd
```

Tool purpose:

- `gcc-arm-none-eabi` and `binutils-arm-none-eabi` provide the Cortex-M4 cross compiler and binary utilities used by the makefiles.
- `python3` is needed by `libopencm3/scripts/genlink.py` during linker-script and device setup.
- `qemu-system-arm` is required only for QEMU-based runs on `mps2-an386`.
- `openocd` is optional and is only needed for flashing supported STM32 boards.
- `libssl-dev` provides OpenSSL headers and libraries for the host reference KAT checker.

## Structure
- dawnprime:
	- common: common files for the algorithms
		- SHA3-256 / SHAKE256 (FIPS 202) for hashing and XOF, `randombytes` for seeds
	- crypto_kem: DAWN$\prime$ Key Encapsulation Mechanism schemes
    - DAWN_Prime_128: ref and m4 implementation of the supporting scheme
    - DAWN_Prime_256: ref and m4 implementation of the supporting scheme
	- libopencm3: third-party library for ARM Cortex-M4
	- mk: Makefiles related for building and compiling
	- dawn_prime_dfr.py: host-side decryption failure rate estimator
	- kat: fixed reference known-answer test files for both DAWN$\prime$ parameter sets
	- check_kats.py: compare host, QEMU, or captured board output against the fixed KATs
	- README.md


## Decryption Failure Rate Estimation (Table 1)

`dawn_prime_dfr.py` estimates the decryption failure rate (DFR) using groups of four coefficients and projected noise tails. It runs on the host with SageMath. The stationary examples below were verified on Ubuntu 24.04 (x86_64) with SageMath 10.10 from conda-forge.

### SageMath Environment

Follow the [SageMath conda-forge installation guide](https://doc.sagemath.org/html/en/installation/conda.html). If Conda is already available, skip the Miniforge bootstrap below. Otherwise, install Miniforge in your home directory:

```bash
curl -fL \
  "https://github.com/conda-forge/miniforge/releases/latest/download/Miniforge3-$(uname)-$(uname -m).sh" \
  -o /tmp/Miniforge3.sh
bash /tmp/Miniforge3.sh -b -p "$HOME/miniforge3"
source "$HOME/miniforge3/etc/profile.d/conda.sh"
```

Create the environment and verify that its Python can import SageMath:

```bash
conda create -n sage -c conda-forge sage -y
conda activate sage

sage --version
python -c "from sage.all import RealField; print(RealField(256))"
```

The import check should print `Real Field with 256 bits of precision`. SageMath supplies the required numerical libraries. The `multiprocess` package is optional; the script falls back to Python's standard `multiprocessing` module when it is unavailable.

With the Miniforge installation above, activate the environment in each new terminal before running the estimator:

```bash
source "$HOME/miniforge3/etc/profile.d/conda.sh"
conda activate sage
```

Use `python` from this activated environment for the commands below. The tested conda-forge SageMath 10.10 launcher does not accept the `sage -python` syntax shown in the script's introductory example.

### DAWN-prime-128 and DAWN-prime-256

Run the following commands from the repository root. For a stationary estimate with uniformly random message bits, run each parameter set separately, which will obtain result from Table 1 in the paper:

```bash
mkdir -p Out/dfr

python -u dawn_prime_dfr.py \
  --param DAWN-prime-128 \
  --message random --stationary \
  --output Out/dfr/DAWN-prime-128-random-stationary.json

python -u dawn_prime_dfr.py \
  --param DAWN-prime-256 \
  --message random --stationary \
  --output Out/dfr/DAWN-prime-256-random-stationary.json
```

`--message random` models uniformly random values for the `n/4` message bits (the default): each message block is `(0, 0, 0, 0)` or `(1, 0, 0, 0)`, each with probability `1/2`. Use `--message ones` or `--message zero` to fix all message bits to 1 or 0, respectively.

`--stationary` computes only group `r = n/4 - 1` and reports `min(1, (n/4) * p_r)`, where `p_r` is that group's failure-probability bound. This selects group 127 for DAWN-prime-128 and group 255 for DAWN-prime-256. It assumes the selected group represents the others; the script does not verify this assumption.

### Output

The final console output includes `max_group_bound`, `DFR_no_group_independence_upper`, and their base-2 logarithms. The random-message stationary runs at 256-bit precision produced the following values (Table 1):

| Parameter set | `DFR_no_group_independence_upper` | `log2` (rounded) |
| --- | --- | --- |
| `DAWN-prime-128` | `2.4153441511589535e-41` | `-134.926823` |
| `DAWN-prime-256` | `2.8672866357774726e-53` | `-174.542503` |

These values depend on the stationary assumption above. An all-group run sums the group bounds without assuming independence between groups. `--output` saves the result and settings as JSON; its parent directory must already exist.

## Manual Usage

The preferred interface is the pqm4-style output-stem target. You can build a binary directly by naming the expected output stem:

```bash
make crypto_kem_{SCHEME_NAME}_m4_test
make crypto_kem_{SCHEME_NAME}_m4_speed
make crypto_kem_{SCHEME_NAME}_m4_hashing
```

The generated files are:

```bash
elf/crypto_kem_{SCHEME_NAME}_m4_test.elf
bin/crypto_kem_{SCHEME_NAME}_m4_test.bin
```

The explicit selector form is still supported when needed:

```bash
make FAMILY=crypto_kem SCHEME={SCHEME_NAME} IMPLEMENTATION=ref APP=test -j1
```

## Usage for QEMU Emulation

Typical build/run examples:

```bash
make PLATFORM=mps2-an386 crypto_kem_{SCHEME_NAME}_m4_test qemu-run -j1
```


Notes:
- The QEMU build and run should be only used for correctness verification, e.g., test, testvectors. 
- Supported hardware platforms are `nucleo-l4r5zi` (STM32L4R5ZI) and `stm32f4discovery` (STM32F407VG); `mps2-an386` is the QEMU emulation target.
- `PLATFORM=nucleo-l4r5zi` is the default hardware build target. Pass `PLATFORM=stm32f4discovery` to build for the STM32F4DISCOVERY board.
- `-j1` means serial build mode. You can increase it, for example `-j4`, once the environment is working.

## Flashing on Real Hardware

The makefile system currently builds `.elf` and `.bin` files but does not provide a dedicated `flash` target. Use `openocd` to program the generated `.elf` file to hardware.

### Default platform: `nucleo-l4r5zi`

Build an application first:

```bash
make crypto_kem_{SCHEME_NAME}_m4_test
```

This generates:

```bash
elf/crypto_kem_{SCHEME_NAME}_m4_test.elf
bin/crypto_kem_{SCHEME_NAME}_m4_test.bin
```

Flash it with the project-local OpenOCD config:

```bash
openocd \
	-f st_nucleo_l4r5.cfg \
	-c "program elf/crypto_kem_{SCHEME_NAME}_m4_test.elf verify reset exit"
```

To receive the output, run `python3 hostside/host_unidirectional.py`.

Notes:

- `nucleo-l4r5zi` is the default `PLATFORM`, so you do not need to pass `PLATFORM=nucleo-l4r5zi`.
- This expects the board to be connected through the on-board ST-Link debugger.

### Platform: `stm32f4discovery`

Build an application for the STM32F4DISCOVERY (STM32F407VG) board:

```bash
make PLATFORM=stm32f4discovery crypto_kem_{SCHEME_NAME}_m4_test
```

This generates:

```bash
elf/crypto_kem_{SCHEME_NAME}_m4_test.elf
bin/crypto_kem_{SCHEME_NAME}_m4_test.bin
```

Flash it with OpenOCD using the ST-Link interface and the STM32F4 target config:

```bash
openocd \
	-f interface/stlink.cfg \
	-f target/stm32f4x.cfg \
	-c "program elf/crypto_kem_{SCHEME_NAME}_m4_test.elf verify reset exit"
```

These two config files ship with OpenOCD itself (no project-local `.cfg` is
needed for this board). To flash the raw `.bin` instead, give the flash base
address:

```bash
openocd \
	-f interface/stlink.cfg \
	-f target/stm32f4x.cfg \
	-c "program bin/crypto_kem_{SCHEME_NAME}_m4_test.bin 0x08000000 verify reset exit"
```

Notes:

- This expects the board to be connected through the on-board ST-Link debugger
  (the mini-USB / ST-Link port).
- If OpenOCD reports a USB permission error, install the ST-Link udev rules
  (`contrib/60-openocd.rules` from the OpenOCD distribution) or run the command
  with `sudo`.
- The STM32F4DISCOVERY's on-board ST-Link has no virtual COM port, so serial
  output (used by `host_unidirectional.py`) requires
  an external USB-to-UART adapter wired to `USART2` on `PA2` (TX) / `PA3` (RX)
  at 38400 baud.

## Known-Answer Tests (Artifact Correctness)

Fixed reference KATs are included in [kat/DAWN_Prime_128.rsp](kat/DAWN_Prime_128.rsp) and [kat/DAWN_Prime_256.rsp](kat/DAWN_Prime_256.rsp), with 100 cases per parameter set. They provide expected outputs for reproducing the artifact, including detection of regressions that change both `ref` and `m4` in the same way.

Each case records a deterministic seed, the full public and secret keys, ciphertext, encapsulated and decapsulated shared secrets, and a modified ciphertext with its expected implicit-rejection secret. [kat/manifest.json](kat/manifest.json) records the fixture SHA-256 checksums, source-file hashes, generator configuration, and RNG convention. These are artifact regression vectors generated from the C reference implementation with an OpenSSL SHA3/SHAKE backend.

### Check the Host Reference Implementation

Run from the repository root. The host checker needs Python 3, a C compiler, and OpenSSL development headers. `install-deps-ubuntu.sh` installs these dependencies along with the ARM tools; for just the host KAT check on Ubuntu/Debian:

```bash
sudo apt-get install build-essential libssl-dev python3
python3 check_kats.py
```

The checker builds and runs both reference implementations locally and compares every field in all 100 cases with the bundled files. Successful verification prints:

```text
PASS DAWN_Prime_128-ref-host: 100 fixed KATs
PASS DAWN_Prime_256-ref-host: 100 fixed KATs
```

### Check the Cortex-M4 Implementations with QEMU

With the ARM toolchain and QEMU installed, the following command builds and checks both `ref` and `m4` for both parameter sets against the same fixed KATs:

```bash
python3 check_kats.py --backend qemu
```

To select just one implementation and parameter set:

```bash
python3 check_kats.py --backend qemu --scheme DAWN_Prime_128 --implementation m4
```

The runner rebuilds each target using `PLATFORM=mps2-an386`, the `kat` app, and `ITERATIONS=100`. It saves successful program captures in `Out/kat/`. A mismatched field, failed operation, missing case, malformed output, incomplete run, or modified reference file causes a nonzero exit status. Ordinary verification reads the bundled KATs without replacing them.

### Check a Board Capture

Build the `kat` app for the target board, for example:

```bash
make PLATFORM=nucleo-l4r5zi ITERATIONS=100 crypto_kem_DAWN_Prime_128_m4_kat -j1
mkdir -p Out/kat
python3 hostside/host_unidirectional.py | tee Out/kat/DAWN_Prime_128-m4-board.log
```

Start serial capture before flashing `elf/crypto_kem_DAWN_Prime_128_m4_kat.elf` from a second terminal using the [hardware flashing instructions](#flashing-on-real-hardware). Stop capture after the final standalone `#` marker, then compare the log:

```bash
python3 check_kats.py --scheme DAWN_Prime_128 \
  --capture Out/kat/DAWN_Prime_128-m4-board.log
```

Use `DAWN_Prime_256` in the build target and checker argument to check the other parameter set. The `kat` app supplies its own deterministic test RNG on every platform. Other apps retain their existing RNG behavior.

## Building and Benchmarking Scripts

The repository provides Python helper scripts for batch builds and benchmark collection:

- `build_schemes.py`: discovers implementations for selected schemes and builds every app available in the corresponding family directory.
- `benchmark_schemes.py`: runs the benchmark apps (`speed`, `stack`, `hashing`, and optionally `polyrq_speed`, `polyr2_speed`), captures their output, and writes benchmark summaries.
- In the paper, Table 1 corresponds to `dawn_prime_dfr.py`. Table 4 to `params.h`;  Table 5 to `polyrq_speed`, Table 6 to `polyr2_speed`, Table 7 to `speed`;
- `benchmark_to_latex.py`: averages the raw logs in `Out/` and emits LaTeX commands and paper tables.
- `average.py`: quick per-file summary of keypair/encaps/decaps cycles and Keccak hash cycles.

The scripts must be run from the repository root:

```bash
cd dawnprime
```

Supported platforms are:

```text
mps2-an386
nucleo-l4r5zi
stm32f4discovery
```

Other `PLATFORM` values are rejected by the scripts.

#### Batch Builds

Build every implementation and every family app for one or more schemes. Omit scheme names or use `all` to build every discovered scheme:

```bash
python3 build_schemes.py
python3 build_schemes.py all
python3 build_schemes.py PLATFORM=nucleo-l4r5zi {SCHEME_NAME...}
python3 build_schemes.py PLATFORM=stm32f4discovery {SCHEME_NAME...}
python3 build_schemes.py PLATFORM=mps2-an386 {SCHEME_NAME...}
```

Useful build options:

```bash
python3 build_schemes.py PLATFORM=nucleo-l4r5zi {SCHEME_NAME} LTO=1 ITERATIONS=100 -j8
```

The script searches `crypto_kem`. An implementation is detected when the implementation directory contains the family entry file, for example `KEM_AlgorithmInstance.c` for KEM schemes.

#### Benchmark Runs

Run the default benchmark apps, `speed`, `stack`, and `hashing`, for all implementations of selected schemes. Omit scheme names or use `all` to benchmark every discovered scheme:

```bash
python3 benchmark_schemes.py
python3 benchmark_schemes.py all
python3 benchmark_schemes.py PLATFORM=nucleo-l4r5zi {SCHEME_NAME...} --apps speed hashing
python3 benchmark_schemes.py PLATFORM=stm32f4discovery {SCHEME_NAME...} --apps speed hashing
python3 benchmark_schemes.py PLATFORM=mps2-an386 {SCHEME_NAME...} --apps speed hashing
```

Select a subset of apps with `--apps`. The polynomial kernel apps are opt-in:

```bash
python3 benchmark_schemes.py PLATFORM=nucleo-l4r5zi {SCHEME_NAME...} --apps speed
python3 benchmark_schemes.py PLATFORM=nucleo-l4r5zi {SCHEME_NAME...} --apps speed stack hashing polyrq_speed polyr2_speed
```

Forward make variables after `PLATFORM=...` as usual:

```bash
python3 benchmark_schemes.py PLATFORM=nucleo-l4r5zi {SCHEME_NAME...} LTO=1 ITERATIONS=100 -j8
```

For `mps2-an386`, the benchmark script runs each target through QEMU:

```bash
make PLATFORM=mps2-an386 <target> qemu-run
```

For `nucleo-l4r5zi`, the script builds each target, flashes it with:

```bash
openocd -f st_nucleo_l4r5.cfg -c "program <elf> verify reset exit"
```

For `stm32f4discovery`, the script builds each target and flashes it with the
OpenOCD-provided ST-Link and STM32F4 target configs:

```bash
openocd -f interface/stlink.cfg -f target/stm32f4x.cfg -c "program <elf> verify reset exit"
```

Hardware benchmark output is captured from the serial port until the `#` completion marker is received. By default the script uses `/dev/ttyACM0` on Linux and `/dev/tty.usbserial-0001` on macOS, at 38400 baud. Override these when needed:

```bash
python3 benchmark_schemes.py PLATFORM=nucleo-l4r5zi {SCHEME_NAME...} --serial-port /dev/ttyACM1 --baud 38400
```

Benchmark outputs are written to:

```text
Out/benchmark_summary.csv
Out/benchmark_summary.md
Out/benchmark_raw/<target>.run<N>.txt
```

The CSV keeps raw metric names for post-processing. The Markdown summary is grouped by family and app. The `speed`, `polyrq_speed`, and `polyr2_speed` tables report average, median, minimum, and maximum. The `stack` table reports average only. The `hashing` table reports the cycles spent inside the Keccak primitives (SHA3-256 / SHAKE256) per operation and their share of the total operation cycles:

```text
average(<operation>_hash_cycles) / average(<operation>_cycles) * 100
```

Notes:

- Compare benchmark numbers only within the same platform. QEMU `mps2-an386` timings are useful for automation and regression checks, but they are not cycle-accurate hardware measurements.
- Hardware benchmark runs require `openocd`, a connected board, and a readable serial device (`pyserial`).
- Use `--dry-run` to inspect the generated build, flash, and run commands without executing them.
- Use `--runs N` to repeat each target and aggregate samples in the summaries.

### LaTeX Export

`benchmark_to_latex.py` averages every completed log under `Out/` (the raw logs from `benchmark_schemes.py` plus manually captured `Out/polyrq_speed_crypto_kem_<scheme>_<impl>.txt` and `Out/polyr2_speed_...txt` files) and writes `Out/benchmark_results.tex` with one `\newcommand` per measurement and the paper tables for the $R_q$ kernels, the $R_2$ kernels, the complete KEM, and the Keccak share per operation:

```bash
python3 benchmark_to_latex.py
python3 benchmark_to_latex.py --input-dir Out --output Out/benchmark_results.tex
python3 -m unittest test_benchmark_to_latex
```

## Symmetric Primitives

All implementations use Keccak-based primitives from `common/`:

```text
common/fips202.c        SHA3-256 (hashing) and SHAKE256 (XOF / seed expansion)
common/keccakf1600.S    Keccak-f[1600] permutation for ARMv7-M
common/randombytes.c    Randomness source (hardware RNG on STM32 boards, deterministic fallback on QEMU)
```

Benchmark apps (`speed`, `stack`, `hashing`, `polyr2_speed`, `polyrq_speed`) can also be run manually, for example:

```bash
make PLATFORM=mps2-an386 crypto_kem_DAWN_Prime_128_m4_speed qemu-run -j1
make PLATFORM=nucleo-l4r5zi crypto_kem_DAWN_Prime_128_m4_speed
openocd -f st_nucleo_l4r5.cfg -c "program elf/crypto_kem_DAWN_Prime_128_m4_speed.elf verify reset exit"
python3 hostside/host_unidirectional.py
```

The `hashing` app reports the cycles spent inside SHA3/SHAKE calls per operation.


## LICENSES
Different parts of this repository have different licenses. 
Each subdirectory containing implementations contains a LICENSE or COPYING file stating 
under what license that specific implementation is released. 
The files in common contain licensing information at the top of the file. 

All other code in this repository is licensed under [Apache-2.0](https://www.apache.org/licenses/LICENSE-2.0) and under the conditions of [CC0](https://creativecommons.org/publicdomain/zero/1.0/).
