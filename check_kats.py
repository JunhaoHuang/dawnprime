#!/usr/bin/env python3
"""Compare DAWN' executions with the fixed artifact KATs in kat/.

Examples:
    python3 check_kats.py
    python3 check_kats.py --backend qemu
    python3 check_kats.py --scheme DAWN_Prime_128 --capture Out/kat-board.log
    python3 check_kats.py --generate Out/kat-candidate
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
CASES = 100
START = "=========================="
FIELDS = ("seed", "pk", "sk", "ct", "ss", "ss_dec", "ct_reject", "ss_reject")
SCHEMES = {
    "DAWN_Prime_128": dict(pk=615, sk=1303, ct=461, ss=16),
    "DAWN_Prime_256": dict(pk=1229, sk=2605, ct=1024, ss=32),
}


def header(scheme: str) -> str:
    return f"# {scheme} KAT v1"


def parse_rsp(text: str, scheme: str) -> list[dict[str, bytes]]:
    """Require all 100 complete, ordered records and validate their structure."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines or lines[0] != header(scheme):
        raise ValueError(f"missing or incorrect KAT header for {scheme}")
    if len(lines) != 1 + CASES * (1 + len(FIELDS)):
        raise ValueError(f"expected {CASES} complete KAT records, got {len(lines) - 1} data lines")
    sizes = SCHEMES[scheme]
    lengths = dict(sizes, seed=64, ss_dec=sizes["ss"],
                   ct_reject=sizes["ct"], ss_reject=sizes["ss"])
    records = []
    for count in range(CASES):
        offset = 1 + count * (1 + len(FIELDS))
        if lines[offset] != f"count = {count}":
            raise ValueError(f"missing, duplicate, or out-of-order count {count}")
        record = {}
        for index, field in enumerate(FIELDS, 1):
            prefix = f"{field} = "
            line = lines[offset + index]
            if not line.startswith(prefix):
                raise ValueError(f"count {count}: expected field {field}")
            value = line[len(prefix):]
            if len(value) != 2 * lengths[field] or not re.fullmatch(r"[0-9a-fA-F]+", value):
                raise ValueError(f"count {count}: invalid {field} length or hexadecimal data")
            record[field] = bytes.fromhex(value)
        if record["seed"] != count.to_bytes(4, "little") + bytes(range(4, 64)):
            raise ValueError(f"count {count}: incorrect deterministic seed")
        if record["ss_dec"] != record["ss"]:
            raise ValueError(f"count {count}: valid ciphertext decapsulation mismatch")
        ct_reject = bytes([record["ct"][0] ^ 1]) + record["ct"][1:]
        if record["ct_reject"] != ct_reject:
            raise ValueError(f"count {count}: incorrect modified ciphertext")
        z = record["sk"][-sizes["ss"]:]
        rejected = hashlib.sha3_256(z + ct_reject).digest()[:sizes["ss"]]
        if record["ss_reject"] != rejected:
            raise ValueError(f"count {count}: implicit rejection mismatch")
        records.append(record)
    return records


def parse_capture(text: str, scheme: str) -> list[dict[str, bytes]]:
    """Accept a single completed UART/host run; a partial run must fail."""
    lines = text.splitlines()
    if lines.count(START) != 1 or lines.count("#") != 1:
        raise ValueError("expected one KAT start marker and one completion marker (#)")
    start, end = lines.index(START), lines.index("#")
    if end <= start or any(line.strip() for line in lines[end + 1:]):
        raise ValueError("invalid KAT completion marker or trailing output")
    return parse_rsp("\n".join(lines[start + 1:end]), scheme)


def render_rsp(records: list[dict[str, bytes]], scheme: str) -> str:
    lines = [header(scheme), ""]
    for count, record in enumerate(records):
        lines.append(f"count = {count}")
        lines.extend(f"{field} = {record[field].hex().upper()}" for field in FIELDS)
        lines.append("")
    return "\n".join(lines) + "\n"


def compare_records(expected: list[dict[str, bytes]], actual: list[dict[str, bytes]]) -> None:
    if len(actual) != len(expected):
        raise ValueError(f"record count mismatch: expected {len(expected)}, got {len(actual)}")
    for count, (left, right) in enumerate(zip(expected, actual)):
        for field in FIELDS:
            if left[field] != right[field]:
                raise ValueError(f"count {count}: {field} differs from the fixed reference KAT")


def load_reference(directory: Path, scheme: str) -> list[dict[str, bytes]]:
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("format_version") != 1 or manifest.get("cases") != CASES:
        raise ValueError("unsupported KAT manifest format or case count")
    name = f"{scheme}.rsp"
    data = (directory / name).read_bytes()
    if hashlib.sha256(data).hexdigest() != manifest.get("files", {}).get(name):
        raise ValueError(f"reference checksum mismatch: {name}")
    return parse_rsp(data.decode("ascii"), scheme)


def run(command: list[str], timeout: float) -> str:
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True,
                            encoding="utf-8", timeout=timeout)
    if result.returncode:
        raise RuntimeError(f"command failed ({result.returncode}): {shlex.join(command)}\n"
                           f"{result.stdout[-4000:]}{result.stderr[-4000:]}")
    if result.stderr.strip():
        print(result.stderr.rstrip(), file=sys.stderr)
    return result.stdout


def host_capture(scheme: str, args: argparse.Namespace, directory: Path) -> str:
    implementation = ROOT / "crypto_kem" / scheme / "ref"
    executable = directory / scheme
    command = [*shlex.split(args.cc), *shlex.split(args.cflags), "-std=c99",
               "-Wall", "-Wextra", f"-DITERATIONS={CASES}",
               f"-I{ROOT / 'common'}", f"-I{implementation}",
               str(ROOT / "crypto_kem/kat.c"), str(ROOT / "hostside/kat_host.c"),
               *(str(path) for path in sorted(implementation.glob("*.c"))),
               "-lcrypto", "-o", str(executable)]
    run(command, args.timeout)
    return run([str(executable)], args.timeout)


def qemu_capture(scheme: str, implementation: str, args: argparse.Namespace) -> str:
    target = f"crypto_kem_{scheme}_{implementation}_kat"
    # Rebuild even when only headers or the selected toolchain changed.
    run(["make", "-B", "PLATFORM=mps2-an386", f"ITERATIONS={CASES}",
         f"CROSS_PREFIX={args.cross_prefix}", target, "-j1"], args.timeout)
    return run([args.qemu, "-M", "mps2-an386", "-nographic", "-semihosting",
                "-kernel", str(ROOT / "elf" / f"{target}.elf")], args.timeout)


def write_candidates(directory: Path, candidates: dict[str, str], args: argparse.Namespace) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for name, text in candidates.items():
        with (directory / name).open("x", encoding="ascii", newline="\n") as handle:
            handle.write(text)
    sources = [ROOT / "crypto_kem/kat.c", ROOT / "hostside/kat_host.c"]
    for scheme in SCHEMES:
        sources.extend(sorted((ROOT / "crypto_kem" / scheme / "ref").glob("*.[ch]")))
    sources.extend(ROOT / "common" / name for name in ("fips202.h", "hal.h", "randombytes.h"))
    manifest = {
        "format_version": 1,
        "cases": CASES,
        "seed": "LE32(count) || bytes 0x04 through 0x3f (64 bytes total)",
        "randombytes": "SHAKE256(seed || LE64(call_index), requested_length); reset call_index to 0 for each record",
        "rejection": "ct_reject = ct with bit 0 of byte 0 flipped; ss_reject = SHA3-256(z || ct_reject)[:ss_bytes]",
        "generator": {
            "implementation": "ref",
            "hash_backend": "OpenSSL EVP SHA3-256 and SHAKE256",
            "compiler": run([*shlex.split(args.cc), "--version"], args.timeout).splitlines()[0],
            "cflags": args.cflags,
        },
        "source_sha256": {str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
                          for path in sources},
        "files": {name: hashlib.sha256(text.encode("ascii")).hexdigest()
                  for name, text in candidates.items()},
    }
    with (directory / "manifest.json").open("x", encoding="utf-8") as handle:
        json.dump(manifest, handle, indent=2, sort_keys=True)
        handle.write("\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--scheme", action="append", choices=SCHEMES,
                        help="Select one scheme; repeat to select more. Default: both.")
    parser.add_argument("--backend", choices=("host", "qemu"), default="host")
    parser.add_argument("--implementation", choices=("ref", "m4", "both"),
                        help="Default: ref for host, both for QEMU.")
    parser.add_argument("--capture", type=Path, help="Check a saved kat app UART log; requires one --scheme.")
    parser.add_argument("--generate", type=Path, metavar="DIRECTORY",
                        help="Generate candidate reference files in a new directory (host/ref only).")
    parser.add_argument("--reference-dir", type=Path, default=ROOT / "kat")
    parser.add_argument("--log-dir", type=Path, default=ROOT / "Out/kat")
    parser.add_argument("--cc", default=os.environ.get("CC", "cc"))
    parser.add_argument("--cflags", default=os.environ.get("CFLAGS", "-O2"))
    parser.add_argument("--cross-prefix", default="arm-none-eabi")
    parser.add_argument("--qemu", default="qemu-system-arm")
    parser.add_argument("--timeout", type=float, default=300.0,
                        help="Timeout in seconds for each build or execution.")
    args = parser.parse_args(argv)
    schemes = list(dict.fromkeys(args.scheme or SCHEMES))
    selected = args.implementation or ("ref" if args.backend == "host" else "both")
    implementations = ["ref", "m4"] if selected == "both" else [selected]
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    if args.capture and (len(schemes) != 1 or args.generate):
        parser.error("--capture requires exactly one --scheme and cannot be combined with --generate")
    if not args.capture and args.backend == "host" and implementations != ["ref"]:
        parser.error("the host backend supports ref; use --backend qemu for m4")
    if args.generate and (args.backend != "host" or implementations != ["ref"]):
        parser.error("--generate requires the host/ref backend")
    if args.generate and args.generate.exists():
        parser.error("--generate requires a new directory; existing reference files are never overwritten")
    try:
        references = {} if args.generate else {
            scheme: load_reference(args.reference_dir, scheme) for scheme in schemes
        }
        if args.capture:
            scheme = schemes[0]
            records = parse_capture(args.capture.read_text(encoding="ascii"), scheme)
            compare_records(references[scheme], records)
            print(f"PASS {scheme}: {CASES} fixed KATs ({args.capture})")
            return 0
        args.log_dir.mkdir(parents=True, exist_ok=True)
        candidates = {}
        with tempfile.TemporaryDirectory(prefix="dawnprime-kat-") as temporary:
            for scheme in schemes:
                for implementation in implementations:
                    label = f"{scheme}-{implementation}-{args.backend}"
                    print(f"Checking {label} ...", flush=True)
                    capture = (host_capture(scheme, args, Path(temporary)) if args.backend == "host"
                               else qemu_capture(scheme, implementation, args))
                    (args.log_dir / f"{label}.log").write_text(capture, encoding="ascii")
                    records = parse_capture(capture, scheme)
                    if args.generate:
                        candidates[f"{scheme}.rsp"] = render_rsp(records, scheme)
                        print(f"Generated {scheme}: {CASES} candidate KATs")
                    else:
                        compare_records(references[scheme], records)
                        print(f"PASS {label}: {CASES} fixed KATs")
        if args.generate:
            write_candidates(args.generate, candidates, args)
            print(f"Wrote candidate KATs and provenance to {args.generate}")
        return 0
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
