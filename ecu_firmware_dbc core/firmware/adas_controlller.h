#ifndef ADAS_CONTROLLER_H
#define ADAS_CONTROLLER_H
 
#include "main.h"
#include "can.h"
#include "adas_types.h"
#include "acc.h"
#include "aeb.h"
#include "lka.h"
#include "lcc.h"
#include "adas_buttons.h"
 
typedef struct
{
    CAN_HandleTypeDef *hcan;
 
    AdasInput_t in;
    AdasCommandState_t cmd;
    AdasOutput_t out;
 
    ACC_State_t acc_state;
    AEB_State_t aeb_state;
    LKA_State_t lka_state;
    LCC_State_t lcc_state;
    AdasButtons_t buttons;
 
    uint32_t last_vehicle_ms;
    uint32_t last_tv_ms;
    uint32_t last_lane_ms;
    uint32_t last_driver_ms;
} ADAS_Controller_t;
 
void ADAS_Controller_Init(ADAS_Controller_t *ctrl, CAN_HandleTypeDef *hcan);
void ADAS_Controller_OnCanRx(ADAS_Controller_t *ctrl, uint16_t std_id, const uint8_t data[8], uint8_t dlc);
void ADAS_Controller_Task20ms(ADAS_Controller_t *ctrl);
void ADAS_Controller_Task50ms(ADAS_Controller_t *ctrl);
void ADAS_Controller_Task100ms(ADAS_Controller_t *ctrl);
 
#endif