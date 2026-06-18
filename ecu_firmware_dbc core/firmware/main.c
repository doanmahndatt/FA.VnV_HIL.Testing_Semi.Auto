#include "main.h"
#include "can.h"
#include "gpio.h"
#include "adas_controller.h"
 
ADAS_Controller_t g_adas;
 
int main(void)
{
    uint32_t t20 = 0U;
    uint32_t t50 = 0U;
    uint32_t t100 = 0U;
 
    HAL_Init();
    SystemClock_Config();
 
    MX_GPIO_Init();
    MX_CAN_Init();
 
    ADAS_Controller_Init(&g_adas, &hcan);
 
    while (1)
    {
        uint32_t now = HAL_GetTick();
 
        if ((now - t20) >= 20U)
        {
            t20 = now;
            ADAS_Controller_Task20ms(&g_adas);
        }
 
        if ((now - t50) >= 50U)
        {
            t50 = now;
            ADAS_Controller_Task50ms(&g_adas);
        }
 
        if ((now - t100) >= 100U)
        {
            t100 = now;
            ADAS_Controller_Task100ms(&g_adas);
        }
    }
}