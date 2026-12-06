## How it works

The controller converts a 12-bit unsigned code into eight registered digital outputs. A first-order modulator varies how many outputs are high each clock. Eight external resistors and a low-pass filter average the outputs into an analog voltage. With matched resistors and ideal output levels, the average is `VL + (VH - VL) * code / 4096`.

Fixed mode uses the lowest-numbered elements first. Data-weighted averaging (DWA) rotates element use to reduce average error caused by resistor mismatch. The input code has 12-bit resolution. Analog accuracy depends on the output drivers, resistors, filtering, and buffers.

## How to test

Select the project and supply a continuous 1 MHz clock. Hold `rst_n` low for at least four clocks with `LOAD` low. Reset selects code zero and enables DWA.

Drive the low eight code bits on `ui[7:0]`, the high four on `uio[3:0]`, and the DWA mode on `uio[5]`. Drive `uio[6]` and `uio[7]` low. With `LOAD` (`uio[4]`) low, hold the code and mode stable for at least four clocks. Hold `LOAD` high for at least four clocks, then return it low and keep the bus stable for another four clocks. Leave at least four low clocks between pulses. The output first reflects the new command four rising edges after the first rising edge that samples `LOAD` high.

In fixed mode, code 0 drives all outputs low, code 512 drives only `uo[0]` high, and code 2048 drives `uo[3:0]` high. With DWA enabled at code 2048, the mask alternates between the lower and upper four outputs. For an analog check, allow at least 10 ms after each code change and measure the filtered output. With ideal 0 V and 3.3 V output levels, code 2048 averages to 1.65 V.

## External hardware

Connect each `uo` pin through its own 20 kΩ resistor to a common node. Add a 220 nF capacitor from that node to ground and buffer it with a unity-gain-stable op-amp. For a second filter stage, connect the buffer output through 2.49 kΩ to another 220 nF capacitor to ground and buffer that node before probing with a high-impedance oscilloscope input. Use a common ground and match the controller logic levels to the board.
