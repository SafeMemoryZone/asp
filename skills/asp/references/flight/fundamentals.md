# Calibrate a KSP aircraft

Start with the [SDK conventions](../sdk/README.md#scaling-and-control-signs). Record mass, fuel, configuration, SAS, trim, engine modes, thrust and dynamic pressure. Repeat the checks after changing aircraft or loading a different configuration.

At a safe height, hold a steady speed and bank. Record the pitch command needed for level flight. Make small isolated changes, measure how long each takes to appear and check the sign and magnitude of the resulting body rate. Reduce speed in steps with room to recover. Watch for sustained sink, rising angle of attack and diminishing pitch authority. Leave margin above the slowest speed that held level flight, especially in turns.

Record the trim needed for level flight across the intended speed range. Use those measurements to set an initial command for each flight phase. Recalibrate when mass, configuration or control authority changes.

## Controller transitions

- Integrate with simulation `dt`. Skip integration on pauses and limit the effect of unusually long updates.
- Limit accumulated trim. When an output saturates, suspend integration in the direction of saturation and let the error unwind it when the sign reverses.
- Use measured body rates for damping. Compare the issued action with later samples to account for control lag.
- Keep routine transitions inside one controller. Carry forward valid trim and rate estimates, reset phase-specific timers and latch completed events such as touchdown. A replacement script starts with fresh module state.
- Recheck pitch authority as fuel burns, gear moves or dynamic pressure changes. Monitor actual thrust after throttle changes.
