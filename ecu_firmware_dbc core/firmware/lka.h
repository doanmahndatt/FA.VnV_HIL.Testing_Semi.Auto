#ifndef LKA_H
#define LKA_H
 
#include "adas_types.h"
 
typedef struct
{
    uint8_t reserved;
} LKA_State_t;
 
void LKA_Init(LKA_State_t *state);
void LKA_Step(LKA_State_t *state,
              const AdasInput_t *in,
              const AdasCommandState_t *cmd,
              AdasFeatureRequest_t *req,
              AdasDebug_t *dbg);
 
#endif