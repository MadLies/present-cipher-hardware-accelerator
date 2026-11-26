.PHONY: all clean syn

DEP = present_pkg.sv SBox.sv present_dp.sv present_ctrl.sv present.sv 

vpath %v ../src

all:present.v

syn:
	precision -shell -file syn_script.tcl

present.v:$(DEP)
	precision -shell -file syn_script.tcl

clean:
	rm -f  present.v present.xdb present.xrf
	rm -rf present_syn
	rm -f  present_syn.psp
	rm -f  precision.log
