#ifndef ARBITRATION_H
#define ARBITRATION_H
 
#include "adas_types.h"
 
void Arbitration_Resolve(const AdasInput_t *in,
                         const AdasFeatureRequest_t *acc_req,
                         const AdasFeatureRequest_t *lka_req,
                         const AdasFeatureRequest_t *lcc_req,
                         const AdasFeatureRequest_t *aeb_req,
                         AdasOutput_t *out);
 
#endif