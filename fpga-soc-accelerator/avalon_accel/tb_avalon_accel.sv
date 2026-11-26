`timescale 1ns/1ps

module tb_avalon_accel;

  logic clk;
  logic reset_n;

  initial begin
    clk = 1'b0;
    forever #5 clk = ~clk; // 100 MHz
  end

  // Avalon target/slave signals
  logic        avs_write;
  logic [31:0] avs_writedata;
  logic [31:0] avs_readdata;
  logic [5:0]  avs_address; 

  // Avalon initiator/master signals
  logic        avm_write;
  logic        avm_read;
  logic        avm_waitrequest;
  logic [31:0] avm_writedata;
  logic [31:0] avm_readdata;
  logic [31:0] avm_address;

  logic irq;

  // DUT
  avalon_accel dut (
    .clk            (clk),
    .reset_n        (reset_n),

    .avs_write      (avs_write),
    .avs_writedata  (avs_writedata),
    .avs_readdata   (avs_readdata),
    .avs_address    (avs_address),

    .avm_write      (avm_write),
    .avm_read       (avm_read),
    .avm_waitrequest(avm_waitrequest),
    .avm_writedata  (avm_writedata),
    .avm_readdata   (avm_readdata),
    .avm_address    (avm_address),

    .irq            (irq)
  );

  // Simple memory model
  logic [31:0] mem [0:8191];

  assign avm_readdata = mem[avm_address[31:2]];

  always @(posedge clk) begin
    if(avm_write && !avm_waitrequest) begin
      mem[avm_address[31:2]] <= avm_writedata;
    end
  end

  // Constants
  localparam logic [31:0] SRC_ADDR      = 32'h0000_1000;
  localparam logic [31:0] DEST_ECB_ADDR = 32'h0000_2000;
  localparam logic [31:0] DEST_CBC_ADDR = 32'h0000_3000;
  localparam int NUM_BLOCKS = 3;

  localparam logic [31:0] K0 = 32'h0102_0304;
  localparam logic [31:0] K1 = 32'h0506_0708;
  localparam logic [31:0] K2 = 32'h090A_0B0C;
  localparam logic [31:0] K3 = 32'h0D0E_0F10;

  // IV used only by CBC mode.
  // Hardware reconstructs IV as {IV1, IV0}.
  localparam logic [31:0] IV0 = 32'h89AB_CDEF;
  localparam logic [31:0] IV1 = 32'h0123_4567;

  localparam logic [31:0] CTRL_START    = 32'h0000_0001;
  localparam logic [31:0] CTRL_CBC_MODE = 32'h0000_0002;

  logic [127:0] key_full;
  assign key_full = {K3, K2, K1, K0};

  /*******************************
   * Avalon target write task
   *
   * Register map:
   * R0 -> K0
   * R1 -> K1
   * R2 -> K2
   * R3 -> K3
   * R4 -> src
   * R5 -> dest
   * R6 -> num
   * R7 -> ctrl/status
   *       bit 0: start / ack when written as 0
   *       bit 1: CBC mode enable
   * R8 -> IV0, low 32 bits
   * R9 -> IV1, high 32 bits
   *******************************/
  task automatic target_write(
    input logic [3:0]  reg_index,
    input logic [31:0] data
  );
    begin
      @(negedge clk);
      avs_address   = {reg_index, 2'b00};
      avs_writedata = data;
      avs_write     = 1'b1;

      @(negedge clk);
      avs_write     = 1'b0;
      avs_address   = 6'b0;
      avs_writedata = 32'b0;
    end
  endtask

  task automatic check_word(
    input logic [31:0] addr,
    input logic [31:0] expected
  );
    begin
      if(mem[addr[31:2]] !== expected) begin
        $display("[ERROR] addr=%h expected=%h got=%h",
                 addr, expected, mem[addr[31:2]]);
        $fatal;
      end else begin
        $display("[OK] addr=%h value=%h", addr, expected);
      end
    end
  endtask

  task automatic init_source_memory();
    begin
      /*******************************
       * Source memory initialization
       *
       * Block 0: word0 = 0x11111111, word1 = 0x22222222
       * Block 1: word0 = 0x33333333, word1 = 0x44444444
       * Block 2: word0 = 0x55555555, word1 = 0x66666666
       *******************************/
      mem[(SRC_ADDR + 32'h00) >> 2] = 32'h1111_1111;
      mem[(SRC_ADDR + 32'h04) >> 2] = 32'h2222_2222;

      mem[(SRC_ADDR + 32'h08) >> 2] = 32'h3333_3333;
      mem[(SRC_ADDR + 32'h0C) >> 2] = 32'h4444_4444;

      mem[(SRC_ADDR + 32'h10) >> 2] = 32'h5555_5555;
      mem[(SRC_ADDR + 32'h14) >> 2] = 32'h6666_6666;
    end
  endtask

  task automatic clear_dest_region(input logic [31:0] dest_addr);
    begin
      for(int i = 0; i < NUM_BLOCKS * 2; i++) begin
        mem[(dest_addr >> 2) + i] = 32'b0;
      end
    end
  endtask

  task automatic configure_accelerator(input logic [31:0] dest_addr);
    begin
      target_write(4'd0, K0);
      target_write(4'd1, K1);
      target_write(4'd2, K2);
      target_write(4'd3, K3);

      target_write(4'd4, SRC_ADDR);
      target_write(4'd5, dest_addr);
      target_write(4'd6, NUM_BLOCKS);

      // These two registers are ignored by ECB and used by CBC.
      target_write(4'd8, IV0);
      target_write(4'd9, IV1);
    end
  endtask

  task automatic wait_irq_and_ack();
    begin
      $display("[TB] Waiting for IRQ");
      wait(irq == 1'b1);
      $display("[TB] IRQ received");

      $display("[TB] Acknowledging interrupt");
      target_write(4'd7, 32'h0000_0000);

      repeat(2) @(posedge clk);

      if(irq !== 1'b0) begin
        $display("[ERROR] IRQ was not cleared");
        $fatal;
      end

      $display("[OK] IRQ cleared");
    end
  endtask

  task automatic start_accelerator(input bit cbc_mode);
    logic [31:0] ctrl_value;
    begin
      ctrl_value = CTRL_START;

      if(cbc_mode) begin
        ctrl_value = ctrl_value | CTRL_CBC_MODE;
      end

      target_write(4'd7, ctrl_value);
    end
  endtask

  task automatic check_ecb_result(input logic [31:0] dest_addr);
    logic [63:0] plaintext;
    logic [63:0] expected_ciphertext;
    begin
      $display("[TB] Checking ECB destination memory");

      for(int block_idx = 0; block_idx < NUM_BLOCKS; block_idx++) begin
        plaintext = {
          mem[(SRC_ADDR + block_idx*8 + 4) >> 2],
          mem[(SRC_ADDR + block_idx*8 + 0) >> 2]
        };

        expected_ciphertext = present_pkg::PCrypt(plaintext, key_full);

        check_word(dest_addr + block_idx*8 + 0, expected_ciphertext[31:0]);
        check_word(dest_addr + block_idx*8 + 4, expected_ciphertext[63:32]);
      end
    end
  endtask

  task automatic check_cbc_result(input logic [31:0] dest_addr);
    logic [63:0] plaintext;
    logic [63:0] mixed_plaintext;
    logic [63:0] expected_ciphertext;
    logic [63:0] previous_cipher;
    begin
      $display("[TB] Checking CBC destination memory");

      previous_cipher = {IV1, IV0};

      for(int block_idx = 0; block_idx < NUM_BLOCKS; block_idx++) begin
        plaintext = {
          mem[(SRC_ADDR + block_idx*8 + 4) >> 2],
          mem[(SRC_ADDR + block_idx*8 + 0) >> 2]
        };

        mixed_plaintext     = plaintext ^ previous_cipher;
        expected_ciphertext = present_pkg::PCrypt(mixed_plaintext, key_full);

        check_word(dest_addr + block_idx*8 + 0, expected_ciphertext[31:0]);
        check_word(dest_addr + block_idx*8 + 4, expected_ciphertext[63:32]);

        previous_cipher = expected_ciphertext;
      end
    end
  endtask

  task automatic run_ecb_test();
    begin
      $display("\n================ ECB TEST ================");
      clear_dest_region(DEST_ECB_ADDR);
      configure_accelerator(DEST_ECB_ADDR);

      $display("[TB] Starting accelerator in ECB mode");
      start_accelerator(1'b0);
      wait_irq_and_ack();
      check_ecb_result(DEST_ECB_ADDR);

      $display("[OK] ECB test passed");
    end
  endtask

  task automatic run_cbc_test();
    begin
      $display("\n================ CBC TEST ================");
      clear_dest_region(DEST_CBC_ADDR);
      configure_accelerator(DEST_CBC_ADDR);

      $display("[TB] Starting accelerator in CBC mode");
      start_accelerator(1'b1);
      wait_irq_and_ack();
      check_cbc_result(DEST_CBC_ADDR);

      $display("[OK] CBC test passed");
    end
  endtask

  // Timeout
  initial begin
    #100000;
    $display("[ERROR] Simulation timeout");
    $fatal;
  end

  // Main test
  initial begin
    reset_n         = 1'b0;
    avs_write       = 1'b0;
    avs_writedata   = 32'b0;
    avs_address     = 6'b0;
    avm_waitrequest = 1'b0;

    for(int i = 0; i < 8192; i++) begin
      mem[i] = 32'b0;
    end

    init_source_memory();

    repeat(5) @(posedge clk);
    reset_n = 1'b1;
    repeat(2) @(posedge clk);

    run_ecb_test();
    run_cbc_test();

    $display("\n[TB] All tests passed successfully");
    $finish;
  end

endmodule
