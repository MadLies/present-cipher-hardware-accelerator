.PHONY: build sim gui clean

build: | work
	vlog +acc -f filelist

sim: build
	vsim -c testbench -do "run -all; quit"

gui: build
	vsim testbench -do wave.do

work:
	vlib $@

clean:
	rm -fr work
	rm -f transcript
	rm -f *.wlf