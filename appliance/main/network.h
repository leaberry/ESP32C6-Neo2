#pragma once

#include "site.h"

typedef enum { NET_JOINING, NET_SETUP, NET_HOME } net_mode_t;

void network_start(const char *name);
net_mode_t network_mode(void);
const char *network_label(void);
void network_address(char *ip, size_t capacity);
const char *network_admin(void);
const char *network_hostname(void);
char *network_setup_info(void);
const char *network_configure(const cJSON *cmd);
