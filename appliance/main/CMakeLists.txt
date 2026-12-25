idf_component_register(SRCS "../../firmware/main/main.c" "site.c" "document.c" "services.c" "reading.c" "portal.c" "network.c" "admin.c" "update.c" "diagnostics.c"
    INCLUDE_DIRS "."
    PRIV_REQUIRES esp_driver_usb_serial_jtag ieee802154 esp_timer esp_app_format nvs_flash
                  esp_wifi esp_coex esp_event esp_netif esp_http_server json esp_partition mbedtls bootloader_support app_update spi_flash
    EMBED_TXTFILES "index.html" "favicon.svg")
target_compile_definitions(${COMPONENT_LIB} PRIVATE NEOLAB_STANDALONE=1)

# ESP-IDF maps paths inside the project. The shared radio driver sits outside it.
get_filename_component(RADIO_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../../firmware" ABSOLUTE)
target_compile_options(${COMPONENT_LIB} PRIVATE "-fmacro-prefix-map=${RADIO_DIR}=firmware")
