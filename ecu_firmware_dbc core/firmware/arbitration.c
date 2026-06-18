#include "arbitration.h"
#include <string.h>
#include <math.h>
 
void Arbitration_Resolve(const AdasInput_t *in,
                         const AdasFeatureRequest_t *acc_req,
                         const AdasFeatureRequest_t *lka_req,
                         const AdasFeatureRequest_t *lcc_req,
                         const AdasFeatureRequest_t *aeb_req,
                         AdasOutput_t *out)
{
    bool brake_override;
    bool steer_override;
    uint8_t source = ADAS_ARB_NONE;
 
    memset(out, 0, sizeof(*out));
    out->acc_mode = ACC_MODE_OFF;
 
    out->acc_available = acc_req->available;
    out->lka_available = lka_req->available;
    out->lcc_available = lcc_req->available;
    out->aeb_available = aeb_req->available;
 
    brake_override = (in->brake_pedal_pct > ADAS_BRAKE_OVERRIDE_PCT);
    steer_override = (fabsf(in->driver_steering_torque_nm) > ADAS_STEERING_OVERRIDE_NM);
 
    out->driver_override_active = (brake_override || steer_override);
 
    if (brake_override)
    {
        source = ADAS_ARB_DRIVER_BRAKE;
    }
    else if (aeb_req->active)
    {
        out->aeb_active = true;
        out->acc_mode = ACC_MODE_OFF;
        out->throttle_request_pct = 0U;
        out->brake_request_pct = aeb_req->brake_request_pct;
        out->safety_override_active = true;
        source = ADAS_ARB_AEB;
    }
    else if (acc_req->active)
    {
        out->acc_active = true;
        out->acc_mode = acc_req->acc_mode;
        out->target_speed_cmd_kph = acc_req->target_speed_cmd_kph;
        out->throttle_request_pct = acc_req->throttle_request_pct;
        out->brake_request_pct = acc_req->brake_request_pct;
        source = ADAS_ARB_ACC;
    }
 
    if (steer_override)
    {
        if (source == ADAS_ARB_NONE)
        {
            source = ADAS_ARB_DRIVER_STEER;
        }
    }
    else if (lcc_req->active)
    {
        out->lcc_active = true;
        out->steering_request_deg = lcc_req->steering_request_deg;
 
        if ((source == ADAS_ARB_NONE) || (source == ADAS_ARB_ACC))
        {
            source = ADAS_ARB_LCC;
        }
    }
    else if (lka_req->active)
    {
        out->lka_active = true;
        out->steering_request_deg = lka_req->steering_request_deg;
 
        if (source == ADAS_ARB_NONE)
        {
            source = ADAS_ARB_LKA;
        }
    }
 
    if (out->lcc_active)
    {
        out->lka_active = false;
    }
 
    out->arbitration_source = source;
}