# SPDX-FileCopyrightText: © 2024 Tiny Tapeout
# SPDX-License-Identifier: Apache-2.0
from os import getenv
from random import Random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, Timer

from dac_reference import modulator_step
from dac_reference_checks import (
    check_analog_reference,
    check_modulator_reference,
    check_selector_reference,
)

GATE_LEVEL = getenv("GATES") == "yes"


@cocotb.test()
async def test_reference_modulator(dut):
    check_modulator_reference()


@cocotb.test()
async def test_reference_selector(dut):
    check_selector_reference()


@cocotb.test()
async def test_reference_analog(dut):
    check_analog_reference()


async def clock_modulator(dut, code, reset_n=1):
    dut.clk.value = 0
    dut.rst_n.value = reset_n
    dut.mod_code.value = code
    await Timer(500, unit="ns")
    dut.clk.value = 1
    await Timer(500, unit="ns")
    return int(dut.mod_count.value)


@cocotb.test(skip=GATE_LEVEL)
async def test_modulator_constant_codes(dut):
    for code in (0, 1, 511, 512, 513, 2048, 4094, 4095):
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


@cocotb.test()
async def test_project(dut):
    dut._log.info("Start")

    # Set the clock period to 10 us (100 KHz)
    clock = Clock(dut.clk, 10, unit="us")
    cocotb.start_soon(clock.start())

    # Reset
    dut._log.info("Reset")
    dut.ena.value = 1
    dut.ui_in.value = 0
    dut.uio_in.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 10)
    dut.rst_n.value = 1

    dut._log.info("Test project behavior")

    # Set the input values you want to test
    dut.ui_in.value = 20
    dut.uio_in.value = 30

    # Wait for one clock cycle to see the output values
    await ClockCycles(dut.clk, 1)

    # The following assersion is just an example of how to check the output values.
    # Change it to match the actual expected output of your module:
    assert dut.uo_out.value == 50

    # Keep testing the module by changing the input values, waiting for
    # one or more clock cycles, and asserting the expected output values.
