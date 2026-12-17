"""Trusted Python controllers and one-shot queries."""

import inspect
import sys
import types
import uuid
from typing import get_type_hints

from . import Action, FlightContext, Observation

SAS_MODES = [
    "stability_assist",
    "maneuver",
    "prograde",
    "retrograde",
    "normal",
    "anti_normal",
    "radial",
    "anti_radial",
    "target",
    "anti_target",
]


def checked(action, observation=None):
    if type(action) is not Action:
        raise TypeError("step must return Action")
    for key in (
        "pitch",
        "roll",
        "yaw",
        "throttle",
        "pitch_trim",
        "roll_trim",
        "yaw_trim",
        "wheel_steering",
    ):
        value = getattr(action, key)
        if value is None and key not in ("pitch", "yaw", "roll"):
            continue
        low = 0 if key == "throttle" else -1
        if type(value) not in (int, float) or not low <= value <= 1:
            raise ValueError(f"{key} must be a number in [{low}, 1]")
    for key in ("gear", "brakes", "sas", "rcs", "lights", "stage"):
        value = getattr(action, key)
        if value is None and key != "stage":
            continue
        if type(value) is not bool:
            raise TypeError(f"{key} must be boolean")
    if action.stage and (
        type(action.expected_stage) is not int or action.expected_stage <= 0
    ):
        raise ValueError("Staging requires a positive expected_stage")
    if action.sas_mode is not None and (
        action.sas_mode not in SAS_MODES or action.sas is False
    ):
        raise ValueError("Invalid SAS mode or SAS explicitly disabled")
    for key, limit in (
        ("engines", len(observation.engines) if observation else None),
        ("action_groups", 10),
    ):
        states = getattr(action, key)
        if states is None or (key == "engines" and type(states) is bool):
            continue
        if not isinstance(states, dict) or any(
            type(i) is not int
            or i < 0
            or (limit is not None and i >= limit)
            or type(state) is not bool
            for i, state in states.items()
        ):
            raise ValueError(
                f"{key} requires valid zero-based indices mapped to booleans"
            )
    return action


def signature(fn, name, args, result, optional_context=False):
    if not inspect.isfunction(fn) or any(
        test(fn)
        for test in (
            inspect.iscoroutinefunction,
            inspect.isasyncgenfunction,
            inspect.isgeneratorfunction,
        )
    ):
        raise TypeError(f"expected synchronous function {name}")
    params = list(inspect.signature(fn).parameters.values())
    context = optional_context and len(params) == len(args) + 1
    if context:
        args = (*args, FlightContext)
    hints = get_type_hints(fn)
    if (
        len(params) != len(args)
        or any(
            p.kind not in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)
            or hints.get(p.name, expected) is not expected
            for p, expected in zip(params, args)
        )
        or (result is not None and hints.get("return", result) is not result)
    ):
        raise TypeError(f"invalid {name} signature")
    return context


def step(module, observation, dt, ctx=None):
    args = (ctx,) if module._step_ctx else ()
    return checked(module.step(observation, dt, *args), observation)


def describe(module, observation, ctx=None):
    args = (ctx,) if module._info_ctx else ()
    result = module.info(observation, *args)
    if not isinstance(result, str):
        raise TypeError("info must return str")
    return result


def load(source, filename, observation, dt, probe_ctx=None):
    code = compile(source, filename, "exec", dont_inherit=True)

    def fresh():
        module = types.ModuleType("_flight_" + uuid.uuid4().hex)
        module.__file__ = filename
        sys.modules[module.__name__] = module
        try:
            exec(code, module.__dict__)  # noqa: S102 - trusted scripts
            module._step_ctx = signature(
                getattr(module, "step", None),
                "step",
                (Observation, float),
                Action,
                True,
            )
            module._info_ctx = signature(
                getattr(module, "info", None), "info", (Observation,), str, True
            )
            for name in ("setup", "teardown"):
                if hasattr(module, name):
                    signature(getattr(module, name), name, (FlightContext,), type(None))
            return module
        finally:
            sys.modules.pop(module.__name__, None)

    probe = fresh()
    # Setup-dependent controllers need live resources. Their first output is
    # checked by the server before it replaces the previous controller.
    if hasattr(probe, "setup") or (
        probe_ctx is None and (probe._step_ctx or probe._info_ctx)
    ):
        return probe
    step(probe, observation, dt, probe_ctx)
    describe(probe, observation, probe_ctx)
    return fresh()


def query(ctx, source, filename, inline):
    scope = {"__name__": "__asp_query__", "__file__": filename, "ctx": ctx}
    if inline:
        return eval(compile(source, filename, "eval", dont_inherit=True), scope)
    exec(compile(source, filename, "exec", dont_inherit=True), scope)  # noqa: S102
    fn = scope.get("query")
    signature(fn, "query", (FlightContext,), None)
    return fn(ctx)
