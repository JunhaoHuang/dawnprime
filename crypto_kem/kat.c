// SPDX-License-Identifier: Apache-2.0 or CC0-1.0
/* Deterministic artifact KATs. This RNG is for this test app only. */
#include <stddef.h>
#include <stdint.h>
#include <string.h>

#include "KEM_AlgorithmInstance.h"
#include "fips202.h"
#include "hal.h"
#include "params.h"
#include "randombytes.h"

#ifndef ITERATIONS
#define ITERATIONS 100
#endif

static uint8_t kat_seed[64];
static uint64_t kat_call;

/* Each request uses SHAKE256(seed || LE64(call)), starting at call = 0.
 * Defining randombytes in the app keeps the production RNG out of this binary.
 */
int randombytes(uint8_t *output, size_t length)
{
    uint8_t input[sizeof(kat_seed) + 8];
    memcpy(input, kat_seed, sizeof(kat_seed));
    for (unsigned i = 0; i < 8; ++i) {
        input[sizeof(kat_seed) + i] = (uint8_t)(kat_call >> (8 * i));
    }
    ++kat_call;
    shake256(output, length, input, sizeof(input));
    return 0;
}

/* Lines are formatted without the printf family: the board builds provide no
 * stdio system calls, so snprintf would not link there. Both helpers return
 * the number of characters written and do not terminate the string.
 */
static size_t put_str(char *out, const char *str)
{
    size_t length = strlen(str);
    memcpy(out, str, length);
    return length;
}

static size_t put_unsigned(char *out, unsigned value)
{
    char digits[3 * sizeof(value)];
    size_t length = 0;
    do {
        digits[length++] = (char)('0' + value % 10);
        value /= 10;
    } while (value != 0);
    for (size_t i = 0; i < length; ++i) {
        out[i] = digits[length - 1 - i];
    }
    return length;
}

/* Sends "<prefix><value><suffix>" as one line. */
static void send_unsigned_line(const char *prefix, unsigned value, const char *suffix)
{
    char line[80];
    size_t offset = put_str(line, prefix);
    offset += put_unsigned(line + offset, value);
    offset += put_str(line + offset, suffix);
    line[offset] = '\0';
    hal_send_str(line);
}

static void print_hex(const char *label, const uint8_t *bytes, size_t length)
{
    static const char hex[] = "0123456789ABCDEF";
    static char line[2 * (DAWNP_SECREKEY_LEN_BYTES) + 32];
    size_t offset = put_str(line, label);
    offset += put_str(line + offset, " = ");
    for (size_t i = 0; i < length; ++i) {
        line[offset + 2 * i] = hex[bytes[i] >> 4];
        line[offset + 2 * i + 1] = hex[bytes[i] & 15];
    }
    line[offset + 2 * length] = '\0';
    hal_send_str(line);
}

static int fail(const char *message)
{
    hal_send_str(message);
    hal_send_str("#");
    return 1;
}

int main(void)
{
    static uint8_t pk[DAWNP_PUBLICKEY_LEN_BYTES];
    static uint8_t sk[DAWNP_SECREKEY_LEN_BYTES];
    static uint8_t ct[DAWNP_CIPHERTEXT_LEN_BYTES];
    static uint8_t ss[DAWNP_SHAREDKEY_LEN_BYTES];
    static uint8_t ss_dec[DAWNP_SHAREDKEY_LEN_BYTES];
    static uint8_t ss_reject[DAWNP_SHAREDKEY_LEN_BYTES];
    static uint8_t rejection_input[DAWNP_SHAREDKEY_LEN_BYTES + DAWNP_CIPHERTEXT_LEN_BYTES];
    uint8_t rejection_hash[32];
    unsigned long long pk_len, sk_len, ct_len, ss_len, dec_len;

    hal_setup(CLOCK_FAST);
    hal_send_str("==========================");
    send_unsigned_line("# DAWN_Prime_", (unsigned)(DAWNP_N / 4), " KAT v1");
    hal_send_str("");

    for (unsigned count = 0; count < ITERATIONS; ++count) {
        /* seed = LE32(count) || 04 05 ... 3F */
        for (unsigned i = 0; i < sizeof(kat_seed); ++i) {
            kat_seed[i] = (uint8_t)i;
        }
        for (unsigned i = 0; i < 4; ++i) {
            kat_seed[i] = (uint8_t)((uint32_t)count >> (8 * i));
        }
        kat_call = 0;
        send_unsigned_line("count = ", count, "");
        print_hex("seed", kat_seed, sizeof(kat_seed));

        if (kem_keygen(pk, &pk_len, sk, &sk_len) != 0 ||
            pk_len != sizeof(pk) || sk_len != sizeof(sk)) {
            return fail("ERROR: key generation or output lengths");
        }
        if (kem_enc(pk, pk_len, ss, &ss_len, ct, &ct_len) != 0 ||
            ss_len != sizeof(ss) || ct_len != sizeof(ct)) {
            return fail("ERROR: encapsulation or output lengths");
        }
        if (kem_dec(sk, sk_len, ct, ct_len, ss_dec, &dec_len) != 0 ||
            dec_len != sizeof(ss_dec) || memcmp(ss, ss_dec, sizeof(ss)) != 0) {
            return fail("ERROR: valid ciphertext decapsulation");
        }
        print_hex("pk", pk, sizeof(pk));
        print_hex("sk", sk, sizeof(sk));
        print_hex("ct", ct, sizeof(ct));
        print_hex("ss", ss, sizeof(ss));
        print_hex("ss_dec", ss_dec, sizeof(ss_dec));

        ct[0] ^= 1;
        memcpy(rejection_input, sk + sizeof(sk) - sizeof(ss), sizeof(ss));
        memcpy(rejection_input + sizeof(ss), ct, sizeof(ct));
        sha3_256(rejection_hash, rejection_input, sizeof(rejection_input));
        if (kem_dec(sk, sk_len, ct, ct_len, ss_reject, &dec_len) != 0 ||
            dec_len != sizeof(ss_reject) ||
            memcmp(ss_reject, rejection_hash, sizeof(ss_reject)) != 0) {
            return fail("ERROR: modified ciphertext implicit rejection");
        }
        print_hex("ct_reject", ct, sizeof(ct));
        print_hex("ss_reject", ss_reject, sizeof(ss_reject));
        hal_send_str("");
    }
    hal_send_str("#");
    return 0;
}
