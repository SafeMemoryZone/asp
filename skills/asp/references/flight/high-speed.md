# High-speed and high-altitude KSP flight

Allow a long clear path for acceleration and recovery. Record speed, Mach, altitude, vertical speed, dynamic pressure, thrust and mass. Sample temperature and engine mode through [queries](../sdk/README.md#one-off-queries-and-terrain) when needed. Check engine mode support before switching. Confirm actual thrust on each engine.

Measure the distance from throttle cut to target speed in several speed bands. Include engine spool-down and the effect of descent. Recalculate as drag changes through the transonic range. A single constant deceleration can give a large error. Reduce control authority at high dynamic pressure if small commands produce abrupt motion.

## Propulsion and recovery

Check the propulsion system before planning a climb. Air-breathing engines require intake air and may lose thrust while fuel remains. Compare commanded throttle, actual thrust and available thrust for each engine. If an engine supports multiple modes, measure acceleration and fuel use separately in each mode.

Reserve altitude for recovery before climbing. In thin air, monitor angle of attack, pitch rate and flight path separately. As dynamic pressure rises on descent, prioritise reducing sink before banking steeply. Verify renewed thrust and a stable flight path before resuming navigation.
