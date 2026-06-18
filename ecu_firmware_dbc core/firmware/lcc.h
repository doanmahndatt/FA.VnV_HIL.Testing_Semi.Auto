#ifndef LCC_H
#define LCC_H
 
#include "adas_types.h"
 
typedef struct
{
    uint8_t reserved;
} LCC_State_t;
 
void LCC_Init(LCC_State_t *state);
void LCC_Step(LCC_State_t *state,
              const AdasInput_t *in,
              const AdasCommandState_t *cmd,
              AdasFeatureRequest_t *req,
              AdasDebug_t *dbg);
 
#endif