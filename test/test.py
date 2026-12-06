# SPDX-FileCopyrightText: © 2024 Tiny Tapeout
# SPDX-License-Identifier: Apache-2.0
from math import isclose
from os import getenv
from random import Random
from statistics import fmean

import cocotb
from cocotb.clock import Clock
from cocotb.simtime import get_sim_time
from cocotb.triggers import FallingEdge, ReadOnly, RisingEdge, Timer, ValueChange, with_timeout

from dac_reference import (
    buffered_filter_step,
    filter_masks,
    modulator_step,
    resistor_node_voltage,
    select_elements,
)
from dac_reference_checks import (
    check_analog_reference,
    check_modulator_reference,
    check_selector_reference,
)

GATE_LEVEL = getenv("GATES") == "yes"
CONVERSION_CLOCK_NS = 1_000
CONVERSION_SAMPLE_TIME = CONVERSION_CLOCK_NS / 1_000_000_000
BOUNDARY_CODES = (0, 1, 511, 512, 513, 2048, 4094, 4095)
BALANCE_WINDOW = 4096
EQUAL_RESISTANCES = (20_000,) * 8
RAMP_CODE_CLOCKS = 256


@cocotb.test()
async def test_reference_modulator(dut):
    check_modulator_reference()


@cocotb.test()
async def test_reference_selector(dut):
    check_selector_reference()


@cocotb.test()
async def test_reference_analog(dut):
    check_analog_reference()


async def clock_cycle(dut, reset_n):
    dut.clk.value = 0
    dut.rst_n.value = reset_n
    await Timer(CONVERSION_CLOCK_NS // 2, unit="ns")
    dut.clk.value = 1
    await Timer(CONVERSION_CLOCK_NS // 2, unit="ns")


def drive_capture_bus(dut, command):
    code, dwa, ramp = command
    dut.capture_bus_code.value = code
    dut.capture_bus_dwa.value = dwa
    dut.capture_bus_ramp.value = ramp


def captured_command(dut):
    return tuple(int(signal.value) for signal in (dut.capture_code, dut.capture_dwa, dut.capture_ramp))


async def capture_edge(dut, reset_n=1):
    await clock_cycle(dut, reset_n)
    return captured_command(dut)


@cocotb.test(skip=GATE_LEVEL)
async def test_load_parallel_capture(dut):
    reset_command = (0, 1, 0)
    dut.capture_load.value = 0
    drive_capture_bus(dut, (4095, 0, 1))
    assert await capture_edge(dut, reset_n=0) == reset_command

    previous = reset_command
    for bit in range(12):
        command = (1 << bit, (bit >> 1) & 1, bit & 1)
        drive_capture_bus(dut, command)
        for _ in range(4):
            assert await capture_edge(dut) == previous

        # Move the LOAD transition within the low half of the conversion clock.
        offset = (25, 250, 475)[bit % 3]
        dut.clk.value = 0
        await Timer(offset, unit="ns")
        dut.capture_load.value = 1
        await Timer(CONVERSION_CLOCK_NS // 2 - offset, unit="ns")
        dut.clk.value = 1
        await Timer(CONVERSION_CLOCK_NS // 2, unit="ns")
        assert captured_command(dut) == previous
        assert await capture_edge(dut) == previous
        assert await capture_edge(dut) == command
        assert await capture_edge(dut) == command

        dut.capture_load.value = 0
        for _ in range(4):
            assert await capture_edge(dut) == command
        previous = command


@cocotb.test(skip=GATE_LEVEL)
async def test_load_held_high_and_reset(dut):
    reset_command = (0, 1, 0)
    first_command = (0xA53, 0, 1)
    next_command = (0x5AC, 1, 0)
    dut.capture_load.value = 1
    drive_capture_bus(dut, first_command)
    for _ in range(4):
        assert await capture_edge(dut, reset_n=0) == reset_command
    assert await capture_edge(dut) == reset_command
    assert await capture_edge(dut) == reset_command
    assert await capture_edge(dut) == first_command
    assert await capture_edge(dut) == first_command

    # Deliberately change the bus after capture with LOAD still high.
    drive_capture_bus(dut, next_command)
    for _ in range(8):
        assert await capture_edge(dut) == first_command

    dut.rst_n.value = 0
    await Timer(100, unit="ns")
    assert captured_command(dut) == first_command
    assert await capture_edge(dut, reset_n=0) == reset_command
    assert await capture_edge(dut) == reset_command
    assert await capture_edge(dut) == reset_command
    assert await capture_edge(dut) == next_command


async def clock_modulator(dut, code, reset_n=1):
    dut.mod_code.value = code
    await clock_cycle(dut, reset_n)
    return int(dut.mod_count.value)


@cocotb.test(skip=GATE_LEVEL)
async def test_modulator_constant_codes(dut):
    for code in BOUNDARY_CODES:
        assert await clock_modulator(dut, code, reset_n=0) == 0
        total = remainder = 0
        for cycle in range(1, 513):
            actual = await clock_modulator(dut, code)
            expected, remainder = modulator_step(code, remainder)
            assert actual == expected, (code, cycle, actual, expected)
            total += actual
        assert total == code, (code, total)


@cocotb.test(skip=GATE_LEVEL)
async def test_modulator_changes_and_reset(dut):
    assert await clock_modulator(dut, 4095, reset_n=0) == 0
    assert await clock_modulator(dut, 4095) == 7

    # Reset and data changes between rising edges leave the output registered.
    dut.rst_n.value = 0
    dut.mod_code.value = 1
    await Timer(100, unit="ns")
    assert int(dut.mod_count.value) == 7
    assert await clock_modulator(dut, 1, reset_n=0) == 0
    assert await clock_modulator(dut, 1) == 0

    # The first code 1 above left remainder 1. Keep it across code changes.
    rng = Random(2)
    codes = [511, 1, 4095, 0, 512, 4094]
    codes.extend(rng.randrange(4096) for _ in range(4096))
    code_total = remainder = 1
    count_total = 0
    for cycle, code in enumerate(codes, start=2):
        actual = await clock_modulator(dut, code)
        expected, remainder = modulator_step(code, remainder)
        assert actual == expected, (cycle, code, actual, expected)
        code_total += code
        count_total += actual
        assert code_total - 512 * count_total == remainder, cycle


async def clock_selector(dut, count, dwa, reset_n=1):
    dut.element_count.value = count
    dut.element_dwa.value = int(dwa)
    await clock_cycle(dut, reset_n)
    return int(dut.element_mask.value)


@cocotb.test(skip=GATE_LEVEL)
async def test_selector_all_counts_and_pointers(dut):
    for dwa in (False, True):
        for start in range(8):
            for count in range(9):
                assert await clock_selector(dut, 0, True, reset_n=0) == 0
                # Reach each starting pointer using a normal conversion edge.
                assert await clock_selector(dut, start, True) == (1 << start) - 1

                actual = await clock_selector(dut, count, dwa)
                expected, next_pointer = select_elements(count, start, dwa)
                assert actual == expected, (dwa, start, count, actual, expected)
                assert actual.bit_count() == count

                # A one-element request exposes the updated pointer at the output.
                assert await clock_selector(dut, 1, True) == 1 << next_pointer


@cocotb.test(skip=GATE_LEVEL)
async def test_selector_balance_and_reset(dut):
    assert await clock_selector(dut, 0, True, reset_n=0) == 0
    rng = Random(3)
    uses = [0] * 8
    pointer = 0
    for cycle in range(4096):
        count = rng.randrange(9)
        actual = await clock_selector(dut, count, True)
        expected, pointer = select_elements(count, pointer, dwa=True)
        assert actual == expected, (cycle, count, actual, expected)
        for index in range(8):
            uses[index] += (actual >> index) & 1
        assert max(uses) - min(uses) <= 1, (cycle, uses)

    assert await clock_selector(dut, 0, True, reset_n=0) == 0
    assert await clock_selector(dut, 6, True) == 0x3F
    assert await clock_selector(dut, 4, True) == 0xC3

    # Data and mode changes cannot alter the registered output between edges.
    dut.element_count.value = 8
    dut.element_dwa.value = 0
    await Timer(100, unit="ns")
    assert int(dut.element_mask.value) == 0xC3
    dut.rst_n.value = 0
    await Timer(100, unit="ns")
    assert int(dut.element_mask.value) == 0xC3
    assert await clock_selector(dut, 8, True, reset_n=0) == 0
    assert await clock_selector(dut, 1, True) == 1


async def clock_core(dut, code, dwa, reset_n=1):
    dut.core_code.value = code
    dut.core_dwa.value = int(dwa)
    await clock_cycle(dut, reset_n)
    return int(dut.core_mask.value)


async def capture_core_window(dut, code, dwa):
    assert await clock_core(dut, code, dwa, reset_n=0) == 0
    assert await clock_core(dut, code, dwa) == 0
    return [await clock_core(dut, code, dwa) for _ in range(BALANCE_WINDOW)]


def steady_filter_output(masks, resistances):
    # Let the ideal filter settle for four full periods before measuring ripple.
    samples = list(filter_masks(masks * 5, resistances, CONVERSION_SAMPLE_TIME))
    return samples[-len(masks):]


@cocotb.test(skip=GATE_LEVEL)
async def test_core_pipeline_and_mode_changes(dut):
    assert await clock_core(dut, 4095, False, reset_n=0) == 0
    rng = Random(4)
    commands = [(1024, True), (1536, True), (2048, False), (512, True)]
    commands.extend((rng.randrange(4096), bool(rng.getrandbits(1))) for _ in range(2048))
    remainder = pointer = pending_count = 0
    pending_dwa = True

    for cycle, (code, dwa) in enumerate(commands, start=1):
        expected, pointer = select_elements(pending_count, pointer, pending_dwa)
        actual = await clock_core(dut, code, dwa)
        assert actual == expected, (cycle, code, dwa, actual, expected)
        pending_count, remainder = modulator_step(code, remainder)
        pending_dwa = dwa

    assert await clock_core(dut, 4095, False, reset_n=0) == 0
    assert await clock_core(dut, 2048, True) == 0
    assert await clock_core(dut, 0, True) == 0x0F
    assert await clock_core(dut, 0, True) == 0


@cocotb.test(skip=GATE_LEVEL)
async def test_core_dc_and_ripple(dut):
    for code in BOUNDARY_CODES:
        rotating = await capture_core_window(dut, code, True)
        fixed = await capture_core_window(dut, code, False)
        populations = [mask.bit_count() for mask in rotating]
        assert populations == [mask.bit_count() for mask in fixed], code
        for index in range(8):
            uses = sum((mask >> index) & 1 for mask in rotating)
            assert uses == code, (code, index, uses)

        filtered = steady_filter_output(rotating, EQUAL_RESISTANCES)
        expected_voltage = 3.3 * code / 4096
        assert isclose(fmean(filtered), expected_voltage, rel_tol=0, abs_tol=1e-8), code
        ripple = max(filtered) - min(filtered)
        assert ripple < 0.0001, (code, ripple)
        dut._log.info("Code %d: modeled clock-sampled ripple %.6f mV p-p", code, ripple * 1e3)


@cocotb.test(skip=GATE_LEVEL)
async def test_core_filter_step(dut):
    settle_clocks = round(0.010 / CONVERSION_SAMPLE_TIME)
    ideal_lsb = 3.3 / 4096
    assert await clock_core(dut, 0, True, reset_n=0) == 0
    startup = [await clock_core(dut, 2048, True) for _ in range(settle_clocks + 1)]
    step = [
        await clock_core(dut, 4095, True)
        for _ in range(settle_clocks + BALANCE_WINDOW + 1)
    ]
    assert startup[0] == 0
    assert startup[1].bit_count() == step[0].bit_count() == 4
    assert step[1].bit_count() == 7

    filtered = list(filter_masks(startup + step, EQUAL_RESISTANCES, CONVERSION_SAMPLE_TIME))
    assert abs(filtered[len(startup) - 1] - 1.65) < ideal_lsb
    target = 3.3 - ideal_lsb
    step_output = filtered[len(startup) + 1:]
    last_outside = max(
        (cycle for cycle, value in enumerate(step_output, 1) if abs(value - target) >= ideal_lsb),
        default=0,
    )
    assert last_outside < settle_clocks, (last_outside, settle_clocks)
    dut._log.info(
        "Midscale to code 4095: modeled settling within one ideal LSB at %.3f ms",
        (last_outside + 1) * CONVERSION_SAMPLE_TIME * 1e3,
    )


@cocotb.test(skip=GATE_LEVEL)
async def test_core_resistor_mismatch(dut):
    resistances = (22_000, *EQUAL_RESISTANCES[1:])
    for dwa, expected in ((False, 1.2137931034482758), (True, 1.2375)):
        masks = await capture_core_window(dut, 1536, dwa)
        assert all(mask.bit_count() == 3 for mask in masks)
        raw_mean = fmean(resistor_node_voltage(mask, resistances) for mask in masks)
        assert isclose(raw_mean, expected, rel_tol=0, abs_tol=1e-12), (dwa, raw_mean)

        filtered = steady_filter_output(masks, resistances)
        assert isclose(fmean(filtered), raw_mean, rel_tol=0, abs_tol=1e-8), dwa
        dut._log.info(
            "22 kOhm branch at code 1536, DWA %s: raw mean %.9f V, modeled ripple %.6f mV p-p",
            dwa, raw_mean, (max(filtered) - min(filtered)) * 1e3,
        )


def drive_project(dut, code, dwa, load, ramp=0):
    dut.ui_in.value = code & 0xFF
    dut.uio_in.value = (code >> 8) | (int(load) << 4) | (dwa << 5) | (ramp << 6)


async def project_edge(dut, reset_n=1):
    await clock_cycle(dut, reset_n)
    assert int(dut.uio_oe.value) == 0
    assert int(dut.uio_out.value) == 0
    return int(dut.uo_out.value)


async def reset_project(dut):
    dut.ena.value = 1
    drive_project(dut, code=0, dwa=0, load=0)
    for _ in range(4):
        assert await project_edge(dut, reset_n=0) == 0


@cocotb.test()
async def test_project_load_and_mode(dut):
    await reset_project(dut)
    drive_project(dut, code=512, dwa=0, load=0)
    for _ in range(4):
        assert await project_edge(dut) == 0

    drive_project(dut, code=512, dwa=0, load=1)
    for _ in range(4):
        assert await project_edge(dut) == 0
    drive_project(dut, code=512, dwa=0, load=0)
    for _ in range(4):
        assert await project_edge(dut) == 0x01

    drive_project(dut, code=1024, dwa=1, load=0)
    for _ in range(4):
        assert await project_edge(dut) == 0x01
    drive_project(dut, code=1024, dwa=1, load=1)
    for _ in range(4):
        assert await project_edge(dut) == 0x01
    drive_project(dut, code=1024, dwa=1, load=0)
    for expected in (0x03, 0x0C, 0x30, 0xC0):
        assert await project_edge(dut) == expected

    drive_project(dut, code=512, dwa=0, load=0)
    for expected in (0x03, 0x0C, 0x30, 0xC0, 0x03):
        assert await project_edge(dut) == expected
    drive_project(dut, code=512, dwa=0, load=1)
    for expected in (0x0C, 0x30, 0xC0, 0x03):
        assert await project_edge(dut) == expected
    drive_project(dut, code=512, dwa=0, load=0)
    for _ in range(4):
        assert await project_edge(dut) == 0x01
    assert await project_edge(dut, reset_n=0) == 0


@cocotb.test()
async def test_project_full_scale(dut):
    await reset_project(dut)
    drive_project(dut, code=4095, dwa=0, load=0)
    for _ in range(4):
        assert await project_edge(dut) == 0
    drive_project(dut, code=4095, dwa=0, load=1)
    for _ in range(4):
        assert await project_edge(dut) == 0
    drive_project(dut, code=4095, dwa=0, load=0)
    assert await project_edge(dut) == 0x7F
    for _ in range(511):
        assert await project_edge(dut) == 0xFF
    assert await project_edge(dut) == 0x7F


@cocotb.test()
async def test_project_repeated_load_preserves_conversion_state(dut):
    await reset_project(dut)
    drive_project(dut, code=1, dwa=1, load=0)
    for _ in range(4):
        assert await project_edge(dut) == 0

    # The first code-1 mask pulse arrives 515 clocks after LOAD's first sample.
    # The second pulse uses the next element, despite repeated LOAD commands.
    expected_pulses = {515: 0x01, 1027: 0x02}
    for cycle in range(1028):
        drive_project(dut, code=1, dwa=1, load=cycle % 128 < 4)
        assert await project_edge(dut) == expected_pulses.get(cycle, 0), cycle


@cocotb.test(skip=GATE_LEVEL)
async def test_ramp_full_period_and_reset(dut):
    await clock_cycle(dut, reset_n=0)
    assert int(dut.ramp_code.value) == 0

    clock = Clock(dut.clk, CONVERSION_CLOCK_NS, unit="ns")
    dut.rst_n.value = 1
    clock.start(start_high=False)
    await RisingEdge(dut.clk)
    first_edge = get_sim_time()
    await RisingEdge(dut.clk)
    period_steps = get_sim_time() - first_edge

    transition_timeout = (RAMP_CODE_CLOCKS + 1) * CONVERSION_CLOCK_NS
    for increment in range(1, 4097):
        await with_timeout(ValueChange(dut.ramp_code), transition_timeout, "ns")
        await ReadOnly()
        assert int(dut.ramp_code.value) == increment % 4096
        elapsed = get_sim_time() - first_edge
        assert elapsed == (increment * RAMP_CODE_CLOCKS - 1) * period_steps

    await FallingEdge(dut.clk)
    clock.stop()
    for _ in range(RAMP_CODE_CLOCKS + 11):
        await clock_cycle(dut, reset_n=1)
    assert int(dut.ramp_code.value) == 1
    await clock_cycle(dut, reset_n=0)
    assert int(dut.ramp_code.value) == 0
    for _ in range(RAMP_CODE_CLOCKS - 1):
        await clock_cycle(dut, reset_n=1)
        assert int(dut.ramp_code.value) == 0
    await clock_cycle(dut, reset_n=1)
    assert int(dut.ramp_code.value) == 1


@cocotb.test()
async def test_project_ramp_source_selection(dut):
    await reset_project(dut)
    commands = {
        4: (511, 0, 0),
        64: (512, 0, 0),
        96: (513, 1, 0),
        335: (0, 1, 1),
        640: (4095, 0, 0),
        896: (512, 0, 1),
        1280: (0, 1, 0),
    }
    setups = {cycle - 4: command for cycle, command in commands.items()}
    captures = {cycle + 2: command for cycle, command in commands.items()}
    load_high = {edge for cycle in commands for edge in range(cycle, cycle + 4)}
    code, dwa, ramp = 0, 1, 0
    bus_command = (code, dwa, ramp)
    remainder = pointer = pending_count = 0
    pending_dwa = 1

    for cycle in range(1536):
        bus_command = setups.get(cycle, bus_command)
        bus_code, bus_dwa, bus_ramp = bus_command
        drive_project(dut, bus_code, bus_dwa, load=cycle in load_high, ramp=bus_ramp)

        expected, pointer = select_elements(pending_count, pointer, pending_dwa)
        actual = await project_edge(dut)
        assert actual == expected, (cycle, actual, expected)

        # The converter sees the old ramp code and the previously captured mode.
        selected_code = cycle // RAMP_CODE_CLOCKS if ramp else code
        pending_count, remainder = modulator_step(selected_code, remainder)
        pending_dwa = dwa
        if cycle in captures:
            code, dwa, ramp = captures[cycle]

    assert await project_edge(dut, reset_n=0) == 0


@cocotb.test(skip=GATE_LEVEL)
async def test_project_filtered_demo_ramp(dut):
    await reset_project(dut)
    masks = []
    for cycle in range(16384):
        drive_project(dut, code=0, dwa=1, load=4 <= cycle < 8, ramp=1)
        masks.append(await project_edge(dut))

    ideal_lsb = 3.3 / 4096
    capacitance = 220e-9
    tau_first = capacitance * EQUAL_RESISTANCES[0] / len(EQUAL_RESISTANCES)
    tau_second = capacitance * 2490
    ideal_state = (0.0, 0.0)
    filtered = list(filter_masks(masks, EQUAL_RESISTANCES, CONVERSION_SAMPLE_TIME))
    max_error = 0.0
    for cycle, actual in enumerate(filtered):
        expected_code = max(0, cycle - 1) // RAMP_CODE_CLOCKS
        ideal_state = buffered_filter_step(
            expected_code * ideal_lsb, ideal_state, CONVERSION_SAMPLE_TIME, tau_first, tau_second
        )
        max_error = max(max_error, abs(actual - ideal_state[1]))

    assert max_error < ideal_lsb / 2, max_error
    observed_rise = filtered[-1] - filtered[-BALANCE_WINDOW - 1]
    expected_rise = (BALANCE_WINDOW // RAMP_CODE_CLOCKS) * ideal_lsb
    assert abs(observed_rise - expected_rise) < ideal_lsb
    dut._log.info(
        "Modeled filtered ramp rises %.3f mV in %.3f ms, with a maximum error of %.3f mV",
        observed_rise * 1e3, BALANCE_WINDOW * CONVERSION_SAMPLE_TIME * 1e3, max_error * 1e3,
    )
