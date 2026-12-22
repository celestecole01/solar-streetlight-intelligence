#ifndef SSI_SHA256_H
#define SSI_SHA256_H
#include <stddef.h>
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif

typedef struct { uint32_t h[8]; uint8_t buf[64]; uint64_t total; size_t fill; } ssi_sha256_t;
typedef struct { ssi_sha256_t inner; uint8_t opad[64]; } ssi_hmac_t;

void ssi_sha256_init(ssi_sha256_t *c);
void ssi_sha256_update(ssi_sha256_t *c, const void *data, size_t len);
void ssi_sha256_final(ssi_sha256_t *c, uint8_t out[32]);
void ssi_sha256(const void *data, size_t len, uint8_t out[32]);
void ssi_hex(const uint8_t *in, size_t n, char *out);            /* out needs 2n+1 bytes */

void ssi_hmac_init(ssi_hmac_t *h, const void *key, size_t key_len);
void ssi_hmac_update(ssi_hmac_t *h, const void *data, size_t len);
void ssi_hmac_final(ssi_hmac_t *h, uint8_t out[32]);

/* Request signature: HMAC-SHA256(key = lowercase hex of SHA-256(api_key), msg = "<ts>." + body), hex encoded.
   Matches backend app.core.security.sign_body using the stored API-key hash as the secret. */
void ssi_derive_signing_key(const char *api_key, char out_hex65[65]);
void ssi_sign_body(const char *key_hex, uint32_t timestamp, const char *body, size_t body_len, char out_hex65[65]);

#ifdef __cplusplus
}
#endif
#endif
