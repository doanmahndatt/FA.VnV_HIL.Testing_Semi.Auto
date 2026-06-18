#include "acc.h"
#include <string.h>
 
void ACC_Init(ACC_State_t *state)
{
    memset(state, 0, sizeof(*state));
}
 
float ACC_GetDesiredGapM(uint8_t gap_level)
{
    switch (gap_level)
    {
        case 1: return 3.0f;
        case 2: return 5.0f;
        case 3: return 7.0f;
        case 4: return 10.0f;
        default: return 5.0f;
    }
}
 
void ACC_Step(ACC_State_t *state,
              const AdasInput_t *in,
              const AdasCommandState_t *cmd,
              AdasFeatureRequest_t *req,
              AdasDebug_t *dbg)
{
    float desired_gap_m;
    float target_speed_f;
    float overspeed_kph;
    float throttle_f;
 
    memset(req, 0, sizeof(*req));
    req->acc_mode = ACC_MODE_OFF;
 
    req->available = (in->vehicle_fresh && in->driver_fresh && in->tv_fresh);
 
    dbg->gap_error_m = 0.0f;
    dbg->speed_error_kph = 0.0f;
 
    if ((!req->available) || (!cmd->acc_enable))
    {
        state->standstill_hold = false;
        return;
    }
 
    req->active = true;
    desired_gap_m = ACC_GetDesiredGapM(cmd->gap_level);
 
    if (in->tv_present)
    {
        dbg->gap_error_m = in->tv_distance_m - desired_gap_m;
 
        if ((in->vehicle_speed_kph < 1.0f) && (in->tv_distance_m <= (desired_gap_m + 0.5f)))
        {
            state->standstill_hold = true;
        }
 
        if (state->standstill_hold)
        {
            if (in->accelerator_pedal_pct > ADAS_ACCEL_RESUME_PCT)
            {
                state->standstill_hold = false;
            }
            else
            {
                req->acc_mode = ACC_MODE_STANDSTILL;
                req->target_speed_cmd_kph = 0U;
                req->throttle_request_pct = 0U;
                req->brake_request_pct = 30U;
                dbg->speed_error_kph = -in->vehicle_speed_kph;
                return;
            }
        }
 
        req->acc_mode = ACC_MODE_GAP;
        target_speed_f = in->vehicle_speed_kph + (2.0f * dbg->gap_error_m);
        target_speed_f = Adas_ClampF(target_speed_f, 0.0f, (float)cmd->set_speed_kph);
        req->target_speed_cmd_kph = (uint8_t)(target_speed_f + 0.5f);
 
        dbg->speed_error_kph = (float)req->target_speed_cmd_kph - in->vehicle_speed_kph;
 
        if (dbg->gap_error_m < 0.0f)
        {
            float closing_kph = (-in->tv_rel_speed_kph);
            float brake_f = (-dbg->gap_error_m * 12.0f) +
                            (Adas_ClampF(closing_kph, 0.0f, 50.0f) * 1.2f);
 
            req->brake_request_pct = Adas_ClampU8((int32_t)(brake_f + 0.5f), 0U, 80U);
            req->throttle_request_pct = 0U;
        }
        else if (dbg->speed_error_kph > 0.5f)
        {
            throttle_f = (dbg->speed_error_kph * 5.0f) + (dbg->gap_error_m * 2.0f);
            req->throttle_request_pct = Adas_ClampU8((int32_t)(throttle_f + 0.5f), 0U, 60U);
        }
    }
    else
    {
        state->standstill_hold = false;
        req->acc_mode = ACC_MODE_SPEED;
        req->target_speed_cmd_kph = cmd->set_speed_kph;
 
        dbg->speed_error_kph = (float)req->target_speed_cmd_kph - in->vehicle_speed_kph;
 
        if (dbg->speed_error_kph > 0.5f)
        {
            throttle_f = dbg->speed_error_kph * 5.0f;
            req->throttle_request_pct = Adas_ClampU8((int32_t)(throttle_f + 0.5f), 0U, 60U);
        }
 
        overspeed_kph = in->vehicle_speed_kph - (float)cmd->set_speed_kph;
        if (overspeed_kph > 1.0f)
        {
            float brake_f = overspeed_kph * 8.0f;
            req->brake_request_pct = Adas_ClampU8((int32_t)(brake_f + 0.5f), 0U, 35U);
            req->throttle_request_pct = 0U;
        }
    }
 
    if (req->brake_request_pct > 0U)
    {
        req->throttle_request_pct = 0U;
    }
}