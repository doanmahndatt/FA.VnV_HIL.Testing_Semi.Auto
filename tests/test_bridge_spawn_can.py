import importlib
import sys
import types
import xml.etree.ElementTree as ET
from pathlib import Path


def import_bridge_with_stubs():
    sys.modules.pop("carla_can_bridge", None)
    sys.modules["carla"] = types.SimpleNamespace(
        Client=object,
        VehicleControl=object,
        Location=object,
        Rotation=object,
        Transform=object,
        LaneType=types.SimpleNamespace(Driving=1),
    )
    sys.modules["can"] = types.SimpleNamespace(Bus=object, Message=object)
    return importlib.import_module("carla_can_bridge")


def test_current_xosc_declares_ev_and_runner_does_not_wait_by_default():
    from test_runner_ws import (
        build_scenario_runner_cmd,
        xosc_declares_ego_vehicle,
        xosc_declares_scenario_object,
    )

    xosc = Path("hil_v2_scenarios/acc_scs_001.xosc")

    assert xosc_declares_scenario_object(xosc, "ev")
    assert xosc_declares_scenario_object(xosc, "tv")
    assert xosc_declares_ego_vehicle(xosc)
    cmd = build_scenario_runner_cmd(xosc)

    assert "--openscenario" in cmd
    assert "--waitForEgo" not in cmd
    assert "--timeout" in cmd


def test_wait_for_ego_is_explicit_opt_in(tmp_path, monkeypatch):
    from test_runner_ws import build_scenario_runner_cmd, xosc_declares_ego_vehicle

    xosc = tmp_path / "with_ego.xosc"
    xosc.write_text(
        """<?xml version="1.0"?>
<OpenSCENARIO>
  <Entities>
    <ScenarioObject name="hero">
      <Vehicle name="vehicle.tesla.model3" vehicleCategory="car">
        <Properties><Property name="type" value="ego_vehicle"/></Properties>
      </Vehicle>
    </ScenarioObject>
  </Entities>
</OpenSCENARIO>
""",
        encoding="utf-8",
    )

    assert xosc_declares_ego_vehicle(xosc)
    assert "--waitForEgo" not in build_scenario_runner_cmd(xosc)

    monkeypatch.setenv("SR_WAIT_FOR_EGO", "1")
    assert "--waitForEgo" in build_scenario_runner_cmd(xosc)


def test_runner_starts_bridge_without_actor_readiness_gate():
    runner_src = Path("test_runner_ws.py").read_text(encoding="utf-8")

    assert "Waiting for ScenarioRunner actors" not in runner_src
    assert "wait_for_scenario_actors(expected_roles" not in runner_src
    assert 'bridge_env["EXPECT_TV"]' in runner_src


def test_runner_does_not_auto_select_legacy_versioned_bridge():
    runner_src = Path("test_runner_ws.py").read_text(encoding="utf-8")

    bridge_selection = runner_src.split("# Step 1: choose the canonical bridge", 1)[1].split(
        "# Step 2: ScenarioRunner", 1
    )[0]

    assert "carla_can_bridge_v*.py" not in bridge_selection
    assert 'SCRIPT_DIR / "carla_can_bridge.py"' in bridge_selection
    assert "append(_env_bridge)" in bridge_selection
    assert "Spawning EV via CARLA API" not in Path("carla_can_bridge.py").read_text(encoding="utf-8")


def test_runner_stays_alive_after_batch_until_ctrl_c():
    runner_src = Path("test_runner_ws.py").read_text(encoding="utf-8")

    assert "await asyncio.Future()" in runner_src
    assert "_server_stop" not in runner_src
    assert "set_result" not in runner_src
    assert "await _server_stop" not in runner_src


def test_open_scenario_waits_for_stop_trigger_before_finishing_act():
    open_scenario_src = Path("scenario_runner/srunner/scenarios/open_scenario.py").read_text(encoding="utf-8")

    assert 'name="Maneuver + EndConditions Group")' in open_scenario_src
    assert "policy=py_trees.common.ParallelPolicy.SUCCESS_ON_ALL, name=\"Maneuver + EndConditions Group\"" in (
        open_scenario_src
    )
    assert "policy=py_trees.common.ParallelPolicy.SUCCESS_ON_ONE, name=\"Maneuver + EndConditions Group\"" not in (
        open_scenario_src
    )


def test_bridge_attaches_to_scenario_actors_instead_of_spawning_ev():
    bridge_src = Path("carla_can_bridge.py").read_text(encoding="utf-8")

    assert "spawn_actor(bp" not in bridge_src
    assert "Spawning EV via CARLA API" not in bridge_src
    assert "Waiting for scenario actors" in bridge_src


def test_open_scenario_keeps_bridge_owned_ev_out_of_default_controller():
    open_scenario_src = Path("scenario_runner/srunner/scenarios/open_scenario.py").read_text(encoding="utf-8")

    assert 'bridge_owned_ev = actor.rolename == "ev"' in open_scenario_src
    assert "controller_atomic is None and not bridge_owned_ev" in open_scenario_src
    assert "if controller_atomic is not None:" in open_scenario_src


def test_bridge_apply_log_shows_command_and_actual_control():
    bridge_src = Path("carla_can_bridge.py").read_text(encoding="utf-8")

    assert "BRIDGE_BUILD_ID" in bridge_src
    assert "[BRIDGE] Script:" in bridge_src
    assert "cmd_thr=" in bridge_src
    assert "actual_thr=" in bridge_src
    assert "cmd_brk=" in bridge_src
    assert "actual_brk=" in bridge_src


def test_can_mapping_matches_firmware_v1_1():
    bridge = import_bridge_with_stubs()

    vehicle_state = bridge.pack_vehicle_state(
        vehicle_speed_kph=12.3,
        steering_angle_deg=-4.5,
        yaw_rate_deg_s=1.25,
    )
    assert bridge.get_u(vehicle_state, 0, 16) == 123
    assert bridge.get_s(vehicle_state, 16, 16) == -45
    assert bridge.get_s(vehicle_state, 32, 16) == 125

    target_state = bridge.pack_target_vehicle(
        tv_present=True,
        tv_distance_m=24.9,
        tv_rel_speed_kph=-3.2,
    )
    assert bridge.get_u(target_state, 0, 1) == 1
    assert bridge.get_u(target_state, 1, 15) == 249
    assert bridge.get_s(target_state, 16, 16) == -32

    output = bytearray(8)
    bridge.set_u(output, 0, 1, 1)
    bridge.set_u(output, 3, 1, 1)
    bridge.set_u(output, 4, 2, 2)
    bridge.set_u(output, 8, 8, 60)
    bridge.set_u(output, 16, 8, 55)
    bridge.set_u(output, 24, 8, 7)
    bridge.set_s(output, 32, 16, -35)
    bridge.set_u(output, 48, 8, 80)
    bridge.set_u(output, 56, 2, 2)

    decoded = bridge.decode_adas_output(output)
    assert decoded["acc_active"] is True
    assert decoded["aeb_active"] is True
    assert decoded["acc_mode"] == 2
    assert decoded["target_speed_cmd"] == 60
    assert decoded["throttle_request_pct"] == 55
    assert decoded["brake_request_pct"] == 7
    assert decoded["steering_request_deg"] == -3.5
    assert decoded["set_speed_cmd"] == 80
    assert decoded["gap_raw"] == 2
    assert decoded["gap_level"] == 3
    assert bridge._fmt_can_data(output) == "29 3C 37 07 DD FF 50 02"


def test_bridge_maps_effective_set_speed_and_infers_gap_from_debug_when_raw_fields_are_empty():
    bridge = import_bridge_with_stubs()

    output = {
        "acc_active": True,
        "target_speed_cmd": 35,
        "set_speed_cmd": 0,
    }

    assert bridge.effective_set_speed_cmd(output) == 35
    assert bridge.effective_set_speed_cmd({**output, "set_speed_cmd": 60}) == 60
    assert bridge.effective_set_speed_cmd({**output, "acc_active": False}) == 0
    assert bridge.infer_gap_level(tv_distance_m=42.4, gap_error_m=37.4, fallback=1) == 2
    assert bridge.infer_gap_level(tv_distance_m=42.4, gap_error_m=32.4, fallback=1) == 4
    assert bridge.infer_gap_level(tv_distance_m=42.4, gap_error_m=11.0, fallback=3) == 3


def test_dbc_ids_match_firmware_v1_1():
    dbc = Path("ecu_firmware_dbc core/adas_v1.1.dbc").read_text(encoding="utf-8")

    assert "BO_ 256 VehicleState" in dbc
    assert "BO_ 257 TargetVehicle" in dbc
    assert "BO_ 258 LaneModel" in dbc
    assert "BO_ 259 DriverState" in dbc
    assert "BO_ 768 DriverCommand" in dbc
    assert "BO_ 1024 ADASOutput" in dbc
    assert "BO_ 1025 ADASDebug" in dbc
    assert "BO_ 1026 ADASStatus" in dbc
    assert "SG_ SetSpeedCmd       : 48|8@1+" in dbc
    assert "SG_ GapLevel          : 56|2@1+" in dbc


def test_buttons_calibrate_idle_state_instead_of_hardcoded_active_low():
    button_c = Path("ecu_firmware_dbc core/firmware/adas_button.c").read_text(encoding="utf-8")
    button_h = Path("ecu_firmware_dbc core/firmware/adas_button.h").read_text(encoding="utf-8")

    assert "idle_state" in button_h
    assert "stable_state" in button_h
    assert "ctx->idle_state = raw_state" in button_c
    assert "ctx->stable_state != ctx->idle_state" in button_c
    assert "GPIO_PIN_RESET) ? 1U : 0U" not in button_c


def test_gap_button_pins_are_configured_and_headers_are_buildable():
    button_c = Path("ecu_firmware_dbc core/firmware/adas_button.c").read_text(encoding="utf-8")

    assert "HAL_GPIO_Init(GPIOB, &gpio)" in button_c
    assert "GPIO_PIN_1" in button_c
    assert "GPIO_PIN_6" in button_c
    assert Path("ecu_firmware_dbc core/firmware/adas_buttons.h").exists()
    assert Path("ecu_firmware_dbc core/firmware/adas_controller.h").exists()


def test_can_driver_command_does_not_override_stm32_speed_or_gap_buttons():
    can_c = Path("ecu_firmware_dbc core/firmware/adas_can.c").read_text(encoding="utf-8")
    decode_fn = can_c.split("void ADAS_CAN_DecodeDriverCommand", 1)[1].split(
        "void ADAS_CAN_EncodeADASOutput", 1
    )[0]

    assert "cmd->acc_enable" in decode_fn
    assert "cmd->set_speed_kph" not in decode_fn
    assert "cmd->gap_level" not in decode_fn


def test_firmware_reports_button_owned_set_speed_and_gap_on_adas_output():
    types_h = Path("ecu_firmware_dbc core/firmware/adas_types.h").read_text(encoding="utf-8")
    controller_c = Path("ecu_firmware_dbc core/firmware/adas_controller.c").read_text(encoding="utf-8")
    button_c = Path("ecu_firmware_dbc core/firmware/adas_button.c").read_text(encoding="utf-8")
    can_c = Path("ecu_firmware_dbc core/firmware/adas_can.c").read_text(encoding="utf-8")

    assert "#define ADAS_DEFAULT_SET_SPEED_KPH     60U" in types_h
    assert "#define ADAS_DEFAULT_GAP_LEVEL         2U" in types_h
    assert "ctrl->cmd.set_speed_kph = ADAS_DEFAULT_SET_SPEED_KPH;" in controller_c
    assert "ctrl->cmd.gap_level = ADAS_DEFAULT_GAP_LEVEL;" in controller_c
    assert "ctrl->cmd.set_speed_kph = Adas_ClampU8(ctrl->cmd.set_speed_kph, 1U, 200U);" in controller_c
    assert "Adas_ClampU8((int32_t)cmd->set_speed_kph + 1, 1U, 200U)" in button_c
    assert "Adas_ClampU8((int32_t)cmd->set_speed_kph - 1, 1U, 200U)" in button_c
    assert "ctrl->out.set_speed_kph = ctrl->cmd.set_speed_kph;" in controller_c
    assert "ctrl->out.gap_level = ctrl->cmd.gap_level;" in controller_c
    assert "set_u(data, 48U, 8U, out->set_speed_kph);" in can_c
    assert "set_u(data, 56U, 2U" in can_c


def test_signal_logger_parses_dut_set_speed_and_gap_from_bridge_log(tmp_path):
    from signal_logger import parse_signals_auto

    log_path = tmp_path / "bridge.log"
    log_path.write_text(
        "[RX<-DUT 0x400 raw=01 2D 32 00 00 00 3C 01] "
        "ACC=1 AEB=0 mode=0 target=45kph set=60kph gap=2 "
        "thr=50% brk=0% str=0.0deg\n"
        "[TX->DUT] ego=44.0kph tv_present=1 dist=25.0m rel=-4.0kph "
        "lane_valid=1 offset=0.00m\n",
        encoding="utf-8",
    )

    frames = parse_signals_auto(str(log_path))

    assert len(frames) == 1
    assert frames[0].acc_enabled == 1
    assert frames[0].set_speed == 60.0
    assert frames[0].gap_level == 2
    assert frames[0].throttle == 0.5
    assert frames[0].brake == 0.0
    assert frames[0].tv_spd == 40.0


def test_signal_logger_parses_effective_set_speed_with_raw_diagnostics(tmp_path):
    from signal_logger import parse_signals_auto

    log_path = tmp_path / "bridge.log"
    log_path.write_text(
        "[RX<-DUT 0x400 raw=11 23 2E 00 00 00 00 00] "
        "ACC=1 AEB=0 mode=1 target=35kph set=35kph raw_set=0kph "
        "gap=2 raw_gap=0 thr=46% brk=0% str=0.0deg\n"
        "[TX->DUT] ego=27.6kph tv_present=1 dist=42.4m rel=2.7kph "
        "lane_valid=1 offset=0.00m\n",
        encoding="utf-8",
    )

    frames = parse_signals_auto(str(log_path))

    assert len(frames) == 1
    assert frames[0].set_speed == 35.0
    assert frames[0].gap_level == 2
    assert frames[0].throttle == 0.46


def _init_absolute_speeds(root, entity_name):
    init = next(node for node in root.iter() if node.tag.endswith("Init"))
    actions = next(node for node in init if node.tag.endswith("Actions"))
    speeds = []

    for child in actions:
        if child.tag.split("}")[-1] != "Private":
            continue
        if child.get("entityRef") != entity_name:
            continue
        for node in child.iter():
            if node.tag.split("}")[-1] == "AbsoluteTargetSpeed":
                speeds.append(float(node.get("value")))
    return speeds


def test_xosc_init_does_not_set_ev_or_tv_speed():
    for xosc in Path("hil_v2_scenarios").glob("*.xosc"):
        root = ET.parse(xosc).getroot()

        assert _init_absolute_speeds(root, "ev") == [], xosc
        assert _init_absolute_speeds(root, "tv") == [], xosc


def test_hud_acc_info_displays_acc_mode_not_speed_or_gap_submodes():
    hud_src = Path("hud.py").read_text(encoding="utf-8")

    assert "mode_map.get(acc.get('mode'" not in hud_src
    assert "'ACC' if bool(acc.get('acc', 0)) else 'OFF'" in hud_src
    assert "1: 'SPEED'" not in hud_src
    assert "2: 'GAP'" not in hud_src
    assert '1:"SPEED"' not in hud_src
    assert '2:"GAP"' not in hud_src


def test_xosc_init_actions_keep_global_actions_before_private_actions():
    for xosc in Path("hil_v2_scenarios").glob("*.xosc"):
        root = ET.parse(xosc).getroot()
        init = next(node for node in root.iter() if node.tag.endswith("Init"))
        actions = next(node for node in init if node.tag.endswith("Actions"))

        seen_private = False
        for child in list(actions):
            tag = child.tag.split("}")[-1]
            if tag == "Private":
                seen_private = True
            assert not (tag == "GlobalAction" and seen_private), xosc


def test_xosc_actions_have_one_valid_direct_action_child():
    valid_children = {"GlobalAction", "UserDefinedAction", "PrivateAction"}

    for xosc in Path("hil_v2_scenarios").glob("*.xosc"):
        root = ET.parse(xosc).getroot()

        for action in root.iter():
            if action.tag.split("}")[-1] != "Action":
                continue
            direct_children = [child.tag.split("}")[-1] for child in list(action)]

            assert len(direct_children) == 1, (xosc, action.get("name"), direct_children)
            assert direct_children[0] in valid_children, (xosc, action.get("name"), direct_children)


def _event_by_name(root, event_name):
    for event in root.iter():
        if event.tag.split("}")[-1] == "Event" and event.get("name") == event_name:
            return event
    return None


def _relative_target_lane(event):
    if event is None:
        return None
    for node in event.iter():
        if node.tag.split("}")[-1] == "RelativeTargetLane":
            return node.get("value")
    return None


def _simulation_time_start(event):
    if event is None:
        return None
    for node in event.iter():
        if node.tag.split("}")[-1] == "SimulationTimeCondition":
            return float(node.get("value"))
    return None


def _has_speed_action(event):
    return event is not None and any(
        node.tag.split("}")[-1] == "SpeedAction" for node in event.iter()
    )


def test_xosc_tv_cutin_cutout_lane_direction_matches_town03_road3_topology():
    for xosc in Path("hil_v2_scenarios").glob("*.xosc"):
        root = ET.parse(xosc).getroot()
        cutin_event = _event_by_name(root, "tv_cutin_event")
        if cutin_event is None:
            continue

        assert _relative_target_lane(cutin_event) == "-1", xosc
        assert _relative_target_lane(_event_by_name(root, "tv_cutout_event")) == "1", xosc


def test_xosc_tv_has_speed_command_before_first_lane_change():
    for xosc in Path("hil_v2_scenarios").glob("*.xosc"):
        root = ET.parse(xosc).getroot()
        speed_event = _event_by_name(root, "tv_start_speed")
        cutin_event = _event_by_name(root, "tv_cutin_event")
        if cutin_event is None:
            continue

        assert _has_speed_action(speed_event), xosc
        assert _simulation_time_start(speed_event) <= _simulation_time_start(cutin_event), xosc
