"""Example takeoff with SAS off. Set runway heading, rotation speed and gains before use."""

from asp import Action, Observation


def step(obs: Observation, dt: float) -> Action:
    # Keep the brakes on until the engine is ready.
    if obs.airspeed < 5 and obs.available_thrust < 1000:
        return Action(brakes=True, throttle=0)

    if obs.surface_altitude < 5:
        # Positive yaw turns right. For separate nose-wheel control use
        # asp.pilot.wheel_steering(right) and centre it explicitly after use.
        # Choose a rotation threshold from the current aircraft's performance.
        yaw = max(-0.09, min(0.09, (90 - obs.heading) * 0.025))
        pitch = max(0, min(0.55, (obs.airspeed - 72) * 0.025))
        return Action(brakes=False, throttle=1, yaw=yaw, pitch=pitch)

    # Pitch is in degrees. The 0.03 gain converts degree error to normalized
    # input. For rate damping subtract a gain times body_rates(obs).pitch.
    # Avoid using angle of attack near standstill, where it is noisy.
    pitch = max(-0.3, min(0.55, 0.2 + (10 - obs.pitch) * 0.03))
    roll = max(-0.06, min(0.06, -obs.roll * 0.004))
    retract = obs.surface_altitude > 40 and obs.vertical_speed > 0
    return Action(throttle=1, pitch=pitch, roll=roll, gear=False if retract else None)


def info(obs: Observation) -> str:
    return f"{obs.airspeed:.0f} m/s | {obs.surface_altitude:.0f} m above ground"
