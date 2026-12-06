`default_nettype none
`timescale 1ns / 1ps

/* This testbench just instantiates the module and makes some convenient wires
   that can be driven / tested by the cocotb test.py.
*/
module tb ();

  // Dump the signals to a FST file. You can view it with gtkwave or surfer.
  initial begin
    $dumpfile("tb.fst");
    $dumpvars(0, tb);
    #1;
  end

  // Wire up the inputs and outputs:
  reg clk;
  reg rst_n;
  reg ena;
  reg [7:0] ui_in;
  reg [7:0] uio_in;
  wire [7:0] uo_out;
  wire [7:0] uio_out;
  wire [7:0] uio_oe;
`ifdef GL_TEST
  wire VPWR = 1'b1;
  wire VGND = 1'b0;
`endif

  tt_um_johnyeap_dac8 user_project (

      // Include power ports for the Gate Level test:
`ifdef GL_TEST
      .VPWR(VPWR),
      .VGND(VGND),
`endif

      .ui_in  (ui_in),    // Dedicated inputs
      .uo_out (uo_out),   // Dedicated outputs
      .uio_in (uio_in),   // IOs: Input path
      .uio_out(uio_out),  // IOs: Output path
      .uio_oe (uio_oe),   // IOs: Enable path (active high: 0=input, 1=output)
      .ena    (ena),      // enable - goes high when design is selected
      .clk    (clk),      // clock
      .rst_n  (rst_n)     // not reset
  );

`ifndef GL_TEST
  wire [11:0] ramp_code;

  dac_ramp demo_ramp (
      .clk(clk),
      .rst_n(rst_n),
      .code(ramp_code)
  );

  reg capture_load, capture_bus_dwa, capture_bus_ramp;
  reg [11:0] capture_bus_code;
  wire capture_dwa, capture_ramp;
  wire [11:0] capture_code;

  dac_input input_capture (
      .clk(clk),
      .rst_n(rst_n),
      .load(capture_load),
      .bus_code(capture_bus_code),
      .bus_dwa(capture_bus_dwa),
      .bus_ramp(capture_bus_ramp),
      .code(capture_code),
      .dwa(capture_dwa),
      .ramp(capture_ramp)
  );

  reg [11:0] mod_code;
  wire [3:0] mod_count;

  dac_modulator modulator (
      .clk(clk),
      .rst_n(rst_n),
      .code(mod_code),
      .count(mod_count)
  );

  reg [3:0] element_count;
  reg element_dwa;
  wire [7:0] element_mask;

  dac_elements selector (
      .clk(clk),
      .rst_n(rst_n),
      .count(element_count),
      .dwa(element_dwa),
      .elements(element_mask)
  );

  reg [11:0] core_code;
  reg core_dwa;
  wire [7:0] core_mask;

  dac_core conversion_core (
      .clk(clk),
      .rst_n(rst_n),
      .code(core_code),
      .dwa(core_dwa),
      .elements(core_mask)
  );
`endif

endmodule
