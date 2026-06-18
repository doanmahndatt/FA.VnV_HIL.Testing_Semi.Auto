#ifndef ACC_H
#define ACC_H
 
#include "adas_types.h"
 
typedef struct
{
    bool standstill_hold;
} ACC_State_t;
 
void ACC_Init(ACC_State_t *state);
float ACC_GetDesiredGapM(uint8_t gap_level);
void ACC_Step(ACC_State_t *state,
              const AdasInput_t *in,
              const AdasCommandState_t *cmd,
              AdasFeatureRequest_t *req,
              AdasDebug_t *dbg);
 
#endif