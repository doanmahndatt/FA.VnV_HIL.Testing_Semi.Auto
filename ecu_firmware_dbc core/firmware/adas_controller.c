#include "adas_controller.h"
#include "adas_can.h"
#include "arbitration.h"
#include <string.h>
 
static void update_freshness(ADAS_Controller_t *ctrl)
{
    uint32_t now = HAL_GetTick();
 
    ctrl->in.vehicle_fresh = ((now - ctrl->last_vehicle_ms) <= ADAS_VEHICLE_TIMEOUT_MS);
    ctrl->in.tv_fresh      = ((now - ctrl->last_tv_ms) <= ADAS_TV_TIMEOUT_MS);
    ctrl->in.lane_fresh    = ((now - ctrl->last_lane_ms) <= ADAS_LANE_TIMEOUT_MS);
    ctrl->in.driver_fresh  = ((now - ctrl->last_driver_ms) <= ADAS_DRIVER_TIMEOUT_MS);
}
 
void ADAS_Controller_Init(ADAS_Controller_t *ctrl, CAN_HandleTypeDef *hcan)
{
    memset(ctrl, 0, sizeof(*ctrl));
 
    ctrl->hcan = hcan;
    ctrl->cmd.set_speed_kph = ADAS_DEFAULT_SET_SPEED_KPH;
    ctrl->cmd.gap_level = ADAS_DEFAULT_GAP_LEVEL;
    ctrl->cmd.aeb_enable = true;
 
    ACC_Init(&ctrl->acc_state);
    AEB_Init(&ctrl->aeb_state);
    LKA_Init(&ctrl->lka_state);
    LCC_Init(&ctrl->lcc_state);
    AdasButtons_Init(&ctrl->buttons);
 
    HAL_CAN_Start(ctrl->hcan);
    HAL_CAN_ActivateNotification(ctrl->hcan, CAN_IT_RX_FIFO0_MSG_PENDING);
}
 
void ADAS_Controller_OnCanRx(ADAS_Controller_t *ctrl, uint16_t std_id, const uint8_t data[8], uint8_t dlc)
{
    uint32_t now = HAL_GetTick();
 
    if (dlc < 8U)
    {
        return;
    }
 
    switch (std_id)
    {
        case CAN_ID_VEHICLE_STATE:
            ADAS_CAN_DecodeVehicleState(data, &ctrl->in);
            ctrl->last_vehicle_ms = now;
            break;
 
        case CAN_ID_TARGET_VEHICLE:
            ADAS_CAN_DecodeTargetVehicle(data, &ctrl->in);
            ctrl->last_tv_ms = now;
            break;
 
        case CAN_ID_LANE_MODEL:
            ADAS_CAN_DecodeLaneModel(data, &ctrl->in);
            ctrl->last_lane_ms = now;
            break;
 
        case CAN_ID_DRIVER_STATE:
            ADAS_CAN_DecodeDriverState(data, &ctrl->in);
            ctrl->last_driver_ms = now;
            break;
 
        case CAN_ID_DRIVER_COMMAND:
            ADAS_CAN_DecodeDriverCommand(data, &ctrl->cmd);
            break;
 
        default:
            break;
    }
}
 
void ADAS_Controller_Task20ms(ADAS_Controller_t *ctrl)
{
    uint8_t tx_data[8];
    AdasFeatureRequest_t acc_req;
    AdasFeatureRequest_t aeb_req;
    AdasFeatureRequest_t lka_req;
    AdasFeatureRequest_t lcc_req;
    AdasDebug_t dbg;
 
    update_freshness(ctrl);
    AdasButtons_Poll(&ctrl->buttons, &ctrl->cmd);
 
    ctrl->cmd.set_speed_kph = Adas_ClampU8(ctrl->cmd.set_speed_kph, 1U, 200U);
    ctrl->cmd.gap_level = Adas_ClampU8(ctrl->cmd.gap_level, 1U, 4U);
 
    if (ctrl->in.brake_pedal_pct > ADAS_BRAKE_OVERRIDE_PCT)
    {
        ctrl->cmd.acc_enable = false;
    }
 
    memset(&dbg, 0, sizeof(dbg));
 
    AEB_Step(&ctrl->aeb_state, &ctrl->in, &ctrl->cmd, &aeb_req, &dbg);
 
    if (aeb_req.active)
    {
        ctrl->cmd.acc_enable = false;
    }
 
    ACC_Step(&ctrl->acc_state, &ctrl->in, &ctrl->cmd, &acc_req, &dbg);
    LKA_Step(&ctrl->lka_state, &ctrl->in, &ctrl->cmd, &lka_req, &dbg);
    LCC_Step(&ctrl->lcc_state, &ctrl->in, &ctrl->cmd, &lcc_req, &dbg);
 
    Arbitration_Resolve(&ctrl->in, &acc_req, &lka_req, &lcc_req, &aeb_req, &ctrl->out);
    ctrl->out.debug = dbg;
    ctrl->out.set_speed_kph = ctrl->cmd.set_speed_kph;
    ctrl->out.gap_level = ctrl->cmd.gap_level;
 
    ADAS_CAN_EncodeADASOutput(&ctrl->out, tx_data);
    ADAS_CAN_Send(ctrl->hcan, CAN_ID_ADAS_OUTPUT, tx_data);
}
 
void ADAS_Controller_Task50ms(ADAS_Controller_t *ctrl)
{
    uint8_t tx_data[8];
 
    ADAS_CAN_EncodeADASDebug(&ctrl->out, tx_data);
    ADAS_CAN_Send(ctrl->hcan, CAN_ID_ADAS_DEBUG, tx_data);
}
 
void ADAS_Controller_Task100ms(ADAS_Controller_t *ctrl)
{
    uint8_t tx_data[8];
 
    ADAS_CAN_EncodeADASStatus(&ctrl->out, tx_data);
    ADAS_CAN_Send(ctrl->hcan, CAN_ID_ADAS_STATUS, tx_data);
}
