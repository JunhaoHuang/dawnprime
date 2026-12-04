// SPDX-License-Identifier: Apache-2.0 or CC0-1.0
/* Host-only KAT adapter: use OpenSSL for the two FIPS 202 operations used
 * by DAWN', independently of the Cortex-M4 Keccak assembly backend.
 */
#include <openssl/err.h>
#include <openssl/evp.h>
#include <stdio.h>
#include <stdlib.h>

#include "fips202.h"
#include "hal.h"

static void crypto_error(void)
{
    fputs("OpenSSL KAT hashing failed\n", stderr);
    ERR_print_errors_fp(stderr);
    exit(EXIT_FAILURE);
}

void shake256(uint8_t *output, size_t outlen, const uint8_t *input, size_t inlen)
{
    EVP_MD_CTX *ctx = EVP_MD_CTX_new();
    if (ctx == NULL || EVP_DigestInit_ex(ctx, EVP_shake256(), NULL) != 1 ||
        EVP_DigestUpdate(ctx, input, inlen) != 1 ||
        EVP_DigestFinalXOF(ctx, output, outlen) != 1) {
        crypto_error();
    }
    EVP_MD_CTX_free(ctx);
}

void sha3_256(uint8_t *output, const uint8_t *input, size_t inlen)
{
    unsigned length = 0;
    if (EVP_Digest(input, inlen, output, &length, EVP_sha3_256(), NULL) != 1 ||
        length != 32) {
        crypto_error();
    }
}

void hal_setup(const enum clock_mode clock)
{
    (void)clock;
}

void hal_send_str(const char *line)
{
    if (puts(line) == EOF) {
        perror("KAT output");
        exit(EXIT_FAILURE);
    }
}
