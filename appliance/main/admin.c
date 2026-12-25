#include "admin.h"
#include "esp_random.h"
#include "mbedtls/base64.h"
#include "mbedtls/constant_time.h"
#include "mbedtls/pkcs5.h"
#include "mbedtls/platform_util.h"
#include "mbedtls/sha256.h"
#include "nvs.h"
#include <stdatomic.h>
#include <string.h>

#define FACTORY_PASSWORD "0000"
#define MAX_PASSWORD 63

typedef struct {
    unsigned char salt[16], digest[32], factory;
} credential_t;

static credential_t credential;
static nvs_handle_t store;
static atomic_bool factory;
// Only the HTTP server task checks and changes passwords. Cache a digest in
// RAM after login so subsequent page requests don't repeat PBKDF2.
static unsigned char cached[32];
static bool ready;

bool admin_default(void) { return factory; }

static bool derive(const credential_t *c, const char *password, unsigned char out[32])
{
    return mbedtls_pkcs5_pbkdf2_hmac_ext(MBEDTLS_MD_SHA256,
        (const unsigned char *)password, strlen(password), c->salt, sizeof(c->salt),
        10000, 32, out) == 0;
}

static bool cache_key(const char *password, unsigned char out[32])
{
    return mbedtls_sha256((const unsigned char *)password, strlen(password), out, 0) == 0;
}

void admin_init(void)
{
    ESP_ERROR_CHECK(nvs_open_from_partition("settings", "wifi", NVS_READWRITE, &store));
    size_t n = sizeof(credential);
    esp_err_t status = nvs_get_blob(store, "login_v1", &credential, &n);
    if (status != ESP_ERR_NVS_NOT_FOUND) {
        ESP_ERROR_CHECK(status);
        if (n != sizeof(credential))
            abort();
        factory = credential.factory;
        return;
    }
    // Earlier images generated a 20-character password. Keep it on upgrade.
    char password[21] = {0};
    n = sizeof(password);
    status = nvs_get_str(store, "admin", password, &n);
    if (status == ESP_ERR_NVS_NOT_FOUND)
        strcpy(password, FACTORY_PASSWORD);
    else {
        ESP_ERROR_CHECK(status);
        if (n != sizeof(password))
            abort();
    }
    factory = !strcmp(password, FACTORY_PASSWORD);
    ready = cache_key(password, cached);
    mbedtls_platform_zeroize(password, sizeof(password));
    if (!ready)
        abort();
}

static bool matches(const char *password)
{
    unsigned char check[32];
    bool ok;
    if (ready)
        ok = cache_key(password, check) && !mbedtls_ct_memcmp(check, cached, sizeof(check));
    else {
        ok = derive(&credential, password, check) &&
             !mbedtls_ct_memcmp(check, credential.digest, sizeof(check));
        if (ok)
            ready = cache_key(password, cached);
    }
    mbedtls_platform_zeroize(check, sizeof(check));
    return ok;
}

bool admin_authorized(const char *header)
{
    if (strncasecmp(header, "Basic ", 6))
        return false;
    unsigned char pair[6 + MAX_PASSWORD + 1] = {0};
    size_t n;
    bool ok = !mbedtls_base64_decode(pair, sizeof(pair) - 1, &n,
              (const unsigned char *)header + 6, strlen(header + 6)) &&
              n >= 10 && !memcmp(pair, "admin:", 6) && !memchr(pair, 0, n) &&
              matches((char *)pair + 6);
    mbedtls_platform_zeroize(pair, sizeof(pair));
    return ok;
}

const char *admin_change(const cJSON *cmd)
{
    const char *current = cJSON_GetStringValue(cJSON_GetObjectItemCaseSensitive(cmd, "current"));
    const char *password = cJSON_GetStringValue(cJSON_GetObjectItemCaseSensitive(cmd, "password"));
    const char *confirm = cJSON_GetStringValue(cJSON_GetObjectItemCaseSensitive(cmd, "confirm"));
    if (!current || !matches(current))
        return "The current password is incorrect.";
    if (!password || strlen(password) < 4 || strlen(password) > MAX_PASSWORD)
        return "Use 4 to 63 characters.";
    for (const unsigned char *p = (const unsigned char *)password; *p; p++)
        if (*p < 32 || *p > 126)
            return "Use printable ASCII characters only.";
    if (!confirm || strcmp(password, confirm))
        return "The new passwords do not match.";
    if (!strcmp(current, password))
        return "Choose a different password.";

    credential_t next = {.factory = !strcmp(password, FACTORY_PASSWORD)};
    esp_fill_random(next.salt, sizeof(next.salt));
    if (!derive(&next, password, next.digest) ||
        nvs_set_blob(store, "login_v1", &next, sizeof(next)) != ESP_OK ||
        nvs_commit(store) != ESP_OK)
        return "Could not save the new password.";
    credential = next;
    factory = next.factory;
    ready = cache_key(password, cached);
    // Remove the older entry only after the replacement is durable.
    if (nvs_erase_key(store, "admin") == ESP_OK)
        nvs_commit(store);
    return NULL;
}
