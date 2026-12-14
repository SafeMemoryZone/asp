"""Hold the starting altitude and heading. Leave throttle unchanged."""

from asp import Action, Observation

target = None


def clamp(value, limit):
    return max(-limit, min(limit, value))


def step(obs: Observation, dt: float) -> Action:
    global target
    # Capture the targets once so they stay fixed as the plane drifts.
    if target is None:
        target = obs.altitude, obs.heading
    altitude, heading = target

    # Metres of altitude error become a target climb in m/s. dt is simulated
    # seconds. Applied pitch can lag the command and include SAS or trim.
    climb = clamp((altitude - obs.altitude) * 0.06, 12)
    correction = clamp((climb - obs.vertical_speed) * 0.01, 0.08)
    pitch = clamp(obs.pitch_input + correction * dt, 0.65)

    # Heading is nose direction in degrees clockwise from north. Use ground
    # track from velocity for runway alignment, especially during a turn.
    # Take the shorter turn across north and bank at most 10 degrees.
    turn = (heading - obs.heading + 180) % 360 - 180
    bank = clamp(turn * 1.5, 10)
    roll = clamp((bank - obs.roll) * 0.003, 0.06)
    return Action(pitch=pitch, roll=roll)


def info(obs: Observation) -> str:
    return f"{obs.altitude:.0f} m above sea level | heading {obs.heading:.1f} deg"
