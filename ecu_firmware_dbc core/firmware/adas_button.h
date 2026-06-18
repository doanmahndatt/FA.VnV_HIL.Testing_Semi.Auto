#ifndef ADAS_BUTTONS_H
#define ADAS_BUTTONS_H
 
#include "main.h"
#include "adas_types.h"
 
typedef struct
{
    uint8_t initialized;
    uint8_t idle_state;
    uint8_t stable_state;
    uint8_t debounce_cnt;
} ButtonDebounce_t;
 
typedef struct
{
    ButtonDebounce_t acc_toggle;
    ButtonDebounce_t speed_up;
    ButtonDebounce_t speed_down;
    ButtonDebounce_t gap_up;
    ButtonDebounce_t gap_down;
} AdasButtons_t;
 
void AdasButtons_Init(AdasButtons_t *ctx);
void AdasButtons_Poll(AdasButtons_t *ctx, AdasCommandState_t *cmd);
 
#endif
