`timescale 1ns/10ps

`ifndef CLOCK_PERIOD
   `define CLOCK_PERIOD 10ns
`endif

module present_tb ();

import present_pkg::*;

logic clk = 0;
logic nrst = 0;
logic start = 0;
wire eoc;
logic [63:0] plaintext = '0;
logic [127:0]key = '0;
wire  [63:0] ciphertext;

logic [63:0] D[0:4] = '{
  {64{1'b0}},
  {64{1'b0}},
  {64{1'b1}},
  {64{1'b1}},
  64'h0123456789abcdef
};
logic [127:0]K[0:4] = '{
  {128{1'b0}},
  {128{1'b1}},
  {128{1'b0}},
  {128{1'b1}},
  128'h00112233445566778899aabbccddeeff
};

present uut    (
                    .clk(clk),
                    .nrst(nrst),
                    .start(start),
                    .eoc(eoc),
                    .plaintext(plaintext),
                    .key(key),
                    .ciphertext(ciphertext)
               );
// clock 
always #(`CLOCK_PERIOD/2) clk = !clk;

initial
   $display("---- clock periode %p",`CLOCK_PERIOD);

initial
begin
	 $display("Testing the 128bit   version of present");
    $display("Unrolled %3d times", ROUNDS_PER_CYCLE);
end

initial
begin
    int i;
    // reset
    repeat(4) @(negedge clk);
    nrst = 1;
    repeat(4) @(negedge clk);
    // start of test
    for (i=0; i<5; i++)
    begin
        @(negedge clk);
        plaintext = D[i];
        key       = K[i];
        start = 1;
        @(negedge clk);
        start = 0;
        forever @(posedge clk)
        begin
            if (eoc) break;
        end
        if (ciphertext == PCrypt(D[i],K[i]))
            $display ("%x (+) %x -> %x",D[i], K[i], ciphertext);
        else
            $display ("%x (+) %x -> %x !!error!! should be %x",D[i], K[i], ciphertext,PCrypt(D[i],K[i]));
    end
    $finish();
end

endmodule
