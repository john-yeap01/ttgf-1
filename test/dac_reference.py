# SPDX-License-Identifier: Apache-2.0

from math import exp, expm1


def modulator_step(code, remainder):
    """Return the element count and remainder for one conversion clock."""
    return divmod(code + remainder, 512)


def select_elements(count, pointer, dwa):
    """Return the element mask and next pointer for one count."""
    if not dwa:
        return (1 << count) - 1, 0

    indices = ((pointer + offset) % 8 for offset in range(count))
    mask = sum(1 << index for index in indices)
    return mask, (pointer + count) % 8


def resistor_node_voltage(mask, resistances, low=0.0, high=3.3):
    """Calculate the unloaded node voltage from the eight branch conductances."""
    conductances = [1.0 / resistance for resistance in resistances]
    high_conductance = sum(
        conductance
        for index, conductance in enumerate(conductances)
        if mask & (1 << index)
    )
    return low + (high - low) * high_conductance / sum(conductances)


def buffered_filter_step(voltage, state, duration, tau_first, tau_second):
    """Advance two buffered RC stages with a constant input over duration."""
    first, second = (value - voltage for value in state)
    first_decay = exp(-duration / tau_first)
    second_decay = exp(-duration / tau_second)

    # Integrate the first stage's exponential through the second stage.
    # expm1 preserves precision when the two time constants are close.
    rate_difference = abs(1 / tau_first - 1 / tau_second)
    if rate_difference == 0.0:
        coupling = first_decay * duration / tau_second
    else:
        coupling = (
            max(first_decay, second_decay)
            * (-expm1(-duration * rate_difference) / rate_difference)
            / tau_second
        )

    return (
        voltage + first * first_decay,
        voltage + second * second_decay + first * coupling,
    )
