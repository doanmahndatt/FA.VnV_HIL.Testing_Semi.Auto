#include "lka.h"
#include <string.h>
#include <math.h>
 
void LKA_Init(LKA_State_t *state)
{
    memset(state, 0, sizeof(*state));
}
 
void LKA_Step(LKA_State_t *state,
              const AdasInput_t *in,
              const AdasCommandState_t *cmd,
              AdasFeatureRequest_t *req,
              AdasDebug_t *dbg)
{
    float steer_cmd;
 
    (void)state;
    memset(req, 0, sizeof(*req));
 
    req->available = (in->vehicle_fresh &&
                      in->lane_fresh &&
                      in->lane_valid &&
                      (in->lane_radius_m >= ADAS_MIN_LANE_RADIUS_M));
 
    dbg->lane_center_error_m = in->lane_offset_m;
 
    if ((!req->available) || (!cmd->lka_enable))
    {
        return;
    }
 
    if (fabsf(in->lane_offset_m) < 0.15f)
    {
        return;
    }
 
    req->active = true;
 
    steer_cmd = (-25.0f * in->lane_offset_m) - (0.8f * in->yaw_rate_deg_s);
    req->steering_request_deg = Adas_ClampF(steer_cmd, -120.0f, 120.0f);
}