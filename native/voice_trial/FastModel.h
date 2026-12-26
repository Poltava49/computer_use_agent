#pragma once
#include <stdbool.h>
#ifdef __cplusplus
extern "C" {
#endif
bool fast_load(const char *path);
int fast_label(const char *json);
#ifdef __cplusplus
}
#endif
