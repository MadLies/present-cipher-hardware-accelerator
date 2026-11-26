module present_reference();
    import present_pkg::*;

logic [63:0] D[0:3] = '{{64{1'b0}},{64{1'b0}},{64{1'b1}},{64{1'b1}}};
logic [128:0]K[0:3] = '{{128{1'b0}},{128{1'b1}},{128{1'b0}},{128{1'b1}}};

//`define DDEBUGG

initial
begin
    int i,s;
    logic [5:0] round;
    for (i=0;i<4;i++)
    begin
        $display ("%x %x",D[i],K[i]);
        for (round=1; round <= 31; round++)
        begin
`ifdef DDEBUGG
        $display ("round %d  start %x",round, D[i]);
`endif
            D[i] = D[i] ^ K[i][127-:64];
`ifdef DDEBUGG
        $display ("round %d  add K %x",round, D[i]);
`endif
            for (s=0; s<16;s++)
                D[i][63-s*4-:4] = fSBox(D[i][63-s*4-:4]);
`ifdef DDEBUGG
        $display ("round %d  sboxe %x",round, D[i]);
`endif
            D[i] = P(D[i]);
`ifdef DDEBUGG
        $display ("round %d  permu %x",round, D[i]);
`endif
            K[i] = SK(K[i]);
`ifdef DDEBUGG
        $display ("round %d  k rot %x",round, K[i]);
`endif
            K[i][127-:4] = fSBox(K[i][127-:4]);
            K[i][123-:4] = fSBox(K[i][123-:4]);
`ifdef DDEBUGG
        $display ("round %d  k box %x",round, K[i]);
`endif
            K[i][66-:5] = K[i][66-:5] ^ round;
`ifdef DDEBUGG
        $display ("round %d  key u %x",round, K[i]);
`endif
        end
        D[i] = D[i] ^ K[i][127-:64];
        $display ("%x",D[i]);
    end    
    $finish();
end
endmodule
