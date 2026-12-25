#include "update.h"
#include "admin.h"
#include "diagnostics.h"
#include "esp_app_desc.h"
#include "esp_app_format.h"
#include "esp_image_format.h"
#include "esp_flash.h"
#include "esp_ota_ops.h"
#include "esp_system.h"
#include "esp_timer.h"
#include <string.h>

static uint32_t flash_mb(void)
{
    uint32_t bytes = 0;
    if (esp_flash_get_physical_size(NULL, &bytes) != ESP_OK)
        return 0;
    return bytes >> 20;
}

static const esp_partition_t *target(void)
{
#ifdef CONFIG_ESPTOOLPY_FLASHSIZE_8MB
    const esp_partition_t *next = esp_ota_get_next_update_partition(NULL);
    if (flash_mb() >= 8 && next && next != esp_ota_get_running_partition())
        return next;
#endif
    return NULL;
}

static uint32_t image_bytes;

void measure_firmware(void)
{
    const esp_partition_t *app = esp_ota_get_running_partition();
    const esp_partition_pos_t pos = {.offset = app->address, .size = app->size};
    esp_image_metadata_t meta = {0};
    if (esp_image_get_metadata(&pos, &meta) == ESP_OK)
        image_bytes = meta.image_len;
}

void firmware_info(cJSON *out)
{
    const esp_app_desc_t *app = esp_app_get_description();
    const esp_partition_t *next = target();
    char hash[13];
    esp_app_get_elf_sha256(hash, sizeof(hash));
    cJSON_AddStringToObject(out, "build", app->version);
    cJSON_AddStringToObject(out, "build_id", hash);
    cJSON_AddStringToObject(out, "slot", esp_ota_get_running_partition()->label);
    cJSON_AddNumberToObject(out, "flash_mb", flash_mb());
    cJSON_AddNumberToObject(out, "app_bytes", image_bytes);
    cJSON_AddNumberToObject(out, "slot_bytes", esp_ota_get_running_partition()->size);
    cJSON_AddNumberToObject(out, "ota_size", next ? next->size : 0);
#ifdef CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE
    esp_ota_img_states_t state;
    cJSON_AddBoolToObject(out, "verifying",
        esp_ota_get_state_partition(esp_ota_get_running_partition(), &state) == ESP_OK &&
        state == ESP_OTA_IMG_PENDING_VERIFY);
#endif
}

void confirm_update(void)
{
#ifdef CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE
    esp_ota_img_states_t state;
    if (esp_ota_get_state_partition(esp_ota_get_running_partition(), &state) == ESP_OK &&
        state == ESP_OTA_IMG_PENDING_VERIFY)
        ESP_ERROR_CHECK(esp_ota_mark_app_valid_cancel_rollback());
#endif
}

#ifdef CONFIG_ESPTOOLPY_FLASHSIZE_8MB
static void restart(void *unused)
{
    esp_restart();
}

static bool compatible(const uint8_t *prefix)
{
    esp_image_header_t header;
    esp_app_desc_t app;
    memcpy(&header, prefix, sizeof(header));
    memcpy(&app, prefix + sizeof(header) + sizeof(esp_image_segment_header_t), sizeof(app));
    return header.magic == ESP_IMAGE_HEADER_MAGIC && header.chip_id == ESP_CHIP_ID_ESP32C6 &&
           header.spi_size == ESP_IMAGE_FLASH_SIZE_8MB && header.hash_appended == 1 &&
           app.magic_word == ESP_APP_DESC_MAGIC_WORD && !memcmp(app.project_name, "neolab", 7) &&
           !memcmp(app.version, "nl2-", 4) &&
           memcmp(app.app_elf_sha256, esp_app_get_description()->app_elf_sha256, 32);
}

static esp_err_t update_error(httpd_req_t *req, httpd_err_code_t error, const char *message)
{
    int code = error == HTTPD_400_BAD_REQUEST ? 400 : error == HTTPD_403_FORBIDDEN ? 403 : 500;
    diag_log(DIAG_UPDATE, code, 0, 0);
    return httpd_resp_send_err(req, error, message);
}

esp_err_t firmware_upload(httpd_req_t *req)
{
    static bool restarting;
    if (restarting)
        return update_error(req, HTTPD_500_INTERNAL_SERVER_ERROR, "Already restarting.");
    const esp_partition_t *next = target();
    char auth[100];
    if (!next || admin_default() ||
        httpd_req_get_hdr_value_str(req, "X-NeoLab-Admin", auth, sizeof(auth)) != ESP_OK ||
        !admin_authorized(auth))
        return update_error(req, HTTPD_403_FORBIDDEN, "Check the dashboard password. Change the default first.");
    size_t remaining = req->content_len;
    if (remaining < 4096 || remaining > next->size)
        return update_error(req, HTTPD_400_BAD_REQUEST, "Choose the 8 MB NeoLab application .bin.");

    uint8_t block[1536];
    size_t filled = 0;
    while (filled < 288) {
        int got = httpd_req_recv(req, (char *)block + filled, sizeof(block) - filled);
        if (got <= 0) {
            diag_log(DIAG_UPDATE_INTERRUPTED, remaining - filled, got, 0);
            return ESP_FAIL;
        }
        filled += got;
    }
    if (!compatible(block))
        return update_error(req, HTTPD_400_BAD_REQUEST, "Incompatible image or already installed.");
    esp_ota_handle_t handle;
    if (esp_ota_begin(next, OTA_WITH_SEQUENTIAL_WRITES, &handle) != ESP_OK)
        return update_error(req, HTTPD_500_INTERNAL_SERVER_ERROR, "Update slot unavailable.");
    for (;;) {
        if (esp_ota_write(handle, block, filled) != ESP_OK) {
            esp_ota_abort(handle);
            return update_error(req, HTTPD_500_INTERNAL_SERVER_ERROR, "Flash write failed.");
        }
        remaining -= filled;
        if (!remaining)
            break;
        int got = httpd_req_recv(req, (char *)block, remaining < sizeof(block) ? remaining : sizeof(block));
        if (got <= 0) {
            diag_log(DIAG_UPDATE_INTERRUPTED, remaining, got, 0);
            esp_ota_abort(handle);
            return ESP_FAIL;
        }
        filled = got;
    }
    esp_image_metadata_t metadata;
    const esp_partition_pos_t pos = {.offset = next->address, .size = next->size};
    if (esp_ota_end(handle) != ESP_OK ||
        esp_image_verify(ESP_IMAGE_VERIFY, &pos, &metadata) != ESP_OK ||
        metadata.image_len != req->content_len)
        return update_error(req, HTTPD_400_BAD_REQUEST, "Image verification failed.");
    esp_timer_handle_t timer;
    const esp_timer_create_args_t options = {.callback = restart, .name = "ota"};
    if (esp_timer_create(&options, &timer) != ESP_OK)
        return update_error(req, HTTPD_500_INTERNAL_SERVER_ERROR, "Restart unavailable.");
    if (esp_ota_set_boot_partition(next) != ESP_OK) {
        esp_timer_delete(timer);
        return update_error(req, HTTPD_500_INTERNAL_SERVER_ERROR, "Cannot select update.");
    }
    restarting = true;
    diag_log(DIAG_UPDATE, 200, 0, 0);
    ESP_ERROR_CHECK(esp_timer_start_once(timer, 1500000));
    return httpd_resp_sendstr(req, "{}");
}
#endif
