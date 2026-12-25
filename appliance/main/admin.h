#pragma once

#include <stdbool.h>
#include "cJSON.h"

void admin_init(void);
bool admin_default(void);
bool admin_authorized(const char *header);
const char *admin_change(const cJSON *cmd);
