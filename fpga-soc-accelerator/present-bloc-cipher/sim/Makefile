PRESENT_DEP = present_pkg present_dp present_ctrl present present_tb

PRESENT_DEP_ = $(patsubst %,.%.done,$(PRESENT_DEP));

VSIM_CMD = @vsim -c -quiet
VLOG_CMD = @vlog +acc -nologo

vpath %.sv ../src .

.PHONY: all clean

all: sim
build: $(PRESENT_DEP_)

work:
	vlib work

.%.done:%.v | work
	$(VLOG_CMD) $<
	@touch $@

.%.done:%.sv | work
	$(VLOG_CMD) $<
	@touch $@

sim:build
	$(VSIM_CMD) present_tb -do "run -all"

clean:
	rm -rf work
	rm -f transcript
	rm -f vsim.wlf
	rm -rf .*.done

.SBox.done .present_dp.done .present_ctrl.done .present.done .present_tb.done:.present_pkg.done
