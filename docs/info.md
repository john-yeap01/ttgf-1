<!---

This file is used to generate your project datasheet. Please fill in the information below and delete any unused
sections.

You can also include images in this folder and reference them in the markdown. Each image must be less than
512 kb in size, and the combined size of all images must be less than 1 MB.
-->

## How it works

This template baseline adds two unsigned 8-bit inputs. Drive operand A on `ui[7:0]` and operand B on `uio[7:0]`. Read the low eight bits of the sum on `uo[7:0]`. The output wraps modulo 256 and updates combinationally.

## How to test

Select the project and configure the bidirectional pins as inputs to the chip. Drive A = 20 and B = 30, then read 50 on the dedicated outputs. To check wraparound, drive A = 200 and B = 100 and read 44. The existing cocotb test checks the first case.

## External hardware

A compatible Tiny Tapeout carrier or demo board can drive the inputs and read the outputs.
