module avalon_accel(
  input  clk,
  input  reset_n,
  // target interface
  input         avs_write,
  input  [31:0] avs_writedata,
  output logic [31:0] avs_readdata,
  input  [5:0]  avs_address,
  // initiator interface
  output        avm_write,
  output        avm_read,
  input         avm_waitrequest,
  output [31:0] avm_writedata,
  input  [31:0] avm_readdata,
  output [31:0] avm_address,
  // interrupt
  output irq
);

/*******************************
* Registers
  R0  -> K0
  R1  -> K1
  R2  -> K2
  R3  -> K3
  R4  -> src
  R5  -> dest
  R6  -> num
  R7  -> ctrl/status
         bit 0: start / ack when written as 0
         bit 1: CBC mode enable
  R8  -> IV0  least significant 32 bits
  R9  -> IV1  most significant 32 bits
*******************************/
logic [31:0] R[0:9];

// Aliases
wire [3:0][31:0] key_reg       = {R[3], R[2], R[1], R[0]};
wire [31:0]      src_addr_reg  = R[4];
wire [31:0]      dest_addr_reg = R[5];
wire [31:0]      num_blk_reg   = R[6];
wire [31:0]      ctrl_reg      = R[7];
wire [31:0]      iv0_reg       = R[8];
wire [31:0]      iv1_reg       = R[9];

// Address decoding
// R0..R7 are decoded only from avs_address[4:2].
// R8..R9 (IV0/IV1) are selected only when bit 5 is exactly 1.
wire [2:0] base_reg_index = avs_address[4:2];
wire       iv_bank        = (avs_address[5] === 1'b1);

wire start_dma    = ctrl_reg[0];
wire mode_cbc_cfg = ctrl_reg[1];
wire ctrl_write   = avs_write && !iv_bank && (base_reg_index == 3'd7);
wire ack_irq      = ctrl_write && (avs_writedata[0] == 1'b0);

// FSM States
// S_PREPARE_CIPHER_INPUT selects the value sent to PRESENT:
//   ECB: plaintext block
//   CBC: plaintext block XOR previous ciphertext / IV
//
typedef enum logic [3:0] {
  S_IDLE,
  S_READ0,
  S_READ1,
  S_PREPARE_CIPHER_INPUT,
  S_CIPHER_START,
  S_CIPHER_WAIT,
  S_WRITE0,
  S_WRITE1,
  S_IRQ,
  S_WAIT_ACK
} state_t;
state_t state;

wire busy = (state != S_IDLE) && (state != S_WAIT_ACK);

// Internal Registers
logic [31:0] word0;
logic [31:0] word1;
logic [31:0] out0;
logic [31:0] out1;
logic [31:0] block_idx;
logic irq_reg;

// CBC internal state
logic        cbc_active;
logic [63:0] previous_cipher;
logic [63:0] cipher_input;

// Internal Signals
logic        avm_write_int;
logic        avm_read_int;
logic [31:0] avm_writedata_int;
logic [31:0] avm_address_int;

assign avm_write     = avm_write_int;
assign avm_read      = avm_read_int;
assign avm_writedata = avm_writedata_int;
assign avm_address   = avm_address_int;

assign irq = irq_reg;

// Read and Write Registers
always_ff @(posedge clk or negedge reset_n) begin
  if(!reset_n) begin
    for(int i = 0; i < 10; i++) begin
      R[i] <= '0;
    end
  end else if(avs_write) begin
    if(iv_bank) begin
      // Extended register bank: IV registers
      case(base_reg_index)
        0: R[8] <= avs_writedata; 
        1: R[9] <= avs_writedata; 
        default: ;
      endcase
    end else begin
      case(base_reg_index)
        3'd0: R[0] <= avs_writedata; // 0x00 -> K0
        3'd1: R[1] <= avs_writedata; // 0x04 -> K1
        3'd2: R[2] <= avs_writedata; // 0x08 -> K2
        3'd3: R[3] <= avs_writedata; // 0x0c -> K3
        3'd4: R[4] <= avs_writedata; // 0x10 -> SRC
        3'd5: R[5] <= avs_writedata; // 0x14 -> DEST
        3'd6: R[6] <= avs_writedata; // 0x18 -> NUM
        3'd7: R[7] <= avs_writedata; // 0x1c -> CTRL
        default: ;
      endcase
    end
  end
end

always_comb begin
  avs_readdata = 32'b0;

  if(iv_bank) begin
    case(base_reg_index)
      3'd0: avs_readdata = R[8]; // 0x20 -> IV0
      3'd1: avs_readdata = R[9]; // 0x24 -> IV1
      default: avs_readdata = 32'b0;
    endcase
  end else begin
    case(base_reg_index)
      3'd0: avs_readdata = R[0];          // K0
      3'd1: avs_readdata = R[1];          // K1
      3'd2: avs_readdata = R[2];          // K2
      3'd3: avs_readdata = R[3];          // K3
      3'd4: avs_readdata = R[4];          // SRC
      3'd5: avs_readdata = R[5];          // DEST
      3'd6: avs_readdata = R[6];          // NUM
      3'd7: avs_readdata = {31'b0, busy}; // CTRL/status
      default: avs_readdata = 32'b0;
    endcase
  end
end

// Present interface
logic        present_start;
logic        present_eoc;
logic [63:0] present_plaintext;
logic [127:0] present_key;
logic [63:0] present_ciphertext;

assign present_plaintext = cipher_input;
assign present_key       = {R[3], R[2], R[1], R[0]};

assign present_start = (state == S_CIPHER_START);

present u_present (
  .clk        (clk),
  .nrst       (reset_n),
  .start      (present_start),
  .eoc        (present_eoc),
  .plaintext  (present_plaintext),
  .key        (present_key),
  .ciphertext (present_ciphertext)
);

// Comb Logic
always_comb begin
  avm_write_int     = 0;
  avm_read_int      = 0;
  avm_writedata_int = 0;
  avm_address_int   = 0;

  case(state)
    S_READ0: begin
      avm_read_int    = 1;
      avm_address_int = src_addr_reg + (block_idx << 3);
    end

    S_READ1: begin
      avm_read_int    = 1;
      avm_address_int = src_addr_reg + (block_idx << 3) + 4;
    end

    S_WRITE0: begin
      avm_write_int     = 1;
      avm_address_int   = dest_addr_reg + (block_idx << 3);
      avm_writedata_int = out0;
    end

    S_WRITE1: begin
      avm_write_int     = 1;
      avm_address_int   = dest_addr_reg + (block_idx << 3) + 4;
      avm_writedata_int = out1;
    end

    default: begin
      avm_write_int     = 0;
      avm_read_int      = 0;
      avm_writedata_int = 0;
      avm_address_int   = 0;
    end
  endcase
end

// FSM sequential logic
always_ff @(posedge clk or negedge reset_n) begin
  if(!reset_n) begin
    state           <= S_IDLE;
    block_idx       <= 0;
    word0           <= 0;
    word1           <= 0;
    out0            <= 0;
    out1            <= 0;
    irq_reg         <= 0;
    cbc_active      <= 0;
    previous_cipher <= 0;
    cipher_input    <= 0;
  end else begin
    case(state)
      S_IDLE: begin
        irq_reg         <= 0;
        block_idx       <= 0;
        cbc_active      <= 0;
        previous_cipher <= 0;
        cipher_input    <= 0;

        if(start_dma) begin
          cbc_active <= mode_cbc_cfg;

          if(mode_cbc_cfg) begin
            previous_cipher <= {iv1_reg, iv0_reg};
          end

          if(num_blk_reg == 0) begin
            state <= S_IRQ;
          end else begin
            state <= S_READ0;
          end
        end
      end

      S_READ0: begin
        if(!avm_waitrequest) begin
          word0 <= avm_readdata;
          state <= S_READ1;
        end
      end

      S_READ1: begin
        if(!avm_waitrequest) begin
          word1 <= avm_readdata;
          state <= S_PREPARE_CIPHER_INPUT;
        end
      end

      S_PREPARE_CIPHER_INPUT: begin
        if(cbc_active) begin
          cipher_input <= {word1, word0} ^ previous_cipher;
        end else begin
          cipher_input <= {word1, word0};
        end

        state <= S_CIPHER_START;
      end

      S_CIPHER_START: begin
        state <= S_CIPHER_WAIT;
      end

      S_CIPHER_WAIT: begin
        if(present_eoc) begin
          out0 <= present_ciphertext[31:0];
          out1 <= present_ciphertext[63:32];

          if(cbc_active) begin
            previous_cipher <= present_ciphertext;
          end

          state <= S_WRITE0;
        end
      end

      S_WRITE0: begin
        if(!avm_waitrequest) begin
          state <= S_WRITE1;
        end
      end

      S_WRITE1: begin
        if(!avm_waitrequest) begin
          if(block_idx + 1 >= num_blk_reg) begin
            state <= S_IRQ;
          end else begin
            block_idx <= block_idx + 1;
            state     <= S_READ0;
          end
        end
      end

      S_IRQ: begin
        irq_reg <= 1;
        state   <= S_WAIT_ACK;
      end

      S_WAIT_ACK: begin
        if(ack_irq) begin
          irq_reg <= 0;
          state   <= S_IDLE;
        end
      end

      default: begin
        state <= S_IDLE;
      end
    endcase
  end
end

endmodule
