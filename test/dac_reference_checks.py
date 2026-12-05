# SPDX-License-Identifier: Apache-2.0

from collections import Counter
from math import exp, isclose, log10, pi, sin, sqrt
from random import Random

from dac_reference import (
    buffered_filter_step,
    modulator_step,
    resistor_node_voltage,
    select_elements,
)


def check_modulator_reference():
    # Every 512 clocks must sum to the code even when the starting remainder
    # is nonzero. Vary that starting remainder across the exhaustive sweep.
    for code in range(4096):
        initial_remainder = code % 512
        remainder = initial_remainder
        count_total = 0
        for _ in range(512):
            count, remainder = modulator_step(code, remainder)
            assert 0 <= count <= 8, (code, count)
            assert 0 <= remainder < 512, (code, remainder)
            count_total += count
        assert count_total == code, (code, count_total)
        assert remainder == initial_remainder, (code, remainder)

    for code, expected_counts in (
        (0, {0: 512}),
        (1, {0: 511, 1: 1}),
        (512, {1: 512}),
        (2048, {4: 512}),
        (4095, {7: 1, 8: 511}),
    ):
        remainder = 0
        counts = Counter()
        for _ in range(512):
            count, remainder = modulator_step(code, remainder)
            counts[count] += 1
        assert counts == expected_counts, (code, counts)

    rng = Random(0)
    initial_remainder = 219
    remainder = initial_remainder
    code_total = count_total = 0
    for _ in range(4096):
        code = rng.randrange(4096)
        count, remainder = modulator_step(code, remainder)
        code_total += code
        count_total += count
        assert code_total - 512 * count_total == remainder - initial_remainder


def check_selector_reference():
    for start in range(8):
        for count in range(9):
            fixed, pointer = select_elements(count, start, dwa=False)
            assert pointer == 0
            assert [index for index in range(8) if fixed & 1 << index] == list(
                range(count)
            )

            rotated, pointer = select_elements(count, start, dwa=True)
            assert rotated.bit_count() == count
            assert (pointer - start) % 8 == count % 8
            for index in range(8):
                expected = (index - start) % 8 < count
                assert bool(rotated & (1 << index)) == expected, (start, count, index)

    rng = Random(1)
    pointer = 3
    uses = [0] * 8
    for _ in range(4096):
        mask, pointer = select_elements(rng.randrange(9), pointer, dwa=True)
        for index in range(8):
            uses[index] += (mask >> index) & 1
        assert max(uses) - min(uses) <= 1, uses


def check_analog_reference():
    equal = [20_000] * 8
    for mask in range(256):
        expected = 3.3 * mask.bit_count() / 8
        assert isclose(resistor_node_voltage(mask, equal), expected, abs_tol=1e-12)
    assert resistor_node_voltage(0, equal, low=0.2, high=3.1) == 0.2
    assert isclose(resistor_node_voltage(0xFF, equal, low=0.2, high=3.1), 3.1)

    for code, voltage in ((0, 0.0), (2048, 1.65), (4095, 3.2991943359375)):
        total = 0.0
        remainder = 0
        for _ in range(512):
            count, remainder = modulator_step(code, remainder)
            mask, _ = select_elements(count, 0, dwa=False)
            total += resistor_node_voltage(mask, equal)
        assert isclose(total / 512, voltage, abs_tol=1e-12), code

    mismatch = [22_000, *equal[1:]]
    fixed = resistor_node_voltage(0b111, mismatch)
    assert isclose(fixed, 1.2137931034482758, abs_tol=1e-12)
    pointer = 0
    total = 0.0
    for _ in range(8):
        mask, pointer = select_elements(3, pointer, dwa=True)
        total += resistor_node_voltage(mask, mismatch)
    assert isclose(total / 8, 1.2375, abs_tol=1e-12)

    tau_first = 2_500 * 220e-9
    tau_second = 2_490 * 220e-9
    elapsed = 0.001
    first, second = buffered_filter_step(1.0, (0.0, 0.0), elapsed, tau_first, tau_second)
    assert isclose(first, 1 - exp(-elapsed / tau_first), abs_tol=1e-12)
    expected_step = 1 - (
        tau_first * exp(-elapsed / tau_first) - tau_second * exp(-elapsed / tau_second)
    ) / (tau_first - tau_second)
    assert isclose(second, expected_step, abs_tol=1e-12)

    _, second = buffered_filter_step(1.0, (0.0, 0.0), elapsed, tau_first, tau_first)
    ratio = elapsed / tau_first
    assert isclose(second, 1 - (1 + ratio) * exp(-ratio), abs_tol=1e-12)

    _, settled = buffered_filter_step(3.3, (0.0, 0.0), 0.010, tau_first, tau_second)
    assert abs(settled - 3.3) < 3.3 / 4096

    frequency = 100
    samples_per_period = 10_000
    sample_time = 1 / (frequency * samples_per_period)
    angle_step = 2 * pi / samples_per_period
    state = (0.0, 0.0)
    sine_sum = cosine_sum = 0.0
    for sample in range(3 * samples_per_period):
        angle = sample * angle_step
        state = buffered_filter_step(sin(angle), state, sample_time, tau_first, tau_second)
        if sample >= 2 * samples_per_period:
            sine_sum += state[1] * sin(angle)
            cosine_sum += state[1] * sin(angle + pi / 2)
    measured_gain = 2 * sqrt(sine_sum**2 + cosine_sum**2) / samples_per_period
    expected_gain = 1 / sqrt(
        (1 + (2 * pi * frequency * tau_first) ** 2)
        * (1 + (2 * pi * frequency * tau_second) ** 2)
    )
    assert isclose(measured_gain, expected_gain, rel_tol=1e-6)
    assert isclose(20 * log10(expected_gain), -0.976, abs_tol=0.002)
