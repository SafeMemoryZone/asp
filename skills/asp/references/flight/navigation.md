# Navigate to a runway

Survey the threshold coordinates, elevation, usable length and landing direction. Check both the approach and the go-around path with `asp terrain`. Recheck position after a long survey.

Use the [navigation helpers](../sdk/README.md#navigation) for a spherical body. Point toward a waypoint on the extended centreline before turning onto final. Allow room for the turn. For a coordinated level turn, an approximate radius in metres is speed squared divided by local gravity times the tangent of bank magnitude, written as `v**2 / (g * tan(radians(abs(bank))))`. Allow extra distance to roll in and out.

On final, use a point ahead on the centreline. For positive lookahead in metres, aim at `heading - degrees(atan2(offset.right, lookahead))`. Compare that course to ground track with `heading_error`. Limit bank and correction rate near the runway. Near rest, use nose heading and wheel feedback until ground track becomes reliable.

Cross-check ground track on a straight taxi segment. Compute the bearing from the starting position to the ending position and compare it with the course derived from velocity over the same interval. Use enough displacement to distinguish motion from position noise.
