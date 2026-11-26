`timescale 1ns / 1ps

module led_blink (
    input  wire        clk,       // 125 MHz system clock
    input  wire        rst,       // Active-high reset
    output reg  [3:0]  leds      // 4 user LEDs
);

    // Counter for creating a slow blink period
    // For a ~1 second blink at 125 MHz:
    //   count_max = 125_000_000 / 2  (half-period for toggle)
    //   =~ 62_500_000
    // Use a smaller divisor for visible simulation / faster demo
    // With 26 bits: max count = 2^26 = 67_108_864  (~0.54s half-period)
    parameter COUNT_MAX = 27'd62500000;
    reg [26:0] counter;
    reg        toggle;

    // Counter: counts up to COUNT_MAX then wraps
    always @(posedge clk or posedge rst) begin
        if (rst)
            counter <= 27'd0;
        else if (counter >= COUNT_MAX - 1)
            counter <= 27'd0;
        else
            counter <= counter + 1;
    end

    // Toggle flag when the counter reaches the max value
    always @(posedge clk or posedge rst) begin
        if (rst)
            toggle <= 1'b0;
        else if (counter >= COUNT_MAX - 1)
            toggle <= ~toggle;
        else
            toggle <= toggle;
    end

    // Drive LEDs: when toggle is high, turn all LEDs on; otherwise off
    always @(posedge clk or posedge rst) begin
        if (rst)
            leds <= 4'b0000;
        else
            leds <= toggle ? 4'b1111 : 4'b0000;
    end

endmodule
