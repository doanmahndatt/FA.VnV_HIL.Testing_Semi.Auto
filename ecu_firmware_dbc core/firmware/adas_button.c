#include "adas_buttons.h"
#include <string.h>
 
static void buttons_gpio_init(void)
{
    GPIO_InitTypeDef gpio = {0};

    __HAL_RCC_GPIOA_CLK_ENABLE();
    __HAL_RCC_GPIOB_CLK_ENABLE();
    __HAL_RCC_GPIOC_CLK_ENABLE();

    gpio.Mode = GPIO_MODE_INPUT;
    gpio.Pull = GPIO_NOPULL;

    gpio.Pin = GPIO_PIN_0 | GPIO_PIN_3 | GPIO_PIN_6;
    HAL_GPIO_Init(GPIOA, &gpio);

    gpio.Pin = GPIO_PIN_1;
    HAL_GPIO_Init(GPIOB, &gpio);

    gpio.Pin = GPIO_PIN_13;
    HAL_GPIO_Init(GPIOC, &gpio);
}

static bool button_pressed_event(ButtonDebounce_t *ctx, GPIO_TypeDef *port, uint16_t pin)
{
    uint8_t raw_state = (HAL_GPIO_ReadPin(port, pin) == GPIO_PIN_SET) ? 1U : 0U;
 
    if (ctx->initialized == 0U)
    {
        ctx->initialized = 1U;
        ctx->idle_state = raw_state;
        ctx->stable_state = raw_state;
        ctx->debounce_cnt = 0U;
        return false;
    }

    if (raw_state == ctx->stable_state)
    {
        ctx->debounce_cnt = 0U;
        return false;
    }
 
    ctx->debounce_cnt++;
    if (ctx->debounce_cnt >= 2U)
    {
        ctx->debounce_cnt = 0U;
        ctx->stable_state = raw_state;
        return (ctx->stable_state != ctx->idle_state);
    }
 
    return false;
}
 
void AdasButtons_Init(AdasButtons_t *ctx)
{
    buttons_gpio_init();
    memset(ctx, 0, sizeof(*ctx));
}
 
void AdasButtons_Poll(AdasButtons_t *ctx, AdasCommandState_t *cmd)
{
    if (button_pressed_event(&ctx->acc_toggle, GPIOA, GPIO_PIN_3))
    {
        cmd->acc_enable = !cmd->acc_enable;
    }
 
    if (button_pressed_event(&ctx->speed_up, GPIOC, GPIO_PIN_13))
    {
        cmd->set_speed_kph = Adas_ClampU8((int32_t)cmd->set_speed_kph + 1, 1U, 200U);
    }
 
    if (button_pressed_event(&ctx->speed_down, GPIOA, GPIO_PIN_0))
    {
        cmd->set_speed_kph = Adas_ClampU8((int32_t)cmd->set_speed_kph - 1, 1U, 200U);
    }
 
    if (button_pressed_event(&ctx->gap_up, GPIOB, GPIO_PIN_1))
    {
        cmd->gap_level = Adas_ClampU8((int32_t)cmd->gap_level + 1, 1U, 4U);
    }
 
    if (button_pressed_event(&ctx->gap_down, GPIOA, GPIO_PIN_6))
    {
        cmd->gap_level = Adas_ClampU8((int32_t)cmd->gap_level - 1, 1U, 4U);
    }
}
