#include "aeb.h"
#include <string.h>
 
void AEB_Init(AEB_State_t *state)
{
    memset(state, 0, sizeof(*state));
}
 
void AEB_Step(AEB_State_t *state,
              const AdasInput_t *in,
              const AdasCommandState_t *cmd,
              AdasFeatureRequest_t *req,
              AdasDebug_t *dbg)
{
    float closing_speed_mps;
    float ttc_s;
 
    (void)state;
    memset(req, 0, sizeof(*req));
 
    req->available = (in->vehicle_fresh && in->tv_fresh);
    dbg->ttc_s = 99.99f;
 
    if ((!req->available) || (!cmd->aeb_enable) || (!in->tv_present))
    {
        return;
    }
 
    /* TV_RelSpeed = TV - Ego, closing when negative */
    closing_speed_mps = (-in->tv_rel_speed_kph) / 3.6f;
 
    if (closing_speed_mps <= 0.1f)
    {
        return;
    }
 
    ttc_s = in->tv_distance_m / closing_speed_mps;
    dbg->ttc_s = Adas_ClampF(ttc_s, 0.0f, 99.99f);
 
    if (ttc_s < 3.0f)
    {
        req->active = true;
        req->throttle_request_pct = 0U;
 
        if (ttc_s < 1.0f)      req->brake_request_pct = 100U;
        else if (ttc_s < 1.5f) req->brake_request_pct = 80U;
        else if (ttc_s < 2.0f) req->brake_request_pct = 60U;
        else if (ttc_s < 2.5f) req->brake_request_pct = 40U;
        else                   req->brake_request_pct = 25U;
    }
}