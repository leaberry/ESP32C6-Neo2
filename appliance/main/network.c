#include "network.h"
#include "esp_event.h"
#include "esp_netif.h"
#include "esp_wifi.h"
#include "esp_random.h"
#include "nvs.h"
#include "freertos/queue.h"
#include <stdatomic.h>
#include <string.h>

typedef struct {
    char name[33];
    char key[64];
} profile_t;

typedef struct {
    profile_t profile;
    bool setup;
} operation_t;

static char device[24], admin[21];
static nvs_handle_t storage;
static QueueHandle_t commands;
static esp_netif_t *station;
static atomic_int mode = NET_JOINING;
static atomic_bool associated, has_address, saved, pending;
static const char *failure = "";
static char nearby[20][33];
static unsigned count;
static SemaphoreHandle_t info_lock;

net_mode_t network_mode(void) { return atomic_load(&mode); }
const char *network_label(void)
{
    switch (network_mode()) {
    case NET_HOME: return "home";
    case NET_SETUP: return "setup";
    default: return "joining";
    }
}
const char *network_hostname(void) { return device; }
const char *network_admin(void) { return admin; }

void network_address(char *ip, size_t capacity)
{
    esp_netif_ip_info_t info = {0};
    if (network_mode() == NET_HOME && has_address &&
        esp_netif_get_ip_info(station, &info) == ESP_OK && info.ip.addr)
        snprintf(ip, capacity, IPSTR, IP2STR(&info.ip));
    else
        snprintf(ip, capacity, "%s", network_mode() == NET_SETUP ? "192.168.4.1" : "");
}

static void station_event(void *arg, esp_event_base_t base, int32_t event, void *data)
{
    if (base == WIFI_EVENT && event == WIFI_EVENT_STA_CONNECTED)
        associated = true;
    if (base == WIFI_EVENT && event == WIFI_EVENT_STA_DISCONNECTED) {
        associated = false;
        has_address = false;
    }
    if (base == IP_EVENT && event == IP_EVENT_STA_GOT_IP)
        has_address = true;
    if (base == IP_EVENT && event == IP_EVENT_STA_LOST_IP) {
        esp_netif_ip_info_t info = {0};
        if (esp_netif_get_ip_info(station, &info) != ESP_OK || !info.ip.addr)
            has_address = false;
    }
}

static bool load_profile(profile_t *p)
{
    size_t n = sizeof(*p);
    return nvs_get_blob(storage, "home", p, &n) == ESP_OK && n == sizeof(*p) &&
           p->name[0] && !p->name[32] && !p->key[63] && strlen(p->key) >= 8;
}

static void scan(void)
{
    wifi_scan_config_t scan_cfg = {.scan_time.active = {.min = 45, .max = 100}};
    xSemaphoreTake(info_lock, portMAX_DELAY);
    count = 0;
    if (esp_wifi_scan_start(&scan_cfg, true) == ESP_OK) {
        wifi_ap_record_t ap;
        while (count < 20 && esp_wifi_scan_get_ap_record(&ap) == ESP_OK) {
            if (!ap.ssid[0] || ap.authmode == WIFI_AUTH_OPEN || ap.authmode == WIFI_AUTH_WEP)
                continue;
            unsigned i = 0;
            while (i < count && strcmp(nearby[i], (const char *)ap.ssid))
                ++i;
            if (i == count)
                strlcpy(nearby[count++], (const char *)ap.ssid, sizeof(nearby[0]));
        }
        esp_wifi_clear_ap_list();
    }
    xSemaphoreGive(info_lock);
}

static void setup_ap(const char *reason)
{
    esp_wifi_disconnect();
    vTaskDelay(pdMS_TO_TICKS(150));
    scan();
    ESP_ERROR_CHECK(esp_wifi_stop());
    wifi_config_t ap = {.ap = {.channel = 1, .max_connection = 3, .authmode = WIFI_AUTH_WPA2_PSK,
                               .ssid_hidden = 0, .beacon_interval = 100}};
    strcpy((char *)ap.ap.ssid, device);
    ap.ap.ssid_len = strlen(device);
    site_lock();
    strcpy((char *)ap.ap.password, cfg.password);
    site_unlock();
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_AP));
    ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_AP, &ap));
    ESP_ERROR_CHECK(esp_wifi_start());
    xSemaphoreTake(info_lock, portMAX_DELAY);
    failure = reason;
    xSemaphoreGive(info_lock);
    mode = NET_SETUP;
}

static void start_station(void)
{
    associated = false;
    has_address = false;
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    ESP_ERROR_CHECK(esp_wifi_start());
    ESP_ERROR_CHECK(esp_netif_set_hostname(station, device));
}

static bool connect_home(const profile_t *p)
{
    wifi_config_t settings = {0};
    memcpy(settings.sta.ssid, p->name, strlen(p->name));
    memcpy(settings.sta.password, p->key, strlen(p->key));
    settings.sta.threshold.authmode = WIFI_AUTH_WPA2_PSK;
    settings.sta.pmf_cfg.capable = true;
    settings.sta.sae_pwe_h2e = WPA3_SAE_PWE_BOTH;
    if (esp_wifi_set_config(WIFI_IF_STA, &settings) != ESP_OK)
        return false;
    // Limit retries even if the access point accepts us but DHCP never replies.
    for (int i = 0; i < 200; ++i) {
        if (associated && has_address)
            return true;
        if (i % 35 == 0 && !associated)
            esp_wifi_connect();
        vTaskDelay(pdMS_TO_TICKS(100));
    }
    return associated && has_address;
}

static void run_network(void *unused)
{
    operation_t cmd = {0};
    saved = load_profile(&cmd.profile);
    cmd.setup = !saved;
    for (;;) {
        bool candidate = pending && !cmd.setup;
        if (cmd.setup) {
            setup_ap("");
        } else if (!connect_home(&cmd.profile)) {
            setup_ap("Could not join Wi-Fi. Check the network, password and router.");
        } else if (candidate && (nvs_set_blob(storage, "home", &cmd.profile, sizeof(cmd.profile)) != ESP_OK ||
                                 nvs_commit(storage) != ESP_OK)) {
            setup_ap("Could not save Wi-Fi settings.");
        } else {
            saved = true;
            mode = NET_HOME;
        }
        memset(&cmd, 0, sizeof(cmd));
        pending = false;
        for (;;) {
            if (xQueueReceive(commands, &cmd, pdMS_TO_TICKS(300))) {
                // Give the browser time to receive the response before switching interfaces.
                vTaskDelay(pdMS_TO_TICKS(1500));
                break;
            }
            if (network_mode() == NET_HOME && !has_address && !pending) {
                cmd.setup = !load_profile(&cmd.profile);
                break;
            }
        }
        mode = NET_JOINING;
        ESP_ERROR_CHECK(esp_wifi_stop());
        start_station();
    }
}

char *network_setup_info(void)
{
    cJSON *o = cJSON_CreateObject();
    if (!o)
        return NULL;
    cJSON_AddStringToObject(o, "hostname", device);
    cJSON_AddStringToObject(o, "admin", admin);
    cJSON_AddBoolToObject(o, "saved", saved);
    cJSON_AddStringToObject(o, "mode", network_label());
    xSemaphoreTake(info_lock, portMAX_DELAY);
    cJSON_AddStringToObject(o, "error", failure);
    cJSON *list = cJSON_AddArrayToObject(o, "networks");
    for (unsigned i = 0; i < count; i++)
        cJSON_AddItemToArray(list, cJSON_CreateString(nearby[i]));
    xSemaphoreGive(info_lock);
    char *s = cJSON_PrintUnformatted(o);
    cJSON_Delete(o);
    return s;
}

const char *network_configure(const cJSON *cmd)
{
    operation_t op = {0};
    const char *name = cJSON_GetStringValue(cJSON_GetObjectItemCaseSensitive(cmd, "ssid"));
    const char *key = cJSON_GetStringValue(cJSON_GetObjectItemCaseSensitive(cmd, "password"));
    if (network_mode() == NET_JOINING || atomic_exchange(&pending, true))
        return "Already connecting";
    const char *error = NULL;
    if (cJSON_IsTrue(cJSON_GetObjectItemCaseSensitive(cmd, "setup")))
        op.setup = true;
    else if (cJSON_IsTrue(cJSON_GetObjectItemCaseSensitive(cmd, "retry"))) {
        if (!load_profile(&op.profile))
            error = "No saved network";
    } else if (!name || !key || !*name || strlen(name) > 32 || strlen(key) < 8 || strlen(key) > 63) {
        error = "Use a network name of up to 32 bytes and an 8 to 63 byte password.";
    } else {
        strcpy(op.profile.name, name);
        strcpy(op.profile.key, key);
    }
    if (!error && !xQueueSend(commands, &op, 0))
        error = "Busy";
    if (error)
        pending = false;
    return error;
}

void network_start(const char *name)
{
    strlcpy(device, name, sizeof(device));
    info_lock = xSemaphoreCreateMutex();
    commands = xQueueCreate(1, sizeof(operation_t));
    configASSERT(commands && info_lock);
    ESP_ERROR_CHECK(nvs_open_from_partition("settings", "wifi", NVS_READWRITE, &storage));
    station = esp_netif_create_default_wifi_sta();
    ESP_ERROR_CHECK(esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, station_event, NULL));
    ESP_ERROR_CHECK(esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, station_event, NULL));
    ESP_ERROR_CHECK(esp_event_handler_register(IP_EVENT, IP_EVENT_STA_LOST_IP, station_event, NULL));
    start_station();
    size_t n = sizeof(admin);
    esp_err_t status = nvs_get_str(storage, "admin", admin, &n);
    if (status == ESP_ERR_NVS_NOT_FOUND) {
        for (unsigned i = 0; i < sizeof(admin) - 1; i++)
            admin[i] = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"[esp_random() % 32];
        ESP_ERROR_CHECK(nvs_set_str(storage, "admin", admin));
        ESP_ERROR_CHECK(nvs_commit(storage));
    } else {
        ESP_ERROR_CHECK(status);
        if (n != sizeof(admin))
            abort();
    }
    if (xTaskCreate(run_network, "network", 6144, NULL, 4, NULL) != pdPASS)
        abort();
}
