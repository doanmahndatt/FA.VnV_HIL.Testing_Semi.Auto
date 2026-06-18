# Spec: ACC HIL Scenario-Owned Spawn and CAN Bridge Fix

## Objective
ScenarioRunner owns actor creation from the XOSC file. Each scenario declares and positions EV; target scenarios also declare and position TV. Scenario Init does not set EV/TV speed; vehicle speed, ACC set speed, and GAP monitoring come from the STM32/DUT CAN output. The bridge only attaches to existing `role_name=ev/tv` actors and decodes DUT `0x400..0x402` outputs according to firmware v1.1.
For target-vehicle scenarios, TV receives its scenario-declared speed from a Story event (`tv_start_speed`) before the first lane-change action; this is not an Init speed override.

## Tech Stack
Python 3.10+, CARLA 0.9.16 Python API, python-can, ScenarioRunner, pytest.

## Commands
Test: `python -m pytest tests -q`
Syntax: `python -m py_compile carla_can_bridge.py test_runner_ws.py hud.py signal_logger.py scenario_runner\srunner\scenarios\open_scenario.py`

## Project Structure
`carla_can_bridge.py` -> CARLA to CAN bridge, scenario actor attach, TV discovery, CAN encode/decode.
`test_runner_ws.py` -> WebSocket orchestrator for CARLA world reload, ScenarioRunner process, bridge process.
`hil_v2_scenarios/` -> OpenSCENARIO files, each scenario declares EV; target scenarios also declare TV.
`hud.py` -> ACC/HIL monitor.
`tests/` -> regression tests for runner command construction, bridge spawn ownership, and CAN behavior.
`ecu_firmware_dbc core/` -> firmware and DBC reference for CAN IDs and bit layout.

## Testing Strategy
Use pytest unit tests with mocked CARLA/python-can modules. Tests cover:
- Current XOSC files declare EV and runner does not add `--waitForEgo` by default.
- `--waitForEgo` is explicit opt-in through `SR_WAIT_FOR_EGO=1`.
- Bridge attach path no longer contains EV spawn logic.
- Bridge CAN pack/decode follows firmware v1.1 IDs and scaling.
- GAP and SetSpeed are exposed in `0x400` for HUD monitoring.
- Scenario Init does not set EV or TV speed with `SpeedAction`; STM32/DUT output is the source for ACC speed/GAP state.
- TV cut-in/cut-out scenarios command TV speed before lane-change and use CARLA Town03 road 3 topology: cut-in from lane `-1` to EV lane `-2` is `RelativeTargetLane=-1`; cut-out back to lane `-1` is `RelativeTargetLane=1`.
- CAN `0x300 DriverCommand` does not overwrite STM32 button-owned set speed or GAP.
- XOSC action nodes stay schema-valid: one direct action child per `<Action>`.

## Boundaries
- Always: Keep CAN IDs aligned with `ecu_firmware_dbc core/firmware/adas_can.h`.
- Ask first: Firmware behavior changes outside button/CAN reporting paths.
- Never: Spawn EV from the bridge or start TV before EV through runner-side ordering hacks.

## Success Criteria
- `hil_v2_scenarios/*.xosc` declare `ScenarioObject name="ev"` and initialize it in `<Init>`.
- `hil_v2_scenarios/*.xosc` do not initialize EV or TV speed in `<Init>`.
- TV scenarios start TV motion through Story speed actions before the first lane-change.
- Firmware-owned `set_speed_kph` and `gap_level` are reflected in `0x400` and HUD.
- Bridge/report logs preserve raw `0x400` bytes so DUT payload issues can be separated from decode/HUD issues.
- If a flashed DUT leaves `SetSpeedCmd`/`GapLevel` raw monitor fields empty, HUD uses effective ACC state: `TargetSpeedCmd` as SetSpeed while ACC is active, and inferred GAP from `TargetVehicle + ADASDebug.gap_error` when a lead vehicle is present. Raw fields remain logged as `raw_set`/`raw_gap`.
- `test_runner_ws.py` starts ScenarioRunner before the bridge and does not pass `--waitForEgo` unless explicitly requested.
- `test_runner_ws.py` launches the canonical root `carla_can_bridge.py` by default; legacy versioned bridge scripts are not auto-selected.
- `carla_can_bridge.py` attaches to ScenarioRunner actors and does not call CARLA spawn APIs for EV.
- ScenarioRunner does not attach its default `NpcVehicleControl` to bridge-owned EV, so STM32/CAN remains the only EV control source.
- HUD ACC INFO uses `Mode: ACC/OFF`; `SetSpeed` and `GAP` are displayed as ACC sub-functions, not modes.
- Tests and syntax checks pass locally.
