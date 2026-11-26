TOP = tb_avalon_accel
WORK = work
FILELIST = filelist

all: sim

$(WORK):
	vlib $(WORK)

compile: $(WORK)
	vlog +acc -sv -f $(FILELIST)

sim: compile
	vsim -c $(TOP) -do "run -all; quit -f"

gui: compile
	vsim $(TOP) -do "add wave -r *; run -all"

clean:
	rm -rf $(WORK)
	rm -f transcript
	rm -f vsim.wlf
	rm -f *.wlf
	rm -f modelsim.ini

.PHONY: all compile sim gui clean
