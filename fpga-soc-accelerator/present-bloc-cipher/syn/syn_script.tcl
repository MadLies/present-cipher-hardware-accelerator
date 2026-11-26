new_project -name present_syn -folder . -createimpl_name present_syn -force

#setup_design -manufacturer Altera -family "Stratix II" -part EP2S15F484C -speed 3
setup_design -manufacturer Altera -family "APEX 20KE" -part EP20K30EQC208 -speed -1
# setup_design -manufacturer Xilinx -family XC4000E -part 4025eHQ304 -speed -3
# setup_design -manufacturer Altera -family Stratix -part EP1S25F1020C -speed 5
setup_design -addio=false 
# setup_design -transformations=false
setup_design -frequency 50 -max_fanout=1000
setup_design -verilog=true
setup_design -edif=true

setup_design -compile_for_area=true

# black magic -- unsupported commands
setup_design -var altera_use_cascades=FALSE
setup_design -var altera_add_carry_sum=FALSE
# end black magic


add_input_file { ../src/present_pkg.sv ../src/SBox.sv ../src/present_dp.sv ../src/present_ctrl.sv ../src/present.sv }

compile


set_resource_assignment -instance * -style kSTYLE_LUT_LOGIC -design rtl
# set_resource_assignment -instance * -resource LUT -design rtl

synthesize

ungroup -all -hierarchy -force
auto_write present.v

#report_timing

save_impl
save_project
close_project

exit -f
#report_area ./DES_area.rep 

