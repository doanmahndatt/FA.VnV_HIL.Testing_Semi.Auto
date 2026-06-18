#ifndef AEB_H
#define AEB_H
 
#include "adas_types.h"
 
typedef struct
{
    uint8_t reserved;
} AEB_State_t;
 
void AEB_Init(AEB_State_t *state);
void AEB_Step(AEB_State_t *state,
              const AdasInput_t *in,
              const AdasCommandState_t *cmd,
              AdasFeatureRequest_t *req,
              AdasDebug_t *dbg);
 
#endif