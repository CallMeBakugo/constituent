// Narrow C ABI for BoringSSL SPAKE2 and AES-256-GCM.
#include <openssl/curve25519.h>
#include <openssl/aead.h>
#include <openssl/mem.h>
#include <cstring>

#define API extern "C" __attribute__((visibility("default")))
API SPAKE2_CTX *pair_begin(int host, const uint8_t *pin, uint8_t *message) {
    const char *a = "Constituent/3/desktop", *b = "Constituent/3/phone";
    const char *me = host ? a : b, *peer = host ? b : a;
    auto *ctx = SPAKE2_CTX_new(host ? spake2_role_alice : spake2_role_bob,
        (const uint8_t *)me, strlen(me), (const uint8_t *)peer, strlen(peer));
    size_t size = 0;
    if (ctx && SPAKE2_generate_msg(ctx, message, &size, 32, pin, 6) && size == 32)
        return ctx;
    SPAKE2_CTX_free(ctx);
    return nullptr;
}
API int pair_finish(SPAKE2_CTX *ctx, const uint8_t *message, uint8_t *key) {
    size_t size = 0;
    return SPAKE2_process_msg(ctx, key, &size, 64, message, 32) && size == 64;
}
API void pair_free(SPAKE2_CTX *ctx) { SPAKE2_CTX_free(ctx); }
API int cipher_record(int seal, const uint8_t *key, const uint8_t *nonce,
        const uint8_t *aad, size_t aad_len, const uint8_t *input, size_t input_len,
        uint8_t *out, size_t capacity) {
    auto *ctx = EVP_AEAD_CTX_new(EVP_aead_aes_256_gcm(), key, 32, 16);
    if (!ctx) return 0;
    size_t actual = 0;
    auto fn = seal ? EVP_AEAD_CTX_seal : EVP_AEAD_CTX_open;
    int ok = fn(ctx, out, &actual, capacity, nonce, 12, input, input_len, aad, aad_len);
    EVP_AEAD_CTX_free(ctx);
    return ok && actual == capacity;
}
