#include "site.h"
#include "network.h"
#include "admin.h"
#include "update.h"
#include "esp_http_server.h"
#include "esp_wifi.h"
#include "esp_mac.h"
#include "esp_crc.h"
#include "esp_timer.h"
#include "esp_system.h"
#include "esp_ota_ops.h"
#include "esp_app_desc.h"
#include "esp_heap_caps.h"
#include "driver/usb_serial_jtag.h"
#include "lwip/sockets.h"
#include "lwip/raw.h"
#include "lwip/tcpip.h"
#include "mbedtls/base64.h"
#include <stdio.h>
#include <string.h>
#include <stdatomic.h>

extern const char page[] asm("_binary_index_html_start");
extern const char icon[] asm("_binary_favicon_svg_start");
static char ssid[24];
static unsigned page_views;
static atomic_uint probes, joins, leases, disconnects, last_reason, last_join;
static atomic_bool ap_started;
static atomic_uint last_web;
static unsigned load_ms;
static int64_t wifi_until;
static atomic_uint http_attempts, https_attempts, http_opens, http_requests;
static bool counter_ready;

static void web_activity(void)
{
    last_web = xTaskGetTickCount();
}

// Count only TCP connection attempts to the dashboard address. Never copy
// the payload or retain client addresses. lwIP continues handling each packet.
static u8_t count_attempt(void *arg, struct raw_pcb *pcb, struct pbuf *p, const ip_addr_t *src)
{
    if (network_mode() == NET_SETUP && !ip_addr_cmp(src, &pcb->local_ip)) {
        unsigned tcp = (pbuf_get_at(p, 0) & 15) * 4;
        if (tcp >= 20 && p->tot_len >= tcp + 20 && (pbuf_get_at(p, tcp + 13) & 0x12) == 2) {
            unsigned port = pbuf_get_at(p, tcp + 2) * 256 + pbuf_get_at(p, tcp + 3);
            if (port == 80) {
                http_attempts++;
                web_activity();
            } else if (port == 443) {
                https_attempts++;
            }
        }
    }
    return 0;
}

static void start_counter(void *unused)
{
    struct raw_pcb *pcb = raw_new_ip_type(IPADDR_TYPE_V4, IP_PROTO_TCP);
    if (!pcb)
        return;
    ip_addr_t local;
    IP_ADDR4(&local, 192, 168, 4, 1);
    if (raw_bind(pcb, &local) != ERR_OK) {
        raw_remove(pcb);
        return;
    }
    raw_recv(pcb, count_attempt, NULL);
    counter_ready = true;
}

bool web_active(void)
{
    unsigned at = last_web;
    return at && (unsigned)xTaskGetTickCount() - at < pdMS_TO_TICKS(550);
}

static esp_err_t web_open(httpd_handle_t server, int sock)
{
    http_opens++;
    web_activity();
    int yes = 1;
    setsockopt(sock, IPPROTO_TCP, TCP_NODELAY, &yes, sizeof(yes));
    return ESP_OK;
}

bool phone_connected(void)
{
    return atomic_load(&joins) > atomic_load(&disconnects);
}

bool wifi_window(void)
{
    unsigned joined = last_join;
    return esp_timer_get_time() < wifi_until ||
           (joined && (unsigned)xTaskGetTickCount() - joined < pdMS_TO_TICKS(1200));
}

// Count events only. No station identifiers are needed for this check.
static void wifi_event(void *arg, esp_event_base_t base, int32_t event, void *data)
{
    if (base == IP_EVENT)
        leases++;
    else if (event == WIFI_EVENT_AP_START)
        ap_started = true;
    else if (event == WIFI_EVENT_AP_STOP)
        ap_started = false;
    else if (event == WIFI_EVENT_AP_PROBEREQRECVED)
        probes++;
    else if (event == WIFI_EVENT_AP_STACONNECTED) {
        joins++;
        diag_log(DIAG_AP_JOIN, 0, 0, 0);
        last_join = xTaskGetTickCount();
    } else if (event == WIFI_EVENT_AP_STADISCONNECTED) {
        disconnects++;
        last_reason = ((wifi_event_ap_stadisconnected_t *)data)->reason;
        diag_log(DIAG_AP_LEAVE, last_reason, 0, 0);
    }
}

// Keep this separate from the classroom export. Only include counters and
// build metadata, even when the dashboard has access to private settings.
static char *diagnostic_report(void)
{
    unsigned heap = esp_get_free_heap_size(), minimum = esp_get_minimum_free_heap_size();
    unsigned largest = heap_caps_get_largest_free_block(MALLOC_CAP_8BIT);
    diag_history_t *copy = malloc(sizeof(*copy));
    if (!copy)
        return NULL;
    char radio[320], storage[128], signal[64] = "", hash[13];
    site_lock();
    unsigned views = page_views, ms = load_ms;
    radio_report(radio, sizeof(radio));
    storage_report(storage, sizeof(storage));
    diag_snapshot(copy);
    site_unlock();

    size_t count = copy->total < DIAG_LINES ? copy->total : DIAG_LINES;
    size_t capacity = 1400 + count * DIAG_LINE_SIZE;
    char *out = malloc(capacity);
    if (!out) {
        free(copy);
        return NULL;
    }
    const esp_app_desc_t *app = esp_app_get_description();
    esp_app_get_elf_sha256(hash, sizeof(hash));
    wifi_ap_record_t ap;
    if (network_mode() == NET_HOME && esp_wifi_sta_get_ap_info(&ap) == ESP_OK)
        snprintf(signal, sizeof(signal), " channel=%d RSSI=%d dBm", ap.primary, ap.rssi);
    int n = snprintf(out, capacity,
        "NeoLab diagnostics\nESP32-C6 build=%s id=%s ESP-IDF=%s slot=%s\n"
        "Uptime=%lld seconds reset_reason=%d\nHeap free=%u minimum=%u largest_block=%u bytes\n"
        "%s\nWi-Fi mode=%s%s\nSetup AP joins=%u leases=%u disconnects=%u\n"
        "Web HTTP attempts=%u HTTPS attempts=%u opens=%u requests=%u pages=%u last_load_ms=%u\n"
        "NEO radio channel=20 %s\n\n",
        app->version, hash, app->idf_ver, esp_ota_get_running_partition()->label,
        (long long)(esp_timer_get_time() / 1000000), (int)esp_reset_reason(), heap, minimum, largest,
        storage, network_label(), signal, atomic_load(&joins), atomic_load(&leases), atomic_load(&disconnects),
        atomic_load(&http_attempts), atomic_load(&https_attempts), atomic_load(&http_opens),
        atomic_load(&http_requests), views, ms, radio);
    if (n < 0 || (size_t)n >= capacity || !diag_format(copy, out + n, capacity - n)) {
        free(out);
        out = NULL;
    }
    free(copy);
    return out;
}

static char *snapshot(uint32_t *last)
{
    site_lock();
    cJSON *s = state();
    *last = last_record;
    cJSON_AddNumberToObject(s, "uptime", esp_timer_get_time() / 1000000);
    cJSON_AddNumberToObject(s, "views", page_views);
    cJSON_AddNumberToObject(s, "load_ms", load_ms);
    cJSON_AddStringToObject(s, "wifi_mode", network_label());
    cJSON_AddBoolToObject(s, "default_admin", admin_default());
    cJSON_AddBoolToObject(s, "row_crc", true);
    site_unlock();
    firmware_info(s);
    network_info(s);
    char *json = cJSON_PrintUnformatted(s);
    cJSON_Delete(s);
    return json;
}

// Base64 keeps user text out of the HTML parser, including closing script tags.
static esp_err_t dashboard(httpd_req_t *req)
{
    static const char marker[] = "<script id=\"initial\" type=\"text/plain\">";
    const char *at = strstr(page, marker);
    if (!at)
        return ESP_FAIL;
    at += sizeof(marker) - 1;
    uint32_t last;
    char *json = snapshot(&last);
    if (!json)
        return ESP_FAIL;
    size_t n = strlen(json), cap = 4 * ((n + 2) / 3) + 1, written = 0;
    unsigned char *data = malloc(cap);
    bool ok = data && !mbedtls_base64_encode(data, cap, &written, (const unsigned char *)json, n);
    free(json);
    httpd_resp_set_type(req, "text/html; charset=utf-8");
    ok = ok && httpd_resp_send_chunk(req, page, at - page) == ESP_OK &&
         httpd_resp_send_chunk(req, (char *)data, written) == ESP_OK &&
         httpd_resp_sendstr_chunk(req, at) == ESP_OK;
    free(data);
    return ok ? httpd_resp_send_chunk(req, NULL, 0) : ESP_FAIL;
}

static esp_err_t web(httpd_req_t *req)
{
    http_requests++;
    char host[64], ip[16];
    net_mode_t mode = network_mode();
    network_address(ip, sizeof(ip));
    if (!ip[0] || mode == NET_JOINING || mode != network_mode()) {
        httpd_resp_set_status(req, "503 Service Unavailable");
        return httpd_resp_sendstr(req, "Changing networks");
    }
    if (httpd_req_get_hdr_value_str(req, "Host", host, sizeof(host)) != ESP_OK)
        return httpd_resp_send_err(req, HTTPD_403_FORBIDDEN, "Use the receiver address");
    char *port = strchr(host, ':');
    if (port && !strcmp(port, ":80"))
        *port = 0;
    if (strcmp(host, ip) && (mode != NET_HOME || strcasecmp(host, network_hostname())))
        return httpd_resp_send_err(req, HTTPD_403_FORBIDDEN, "Use the receiver address");
    if (!strcmp(req->uri, "/favicon.svg") || !strcmp(req->uri, "/favicon.ico")) {
        httpd_resp_set_type(req, "image/svg+xml");
        httpd_resp_set_hdr(req, "Cache-Control", "public, max-age=86400");
        return httpd_resp_sendstr(req, icon);
    }
    httpd_resp_set_hdr(req, "Cache-Control", "no-store");
    httpd_resp_set_hdr(req, "X-Content-Type-Options", "nosniff");
    httpd_resp_set_hdr(req, "X-Frame-Options", "DENY");
    if (mode == NET_HOME) {
        char supplied[100];
        bool provided = httpd_req_get_hdr_value_str(req, "Authorization", supplied, sizeof(supplied)) == ESP_OK;
        if (!provided || !admin_authorized(supplied)) {
            if (provided)
                diag_log(DIAG_DASHBOARD, 401, 0, 0);
            httpd_resp_set_status(req, "401 Unauthorized");
            httpd_resp_set_hdr(req, "WWW-Authenticate", "Basic realm=\"NeoLab\"");
            return httpd_resp_sendstr(req, "Sign in as admin using the dashboard password.");
        }
    }
    web_activity();
    if (!strcmp(req->uri, "/")) {
        site_lock();
        page_views++;
        site_unlock();
        esp_err_t result = dashboard(req);
        diag_log(DIAG_DASHBOARD, result == ESP_OK ? 200 : 500, 0, 0);
        return result;
    }
    char header[16];
    if (httpd_req_get_hdr_value_str(req, "X-NeoLab", header, sizeof(header)) || strcmp(header, "1"))
        return httpd_resp_send_err(req, HTTPD_403_FORBIDDEN, "Use the dashboard");
    if (!strcmp(req->uri, "/diagnostics")) {
        char *report = diagnostic_report();
        if (!report)
            return httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "Diagnostics unavailable");
        httpd_resp_set_type(req, "text/plain; charset=utf-8");
        httpd_resp_set_hdr(req, "Content-Disposition", "attachment; filename=NeoLab-diagnostics.txt");
        esp_err_t result = httpd_resp_sendstr(req, report);
        free(report);
        return result;
    }
    httpd_resp_set_type(req, "application/json");
#ifdef CONFIG_ESPTOOLPY_FLASHSIZE_8MB
    if (!strcmp(req->uri, "/update"))
        return firmware_upload(req);
#endif
    bool setup = !strcmp(req->uri, "/wifi");
    if (setup && mode != NET_SETUP)
        return httpd_resp_send_err(req, HTTPD_403_FORBIDDEN, "Use setup Wi-Fi or USB");
    if (setup && req->method == HTTP_GET) {
        char *details = network_setup_info();
        if (!details)
            return ESP_FAIL;
        esp_err_t result = httpd_resp_sendstr(req, details);
        free(details);
        return result;
    }
    if (req->method == HTTP_POST) {
        if (!req->content_len || req->content_len > 4096)
            return httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Invalid size");
        static char buf[4097];
        size_t used = 0;
        while (used < req->content_len) {
            int n = httpd_req_recv(req, buf + used, req->content_len - used);
            if (n <= 0)
                return ESP_FAIL;
            used += n;
        }
        buf[used] = 0;
        cJSON *cmd = cJSON_Parse(buf);
        bool nul_escape = strstr(buf, "\\u0000") != NULL;
        memset(buf, 0, used);
        if (setup) {
            const char *err = network_configure(cmd);
            diag_change("wifi", err != NULL);
            cJSON_Delete(cmd);
            if (err)
                return httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, err);
            return httpd_resp_sendstr(req, "{}");
        }
        const char *op = cJSON_GetStringValue(cJSON_GetObjectItemCaseSensitive(cmd, "op"));
        if (op && !strcmp(op, "admin")) {
            const char *err = nul_escape ? "Invalid password character." : admin_change(cmd);
            diag_change("admin", err != NULL);
            cJSON_Delete(cmd);
            if (err)
                return httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, err);
            return httpd_resp_sendstr(req, "{}");
        }
        site_lock();
        const char *err = change(cmd);
        cJSON *ms = cJSON_GetObjectItemCaseSensitive(cmd, "load_ms");
        if (!err && cJSON_IsNumber(ms) && ms->valueint >= 0)
            load_ms = ms->valueint;
        site_unlock();
        cJSON_Delete(cmd);
        if (err)
            return httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, err);
        return httpd_resp_sendstr(req, "{}");
    }
    if (!strncmp(req->uri, "/document?", 10)) {
        int id;
        unsigned long revision;
        if (sscanf(req->uri + 10, "id=%d&rev=%lu", &id, &revision) != 2)
            return httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Missing document reference");
        site_lock();
        FILE *file = open_document(id, revision);
        site_unlock();
        if (!file)
            return httpd_resp_send_err(req, HTTPD_404_NOT_FOUND, "File changed. Refresh the shelf.");
        httpd_resp_set_type(req, "text/plain; charset=utf-8");
        char chunk[1400];
        size_t n;
        esp_err_t status = ESP_OK;
        while ((n = fread(chunk, 1, sizeof(chunk), file))) {
            web_activity();
            status = httpd_resp_send_chunk(req, chunk, n);
            if (status != ESP_OK)
                break;
        }
        bool ok = !ferror(file) && status == ESP_OK;
        fclose(file);
        return ok ? httpd_resp_send_chunk(req, NULL, 0) : ESP_FAIL;
    }
    if (!strcmp(req->uri, "/state")) {
        uint32_t last;
        char *s = snapshot(&last);
        if (!s)
            return ESP_FAIL;
        esp_err_t r = httpd_resp_sendstr(req, s);
        free(s);
        return r;
    }
    uint32_t last;
    site_lock();
    last = last_record;
    site_unlock();
    char block[1400] = "[";
    size_t filled = 1;
    for (unsigned i = 1; i <= last; i++) {
        FILE *f = open_row(i);
        if (!f)
            return ESP_FAIL;
        bool ok = true;
        if (i > 1)
            block[filled++] = ',';
        while (ok) {
            filled += fread(block + filled, 1, sizeof(block) - filled, f);
            if (filled < sizeof(block))
                break;
            web_activity();
            ok = httpd_resp_send_chunk(req, block, filled) == ESP_OK;
            filled = 0;
        }
        ok = ok && !ferror(f);
        fclose(f);
        if (!ok)
            return ESP_FAIL;
    }
    block[filled++] = ']';
    if (httpd_resp_send_chunk(req, block, filled) != ESP_OK)
        return ESP_FAIL;
    return httpd_resp_send_chunk(req, NULL, 0);
}

void portal_start(void)
{
    measure_firmware();
    uint8_t mac[6];
    ESP_ERROR_CHECK(esp_read_mac(mac, ESP_MAC_WIFI_SOFTAP));
    snprintf(ssid, sizeof(ssid), "NeoLab-%02X%02X", mac[4], mac[5]);
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    esp_netif_create_default_wifi_ap();
    wifi_init_config_t init = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&init));
    ESP_ERROR_CHECK(esp_wifi_set_storage(WIFI_STORAGE_RAM));
    ESP_ERROR_CHECK(esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, wifi_event, NULL));
    ESP_ERROR_CHECK(esp_event_handler_register(IP_EVENT, IP_EVENT_AP_STAIPASSIGNED, wifi_event, NULL));
    uint32_t mask;
    ESP_ERROR_CHECK(esp_wifi_get_event_mask(&mask));
    ESP_ERROR_CHECK(esp_wifi_set_event_mask(mask & ~WIFI_EVENT_MASK_AP_PROBEREQRECVED));
    network_start(ssid);
    tcpip_callback_wait(start_counter, NULL);
    httpd_config_t conf = HTTPD_DEFAULT_CONFIG();
    conf.stack_size = 8192;
    conf.max_uri_handlers = 11;
    conf.open_fn = web_open;
    conf.recv_wait_timeout = 6;
    conf.send_wait_timeout = 2;
    conf.lru_purge_enable = true;
    httpd_handle_t server = NULL;
    ESP_ERROR_CHECK(httpd_start(&server, &conf));
    const char *routes[] = {"/", "/state", "/history", "/change", "/wifi", "/wifi",
                            "/favicon.svg", "/favicon.ico", "/document", "/diagnostics"};
    for (int i = 0; i < sizeof(routes) / sizeof(routes[0]); i++) {
        httpd_uri_t u = {.uri = routes[i], .method = i == 3 || i == 5 ? HTTP_POST : HTTP_GET, .handler = web};
        ESP_ERROR_CHECK(httpd_register_uri_handler(server, &u));
    }
#ifdef CONFIG_ESPTOOLPY_FLASHSIZE_8MB
    httpd_uri_t upload = {.uri = "/update", .method = HTTP_POST, .handler = web};
    ESP_ERROR_CHECK(httpd_register_uri_handler(server, &upload));
#endif
}

static void send_usb(const char *s)
{
    while (*s) {
        size_t n = strnlen(s, 1024);
        int sent = usb_serial_jtag_write_bytes(s, n, pdMS_TO_TICKS(200));
        if (sent <= 0)
            return;
        s += sent;
    }
}

// A USB diagnostic can check the HTTP server without switching the PC's network.
static bool check_http(void)
{
    struct sockaddr_in addr = {.sin_family = AF_INET, .sin_port = htons(80)};
    char ip[16], req[256];
    network_address(ip, sizeof(ip));
    if (!ip[0])
        return false;
    addr.sin_addr.s_addr = inet_addr(ip);
    int sock = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    if (sock < 0)
        return false;
    const struct timeval timeout = {.tv_sec = 2};
    setsockopt(sock, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof(timeout));
    setsockopt(sock, SOL_SOCKET, SO_SNDTIMEO, &timeout, sizeof(timeout));
    snprintf(req, sizeof(req), "GET /state HTTP/1.1\r\nHost: %s\r\n"
             "X-NeoLab: 1\r\nConnection: close\r\n\r\n", ip);
    bool ok = false;
    if (!connect(sock, (struct sockaddr *)&addr, sizeof(addr)) &&
        send(sock, req, strlen(req), 0) == strlen(req)) {
        char buf[600] = {0};
        unsigned at = 0;
        while (at < sizeof(buf) - 1) {
            int n = recv(sock, buf + at, sizeof(buf) - at - 1, 0);
            if (n <= 0)
                break;
            at += n;
            if (network_mode() == NET_HOME && strstr(buf, "\r\n\r\n")) {
                ok = !strncmp(buf, "HTTP/1.1 401", 12) && strstr(buf, "WWW-Authenticate: Basic");
                break;
            }
            if (strstr(buf, "\r\n\r\n{\"site\":")) {
                ok = !strncmp(buf, "HTTP/1.1 200", 12);
                break;
            }
        }
    }
    close(sock);
    return ok;
}

static void console(char *line)
{
    if (!strcmp(line, "DIAG")) {
        char *report = diagnostic_report();
        if (report) {
            // USB responses occupy one line. Protect against dropped bytes.
            for (char *p = report; *p; p++)
                if (*p == '\n') *p = '\r';
            uint32_t crc = esp_crc32_le(0, (const uint8_t *)report, strlen(report));
            char check[10];
            snprintf(check, sizeof(check), "#%08lx", (unsigned long)crc);
            send_usb(report);
            send_usb(check);
            free(report);
        } else
            send_usb("ERROR");
    } else if (!strcmp(line, "ACCESS")) {
        send_usb(ssid);
        send_usb(" ");
        send_usb(cfg.password);
    } else if (!strcmp(line, "ADMIN")) {
        send_usb(admin_default() ? "default" : "custom");
    } else if (!strcmp(line, "ADDRESS")) {
        char ip[16], result[100];
        network_address(ip, sizeof(ip));
        snprintf(result, sizeof(result), "%s %s", network_label(), ip);
        send_usb(result);
    } else if (!strcmp(line, "SETTINGS")) {
        char *details = network_setup_info();
        if (details) {
            send_usb(details);
            free(details);
        }
    } else if (!strncmp(line, "JOIN ", 5)) {
        cJSON *cmd = cJSON_Parse(line + 5);
        const char *err = network_configure(cmd);
        diag_change("wifi", err != NULL);
        cJSON_Delete(cmd);
        send_usb(err ? err : "OK");
    } else if (!strcmp(line, "STATE")) {
        uint32_t last;
        char *s = snapshot(&last);
        if (s) {
            send_usb(s);
            free(s);
        }
    } else if (!strcmp(line, "WEB")) {
        char stats[160];
        site_lock();
        snprintf(stats, sizeof(stats), "counter %s, HTTP attempts %u, HTTPS attempts %u, "
                 "opens %u, requests %u, pages %u, browser ms %u",
                 counter_ready ? "on" : "off", atomic_load(&http_attempts), atomic_load(&https_attempts),
                 atomic_load(&http_opens), atomic_load(&http_requests), page_views, load_ms);
        site_unlock();
        send_usb(stats);
    } else if (!strcmp(line, "NATIVE")) {
        wifi_until = 0;
        native_test();
        send_usb("Native arbitration for 90 seconds");
    } else if (!strcmp(line, "WIFI")) {
        wifi_until = esp_timer_get_time() + 90000000;
        send_usb("Wi-Fi only for 90 seconds");
    } else if (!strcmp(line, "NEO") || !strcmp(line, "BOOST")) {
        radio_test(!strcmp(line, "NEO"));
        send_usb("OK");
    } else if (!strncmp(line, "SLOTS ", 6)) {
        unsigned neo, wifi;
        bool valid = sscanf(line + 6, "%u %u", &neo, &wifi) == 2 && neo >= 4 && neo <= 100 &&
                     wifi >= 4 && wifi <= 100;
        if (valid)
            set_slots(neo, wifi);
        send_usb(valid ? "OK" : "ERROR");
    } else if (!strncmp(line, "DECK ", 5) && strlen(line) == 6) {
        send_usb(preview_lesson(line[5] - '0'));
    } else if (!strcmp(line, "FSCHECK")) {
        site_lock();
        bool ok = check_storage();
        site_unlock();
        send_usb(ok ? "OK" : "ERROR");
    } else if (!strcmp(line, "SAMPLE")) {
        site_lock();
        cJSON *sample = cJSON_CreateObject();
        cJSON_AddStringToObject(sample, "text", "NeoLab USB inbox test");
        bool saved = record(sample, -1, "inbox", 0);
        site_unlock();
        send_usb(saved ? "OK" : "ERROR");
    } else if (!strcmp(line, "RADIO")) {
        char buf[256];
        radio_report(buf, sizeof(buf));
        send_usb(buf);
    } else if (!strcmp(line, "CHECK")) {
        if (network_mode() != NET_SETUP) {
            char ip[16], result[120];
            network_address(ip, sizeof(ip));
            snprintf(result, sizeof(result), "Wi-Fi %s %s, HTTP %s\n", network_label(), ip,
                     check_http() ? "OK" : "unavailable");
            send_usb(result);
            return;
        }
        wifi_sta_list_t stations = {0};
        esp_wifi_ap_get_sta_list(&stations);
        wifi_config_t ap = {0};
        bool ready = ap_started && esp_wifi_get_config(WIFI_IF_AP, &ap) == ESP_OK &&
                     !strcmp((char *)ap.ap.ssid, ssid);
        char result[240];
        snprintf(result, sizeof(result),
                 "HTTP %s, %d Wi-Fi clients, AP %s, channel %d, SSID %s, %u probes, %u joins, "
                 "%u leases, %u disconnects, reason %u, %s",
                 check_http() ? "OK" : "failed", stations.num, ready ? "up" : "unconfirmed",
                 ap.ap.channel, !ready ? "unknown" : ap.ap.ssid_hidden ? "hidden" : "visible",
                 atomic_load(&probes), atomic_load(&joins), atomic_load(&leases),
                 atomic_load(&disconnects), atomic_load(&last_reason), wifi_window() ? "Wi-Fi only" : "shared");
        send_usb(result);
    } else if (!strcmp(line, "PAGE")) {
        send_usb(page);
    } else if (!strncmp(line, "BOOK ", 5)) {
        int id;
        unsigned long rev, offset;
        FILE *file = NULL;
        if (sscanf(line + 5, "%d %lu %lu", &id, &rev, &offset) == 3 && offset < MAX_TEXT) {
            site_lock();
            file = open_document(id, rev);
            site_unlock();
        }
        char block[1537];
        size_t n = file && !fseek(file, offset, SEEK_SET) ? fread(block, 1, sizeof(block)-1, file) : 0;
        if (file)
            fclose(file);
        block[n] = 0;
        send_usb(block);
        send_usb(".");
    } else if (!strncmp(line, "ROW ", 4) || !strncmp(line, "ROWX ", 5)) {
        bool checked = line[3] == 'X';
        FILE *f = open_row(strtoul(line + (checked ? 5 : 4), NULL, 10));
        if (f) {
            char b[513];
            size_t n;
            uint32_t crc = 0;
            while ((n = fread(b, 1, 512, f))) {
                if (checked)
                    crc = esp_crc32_le(crc, (const uint8_t *)b, n);
                b[n] = 0;
                send_usb(b);
            }
            if (checked && !ferror(f)) {
                snprintf(b, sizeof(b), "#%08lx", (unsigned long)crc);
                send_usb(b);
            }
            fclose(f);
        } else
            send_usb("null");
    } else if (!strncmp(line, "POST ", 5)) {
        cJSON *cmd = cJSON_Parse(line + 5);
        site_lock();
        const char *err = change(cmd);
        site_unlock();
        cJSON_Delete(cmd);
        send_usb(err ? err : "OK");
    } else if (!strncmp(line, "PAIR ", 5) && strlen(line) == 21 &&
               strspn(line + 5, "0123456789abcdefABCDEF") == 16) {
        uint64_t v = strtoull(line + 5, NULL, 16);
        site_lock();
        bool ok = false;
        for (int i = 0; i < cfg.count; i++)
            if (!memcmp(cfg.peers[i], &v, 8))
                ok = true;
        if (!ok && v && v != UINT64_MAX) {
            enroll_until = esp_timer_get_time() + 1000000;
            ok = enroll((uint8_t *)&v);
            enroll_until = 0;
        }
        site_unlock();
        send_usb(ok ? "OK" : "ERROR");
    } else
        send_usb("ERROR");
    send_usb("\n");
}

void usb_poll(void)
{
    static char line[4097];
    static size_t pos;
    char buf[96];
    int n = usb_serial_jtag_read_bytes(buf, sizeof(buf), pdMS_TO_TICKS(2));
    for (int i = 0; i < n; i++) {
        if (buf[i] == '\n') {
            if (pos && pos < sizeof(line)) {
                line[pos] = 0;
                console(line);
                memset(line, 0, pos);
            }
            pos = 0;
        } else if (pos < sizeof(line))
            line[pos++] = buf[i];
    }
}
