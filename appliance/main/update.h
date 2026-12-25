#pragma once
#include "cJSON.h"
#include "esp_http_server.h"

void measure_firmware(void);
void firmware_info(cJSON *out);
void confirm_update(void);
esp_err_t firmware_upload(httpd_req_t *req);
