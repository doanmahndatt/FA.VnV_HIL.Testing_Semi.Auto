import carla
import math


class AccController:

    def __init__(self, target_speed=10.0, target_distance=10.0):
        self.TARGET_SPEED = target_speed
        self.MIN_DIST = 6.0
        self.TIME_HEADWAY = 1.8

    def get_speed(self, vehicle):
        v = vehicle.get_velocity()
        return math.sqrt(v.x**2 + v.y**2 + v.z**2)

    def longitudinal_distance(self, ev, tv):

        ev_tf = ev.get_transform()
        forward = ev_tf.get_forward_vector()

        rel = tv.get_location() - ev.get_location()

        dist = (
            rel.x * forward.x +
            rel.y * forward.y +
            rel.z * forward.z
        )

        dist -= (ev.bounding_box.extent.x + tv.bounding_box.extent.x)

        return max(dist, 0)

    def acc_target_speed(self, ev_speed, distance):

        desired_dist = max(self.MIN_DIST, ev_speed * self.TIME_HEADWAY)

        error = distance - desired_dist

        k = 0.8

        v_cmd = ev_speed + k * error

        return max(0, min(self.TARGET_SPEED, v_cmd))

    def run_step(self, world, ev, tv):

        control = carla.VehicleControl()

        if ev is None or not ev.is_alive:
            return control

        ev_speed = self.get_speed(ev)

        # ✅ FULL RESET STATE (quan trọng)
        control.hand_brake = False
        control.reverse = False
        control.manual_gear_shift = True   # ✅ CHANGE
        control.gear = 1

        # ✅ FORCE START
        if ev_speed < 1.0:
            print("[ACC] FORCE START ACTIVE")

            control.throttle = 0.8
            control.brake = 0.0
            control.steer = 0.0

            return control

        # =============================
        # ACC logic
        # =============================
        if tv is not None and tv.is_alive:
            dist = self.longitudinal_distance(ev, tv)
            v_target = self.acc_target_speed(ev_speed, dist)
        else:
            v_target = self.TARGET_SPEED

        speed_error = v_target - ev_speed

        k_p = 0.5

        throttle = max(0.0, min(0.75, k_p * speed_error))
        brake = 0.0

        if speed_error < 0:
            brake = min(0.5, -k_p * speed_error)
            throttle = 0.0

        control.throttle = throttle
        control.brake = brake
        control.steer = 0.0

        print(f"[ACC] v={ev_speed:.2f} target={v_target:.2f}")

        return control
