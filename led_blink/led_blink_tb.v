`timescale 1ns / 1ps

`define CLOCK_PERIOD 8.0

module tb_led_blink;

    // Testbench signals
    reg clk;
    reg rst;
    wire [3:0] leds;

    // Instantiate the DUT
    led_blink dut (
        .clk  (clk),
        .rst  (rst),
        .leds (leds)
    );

    // Clock generation
    initial begin
        clk = 1'b0;
        forever #(`CLOCK_PERIOD / 2) clk = ~clk;
    end

    // Stimulus
    initial begin
        // Initialize inputs
        rst = 1'b1;

        // Assert reset for 100 ns
        #100;

        // Deassert reset
        rst = 1'b0;

        // Wait for the blink to cycle - let it run for a while
        #2000000000;  // 2 seconds

        // Finish simulation
        $display("Simulation finished.");
        $finish;
    end

    // Monitor
    initial begin
        $monitor("Time=%0t clk=%b rst=%b leds=%b", $time, clk, rst, leds);
    end

endmodule
