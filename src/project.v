/*
 * Copyright (c) 2024 Your Name
 * SPDX-License-Identifier: Apache-2.0
 */

`default_nettype none

module tt_um_johnyeap_dac8 (
    input  wire [7:0] ui_in,    // Dedicated inputs
    output wire [7:0] uo_out,   // Dedicated outputs
    input  wire [7:0] uio_in,   // IOs: Input path
    output wire [7:0] uio_out,  // IOs: Output path
    output wire [7:0] uio_oe,   // IOs: Enable path (active high: 0=input, 1=output)
    input  wire       ena,      // always 1 when the design is powered, so you can ignore it
    input  wire       clk,      // clock
    input  wire       rst_n     // reset_n - low to reset
);

  wire [11:0] code;
  wire [11:0] ramp_code;
  wire dwa;
  wire ramp_enabled;
  wire [11:0] conversion_code = ramp_enabled ? ramp_code : code;

  dac_input input_capture (
      .clk(clk),
      .rst_n(rst_n),
      .load(uio_in[4]),
      .bus_code({uio_in[3:0], ui_in}),
      .bus_dwa(uio_in[5]),
      .bus_ramp(uio_in[6]),
      .code(code),
      .dwa(dwa),
      .ramp(ramp_enabled)
  );

  dac_ramp demo_ramp (
      .clk(clk),
      .rst_n(rst_n),
      .code(ramp_code)
  );

  dac_core conversion_core (
      .clk(clk),
      .rst_n(rst_n),
      .code(conversion_code),
      .dwa(dwa),
      .elements(uo_out)
  );

  assign uio_out = 8'd0;
  assign uio_oe  = 8'd0;
  wire _unused = &{ena, uio_in[7], 1'b0};

endmodule

module dac_input (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        load,
    input  wire [11:0] bus_code,
    input  wire        bus_dwa,
    input  wire        bus_ramp,
    output reg  [11:0] code,
    output reg         dwa,
    output reg         ramp
);

  (* ASYNC_REG = "TRUE" *) reg load_meta, load_sync;
  reg load_previous;

  always @(posedge clk) begin
    if (!rst_n) begin
      load_meta <= 1'b0;
      load_sync <= 1'b0;
      load_previous <= 1'b0;
      code <= 12'd0;
      dwa <= 1'b1;
      ramp <= 1'b0;
    end else begin
      load_meta <= load;
      load_sync <= load_meta;
      load_previous <= load_sync;

      // The controller holds the parallel bus stable around the LOAD pulse.
      if (load_sync && !load_previous) begin
        code <= bus_code;
        dwa <= bus_dwa;
        ramp <= bus_ramp;
      end
    end
  end

endmodule

module dac_ramp (
    input  wire        clk,
    input  wire        rst_n,
    output reg  [11:0] code
);

  reg [7:0] divider;

  always @(posedge clk) begin
    if (!rst_n) begin
      divider <= 8'd0;
      code <= 12'd0;
    end else begin
      divider <= divider + 8'd1;
      if (divider == 8'hff)
        code <= code + 12'd1;
    end
  end

endmodule

module dac_modulator (
    input  wire        clk,
    input  wire        rst_n,
    input  wire [11:0] code,
    output reg  [3:0]  count
);

  reg  [8:0] remainder;
  wire [9:0] fraction_sum = {1'b0, remainder} + {1'b0, code[8:0]};

  always @(posedge clk) begin
    if (!rst_n) begin
      remainder <= 9'd0;
      count <= 4'd0;
    end else begin
      remainder <= fraction_sum[8:0];
      count <= {1'b0, code[11:9]} + {3'b000, fraction_sum[9]};
    end
  end

endmodule

module dac_elements (
    input  wire       clk,
    input  wire       rst_n,
    input  wire [3:0] count,
    input  wire       dwa,
    output reg  [7:0] elements
);

  reg [2:0] pointer;
  wire [2:0] start = dwa ? pointer : 3'd0;
  wire [7:0] fixed_mask = {
    count > 4'd7, count > 4'd6, count > 4'd5, count > 4'd4,
    count > 4'd3, count > 4'd2, count > 4'd1, count > 4'd0
  };

  wire [7:0] rotate_one = start[0] ? {fixed_mask[6:0], fixed_mask[7]} : fixed_mask;
  wire [7:0] rotate_two = start[1] ? {rotate_one[5:0], rotate_one[7:6]} : rotate_one;
  wire [7:0] rotated = start[2] ? {rotate_two[3:0], rotate_two[7:4]} : rotate_two;

  always @(posedge clk) begin
    if (!rst_n) begin
      pointer <= 3'd0;
      elements <= 8'd0;
    end else begin
      // The three-bit sum wraps modulo eight, including when count is eight.
      pointer <= dwa ? pointer + count[2:0] : 3'd0;
      elements <= rotated;
    end
  end

endmodule

module dac_core (
    input  wire        clk,
    input  wire        rst_n,
    input  wire [11:0] code,
    input  wire        dwa,
    output wire [7:0]  elements
);

  wire [3:0] count;
  reg count_dwa;

  // The selector consumes the previous count and its matching mode.
  always @(posedge clk) begin
    if (!rst_n)
      count_dwa <= 1'b1;
    else
      count_dwa <= dwa;
  end

  dac_modulator modulator (
      .clk(clk),
      .rst_n(rst_n),
      .code(code),
      .count(count)
  );

  dac_elements selector (
      .clk(clk),
      .rst_n(rst_n),
      .count(count),
      .dwa(count_dwa),
      .elements(elements)
  );

endmodule
