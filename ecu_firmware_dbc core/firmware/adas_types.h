#ifndef ADAS_TYPES_H
#define ADAS_TYPES_H
 
#include <stdint.h>
#include <stdbool.h>
 
#define ADAS_TV_TIMEOUT_MS             100U
#define ADAS_LANE_TIMEOUT_MS           100U
#define ADAS_VEHICLE_TIMEOUT_MS        100U
#define ADAS_DRIVER_TIMEOUT_MS         100U
 
#define ADAS_MIN_LANE_RADIUS_M         150.0f
#define ADAS_BRAKE_OVERRIDE_PCT        5U
#define ADAS_ACCEL_RESUME_PCT          5U
#define ADAS_STEERING_OVERRIDE_NM      2.0f
 
#define ADAS_DEFAULT_SET_SPEED_KPH     60U
#define ADAS_DEFAULT_GAP_LEVEL         2U
 
typedef enum
{
    ADAS_ARB_NONE = 0,
    ADAS_ARB_DRIVER_BRAKE = 1,
    ADAS_ARB_AEB = 2,
    ADAS_ARB_DRIVER_STEER = 3,
    ADAS_ARB_LCC = 4,
    ADAS_ARB_LKA = 5,
    ADAS_ARB_ACC = 6,
    ADAS_ARB_DRIVER_CMD = 7
} AdasArbitrationSource_t;
 
typedef enum
{
    ACC_MODE_OFF = 0,
    ACC_MODE_SPEED = 1,
    ACC_MODE_GAP = 2,
    ACC_MODE_STANDSTILL = 3
} AccMode_t;
 
typedef struct
{
    bool acc_enable;
    bool lka_enable;
    bool lcc_enable;
    bool aeb_enable;
    uint8_t set_speed_kph;
    uint8_t gap_level; /* internal representation: 1..4 */
} AdasCommandState_t;
 
typedef struct
{
    float vehicle_speed_kph;
    float steering_angle_deg;
    float yaw_rate_deg_s;
 
    bool  tv_present;
    float tv_distance_m;
    float tv_rel_speed_kph;
 
    float lane_offset_m;
    float lane_radius_m;
    bool  lane_valid;
 
    uint8_t brake_pedal_pct;
    uint8_t accelerator_pedal_pct;
    float driver_steering_torque_nm;
 
    bool vehicle_fresh;
    bool tv_fresh;
    bool lane_fresh;
    bool driver_fresh;
} AdasInput_t;
 
typedef struct
{
    bool available;
    bool active;
    uint8_t acc_mode;
    uint8_t target_speed_cmd_kph;
    uint8_t throttle_request_pct;
    uint8_t brake_request_pct;
    float steering_request_deg;
} AdasFeatureRequest_t;
 
typedef struct
{
    float ttc_s;
    float lane_center_error_m;
    float gap_error_m;
    float speed_error_kph;
} AdasDebug_t;
 
typedef struct
{
    bool acc_active;
    bool lka_active;
    bool lcc_active;
    bool aeb_active;
 
    uint8_t acc_mode;
    uint8_t target_speed_cmd_kph;
    uint8_t throttle_request_pct;
    uint8_t brake_request_pct;
    float steering_request_deg;
    uint8_t set_speed_kph;
    uint8_t gap_level;
 
    uint8_t arbitration_source;
 
    bool acc_available;
    bool lka_available;
    bool lcc_available;
    bool aeb_available;
 
    bool driver_override_active;
    bool safety_override_active;
 
    AdasDebug_t debug;
} AdasOutput_t;
 
static inline float Adas_ClampF(float x, float min_v, float max_v)
{
    if (x < min_v) return min_v;
    if (x > max_v) return max_v;
    return x;
}
 
static inline uint8_t Adas_ClampU8(int32_t x, uint8_t min_v, uint8_t max_v)
{
    if (x < (int32_t)min_v) return min_v;
    if (x > (int32_t)max_v) return max_v;
    return (uint8_t)x;
}
