#ifndef ADAS_CAN_H
#define ADAS_CAN_H
 
#include "main.h"
#include "can.h"
#include "adas_types.h"
 
#define CAN_ID_VEHICLE_STATE   0x100U
#define CAN_ID_TARGET_VEHICLE  0x101U
#define CAN_ID_LANE_MODEL      0x102U
#define CAN_ID_DRIVER_STATE    0x103U
#define CAN_ID_DRIVER_COMMAND  0x300U
 
#define CAN_ID_ADAS_OUTPUT     0x400U
#define CAN_ID_ADAS_DEBUG      0x401U
#define CAN_ID_ADAS_STATUS     0x402U
 
void ADAS_CAN_DecodeVehicleState(const uint8_t data[8], AdasInput_t *in);
void ADAS_CAN_DecodeTargetVehicle(const uint8_t data[8], AdasInput_t *in);
void ADAS_CAN_DecodeLaneModel(const uint8_t data[8], AdasInput_t *in);
void ADAS_CAN_DecodeDriverState(const uint8_t data[8], AdasInput_t *in);
void ADAS_CAN_DecodeDriverCommand(const uint8_t data[8], AdasCommandState_t *cmd);
 
void ADAS_CAN_EncodeADASOutput(const AdasOutput_t *out, uint8_t data[8]);
void ADAS_CAN_EncodeADASDebug(const AdasOutput_t *out, uint8_t data[8]);
void ADAS_CAN_EncodeADASStatus(const AdasOutput_t *out, uint8_t data[8]);
 
HAL_StatusTypeDef ADAS_CAN_Send(CAN_HandleTypeDef *hcan, uint16_t std_id, const uint8_t data[8]);
 
#endif