#include "lcc.h"
#include <string.h>
 
void LCC_Init(LCC_State_t *state)
{
    memset(state, 0, sizeof(*state));
}
 
void LCC_Step(LCC_State_t *state,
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
 
    if ((!req->available) || (!cmd->lcc_enable))
    {
        return;
    }
 
    req->active = true;
 
    steer_cmd = (-35.0f * in->lane_offset_m) - (1.0f * in->yaw_rate_deg_s);
    req->steering_request_deg = Adas_ClampF(steer_cmd, -120.0f, 120.0f);
}