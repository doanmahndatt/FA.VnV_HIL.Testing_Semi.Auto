#include "adas_can.h"
#include <string.h>
 
static uint64_t load_le64(const uint8_t data[8])
{
    uint64_t raw = 0;
    uint32_t i;
 
    for (i = 0U; i < 8U; i++)
    {
        raw |= ((uint64_t)data[i]) << (8U * i);
    }
    return raw;
}
 
static void store_le64(uint8_t data[8], uint64_t raw)
{
    uint32_t i;
 
    for (i = 0U; i < 8U; i++)
    {
        data[i] = (uint8_t)((raw >> (8U * i)) & 0xFFU);
    }
}
 
static uint32_t get_u(const uint8_t data[8], uint8_t start, uint8_t len)
{
    uint64_t raw = load_le64(data);
    uint64_t mask;
 
    if (len == 32U) mask = 0xFFFFFFFFULL;
    else            mask = ((1ULL << len) - 1ULL);
 
    return (uint32_t)((raw >> start) & mask);
}
 
static int32_t get_s(const uint8_t data[8], uint8_t start, uint8_t len)
{
    uint32_t u = get_u(data, start, len);
 
    if ((u & (1UL << (len - 1U))) != 0U)
    {
        u |= (uint32_t)(~((1UL << len) - 1UL));
    }
 
    return (int32_t)u;
}
 
static void set_u(uint8_t data[8], uint8_t start, uint8_t len, uint32_t value)
{
    uint64_t raw = load_le64(data);
    uint64_t mask;
 
    if (len == 32U) mask = 0xFFFFFFFFULL;
    else            mask = ((1ULL << len) - 1ULL);
 
    mask <<= start;
 
    raw &= ~mask;
    raw |= (((uint64_t)value << start) & mask);
 
    store_le64(data, raw);
}
 
static void set_s(uint8_t data[8], uint8_t start, uint8_t len, int32_t value)
{
    uint32_t mask;
 
    if (len == 32U) mask = 0xFFFFFFFFUL;
    else            mask = ((1UL << len) - 1UL);
 
    set_u(data, start, len, ((uint32_t)value) & mask);
}
 
void ADAS_CAN_DecodeVehicleState(const uint8_t data[8], AdasInput_t *in)
{
    in->vehicle_speed_kph = (float)get_u(data, 0U, 16U) * 0.1f;
    in->steering_angle_deg = (float)get_s(data, 16U, 16U) * 0.1f;
    in->yaw_rate_deg_s = (float)get_s(data, 32U, 16U) * 0.01f;
}
 
void ADAS_CAN_DecodeTargetVehicle(const uint8_t data[8], AdasInput_t *in)
{
    in->tv_present = (get_u(data, 0U, 1U) != 0U);
    in->tv_distance_m = (float)get_u(data, 1U, 15U) * 0.1f;
    in->tv_rel_speed_kph = (float)get_s(data, 16U, 16U) * 0.1f;
}
 
void ADAS_CAN_DecodeLaneModel(const uint8_t data[8], AdasInput_t *in)
{
    in->lane_offset_m = (float)get_s(data, 0U, 16U) * 0.01f;
    in->lane_radius_m = (float)get_u(data, 16U, 16U);
    in->lane_valid = (get_u(data, 32U, 1U) != 0U);
}
 
void ADAS_CAN_DecodeDriverState(const uint8_t data[8], AdasInput_t *in)
{
    in->brake_pedal_pct = (uint8_t)get_u(data, 0U, 8U);
    in->accelerator_pedal_pct = (uint8_t)get_u(data, 8U, 8U);
    in->driver_steering_torque_nm = (float)get_s(data, 16U, 16U) * 0.1f;
}
 
void ADAS_CAN_DecodeDriverCommand(const uint8_t data[8], AdasCommandState_t *cmd)
{
    cmd->acc_enable = (get_u(data, 0U, 1U) != 0U);
    cmd->lka_enable = (get_u(data, 1U, 1U) != 0U);
    cmd->lcc_enable = (get_u(data, 2U, 1U) != 0U);
    cmd->aeb_enable = (get_u(data, 3U, 1U) != 0U);
}
 
void ADAS_CAN_EncodeADASOutput(const AdasOutput_t *out, uint8_t data[8])
{
    memset(data, 0, 8U);
 
    set_u(data, 0U, 1U, out->acc_active ? 1U : 0U);
    set_u(data, 1U, 1U, out->lka_active ? 1U : 0U);
    set_u(data, 2U, 1U, out->lcc_active ? 1U : 0U);
    set_u(data, 3U, 1U, out->aeb_active ? 1U : 0U);
    set_u(data, 4U, 2U, out->acc_mode);
    set_u(data, 8U, 8U, out->target_speed_cmd_kph);
    set_u(data, 16U, 8U, out->throttle_request_pct);
    set_u(data, 24U, 8U, out->brake_request_pct);
    set_s(data, 32U, 16U, (int32_t)(out->steering_request_deg * 10.0f));
    set_u(data, 48U, 8U, out->set_speed_kph);
    set_u(data, 56U, 2U, (uint32_t)(Adas_ClampU8(out->gap_level, 1U, 4U) - 1U));
}
 
void ADAS_CAN_EncodeADASDebug(const AdasOutput_t *out, uint8_t data[8])
{
    memset(data, 0, 8U);
 
    set_u(data, 0U, 16U, (uint32_t)(Adas_ClampF(out->debug.ttc_s, 0.0f, 99.99f) * 100.0f));
    set_s(data, 16U, 16U, (int32_t)(Adas_ClampF(out->debug.lane_center_error_m, -5.0f, 5.0f) * 100.0f));
    set_s(data, 32U, 16U, (int32_t)(Adas_ClampF(out->debug.gap_error_m, -100.0f, 100.0f) * 100.0f));
    set_s(data, 48U, 16U, (int32_t)(Adas_ClampF(out->debug.speed_error_kph, -100.0f, 100.0f) * 100.0f));
}
 
void ADAS_CAN_EncodeADASStatus(const AdasOutput_t *out, uint8_t data[8])
{
    memset(data, 0, 8U);
 
    set_u(data, 0U, 8U, out->arbitration_source);
    set_u(data, 8U, 1U, out->acc_available ? 1U : 0U);
    set_u(data, 9U, 1U, out->lka_available ? 1U : 0U);
    set_u(data, 10U, 1U, out->lcc_available ? 1U : 0U);
    set_u(data, 11U, 1U, out->aeb_available ? 1U : 0U);
    set_u(data, 12U, 1U, out->driver_override_active ? 1U : 0U);
    set_u(data, 13U, 1U, out->safety_override_active ? 1U : 0U);
}
 
HAL_StatusTypeDef ADAS_CAN_Send(CAN_HandleTypeDef *hcan, uint16_t std_id, const uint8_t data[8])
{
    CAN_TxHeaderTypeDef tx_header;
    uint32_t tx_mailbox;
 
    tx_header.StdId = std_id;
    tx_header.ExtId = 0U;
    tx_header.IDE = CAN_ID_STD;
    tx_header.RTR = CAN_RTR_DATA;
    tx_header.DLC = 8U;
    tx_header.TransmitGlobalTime = DISABLE;
 
    return HAL_CAN_AddTxMessage(hcan, &tx_header, (uint8_t *)data, &tx_mailbox);
}
