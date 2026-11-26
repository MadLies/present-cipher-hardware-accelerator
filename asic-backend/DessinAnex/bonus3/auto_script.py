#!/usr/bin/env python3

from pathlib import Path
import argparse
import csv
import json
import math
import re
import shutil
import subprocess
import sys
import time


LICENSE_MAX_RETRIES = 3
LICENSE_WAIT_SECONDS = 120
SCRIPT_VERSION = "2026-06-10-strict-cycle-parser-v3"


# ============================================================
# Command execution utilities
# ============================================================

def is_license_error(text):
    """
    Detect common Cadence / license server failures.
    """
    patterns = [
        "cannot obtain",
        "license checkout failed",
        "checkout failed",
        "requested product license is not currently available",
        "cannot get license",
        "failed to check out license",
        "license is not currently available",
    ]

    lower_text = text.lower()
    return any(pattern in lower_text for pattern in patterns)


def run_cmd(cmd, cwd, log_file, check=True):
    """
    Run a command, print output to terminal, and save output to log_file.

    If the command fails due to a license problem, wait 2 minutes and retry
    up to 3 times.
    """
    log_file.parent.mkdir(parents=True, exist_ok=True)

    final_text = ""
    final_rc = None

    with log_file.open("w", encoding="utf-8", errors="replace") as f:
        for attempt in range(1, LICENSE_MAX_RETRIES + 2):
            header = (
                f"\n[RUN] {' '.join(cmd)}  cwd={cwd}\n"
                f"[ATTEMPT] {attempt}/{LICENSE_MAX_RETRIES + 1}\n"
            )

            print(header, end="")
            f.write(header)
            f.flush()

            proc = subprocess.Popen(
                cmd,
                cwd=cwd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
            )

            output_lines = []

            for line in proc.stdout:
                print(line, end="")
                f.write(line)
                output_lines.append(line)

            rc = proc.wait()
            attempt_text = "".join(output_lines)

            final_text = attempt_text
            final_rc = rc

            if rc == 0:
                return final_text, final_rc

            if is_license_error(attempt_text) and attempt <= LICENSE_MAX_RETRIES:
                msg = (
                    f"\n[LICENSE ERROR] License problem detected.\n"
                    f"[WAIT] Waiting {LICENSE_WAIT_SECONDS} seconds before retry "
                    f"{attempt + 1}/{LICENSE_MAX_RETRIES + 1}...\n"
                )

                print(msg, end="")
                f.write(msg)
                f.flush()

                time.sleep(LICENSE_WAIT_SECONDS)
                continue

            break

    if check and final_rc != 0:
        raise RuntimeError(
            f"Command failed with return code {final_rc}: {' '.join(cmd)}\n"
            f"See log: {log_file}"
        )

    return final_text, final_rc


def run_make_clean_then(target, cwd, logs_dir, log_prefix, check=True):
    """
    Run:
        make clean
        make <target>
    """
    clean_log = logs_dir / f"{log_prefix}_clean.log"
    run_cmd(["make", "clean"], cwd=cwd, log_file=clean_log, check=True)

    target_log = logs_dir / f"{log_prefix}_{target}.log"
    text, rc = run_cmd(["make", target], cwd=cwd, log_file=target_log, check=check)

    return text, rc, target_log


# ============================================================
# Configuration edition
# ============================================================

def get_defglobalvar(config_file, var_name):
    """
    Read a value from a line like:
        defGlobalVar CLK_PERIOD 5478
        defGlobalVar UNROLL_FCTR 2
    """
    text = config_file.read_text(encoding="utf-8", errors="replace")

    pattern = rf"^\s*defGlobalVar\s+{re.escape(var_name)}\s+(\S+)"
    match = re.search(pattern, text, flags=re.MULTILINE)

    if not match:
        raise RuntimeError(f"Could not find {var_name} in {config_file}")

    return match.group(1)


def set_defglobalvar(config_file, var_name, value):
    """
    Replace a line like:
        defGlobalVar CLK_PERIOD 5478
        defGlobalVar UNROLL_FCTR 2

    inside:
        design/design_conf/design_def.tcl
    """
    text = config_file.read_text(encoding="utf-8", errors="replace")

    pattern = rf"(^\s*defGlobalVar\s+{re.escape(var_name)}\s+)(\S+)(\s*(?:#.*)?$)"
    replacement = rf"\g<1>{value}\g<3>"

    new_text, n = re.subn(
        pattern,
        replacement,
        text,
        count=1,
        flags=re.MULTILINE,
    )

    if n != 1:
        raise RuntimeError(
            f"Could not find exactly one {var_name} definition in {config_file}"
        )

    config_file.write_text(new_text, encoding="utf-8")


def set_clk_period(config_file, clk_period):
    set_defglobalvar(config_file, "CLK_PERIOD", int(clk_period))


def set_unroll_fctr(config_file, unroll_fctr):
    set_defglobalvar(config_file, "UNROLL_FCTR", int(unroll_fctr))


# ============================================================
# QoR / timing / area parsing
# ============================================================

def parse_qor_report(qor_file, clock_name="main_clock"):
    """
    Parse the final QoR report:
        syn/reports/<top_module>.qor.rpt

    Extracted data:
        - clock period
        - slack
        - TNS
        - violating paths
        - total area
        - cell area
        - net area
    """
    if not qor_file.exists():
        raise RuntimeError(f"QoR report not found: {qor_file}")

    text = qor_file.read_text(encoding="utf-8", errors="replace")

    period = None
    slack = None
    tns = None
    violating_paths = None
    timing_raw = None

    cell_area = None
    net_area = None
    total_area = None

    for line in text.splitlines():
        stripped = line.strip()

        if not stripped:
            continue

        tokens = stripped.split()

        # Clock period row example:
        #   SS_view main_clock 44934.0
        if clock_name in tokens:
            idx = tokens.index(clock_name)

            if len(tokens) == idx + 2:
                try:
                    period = float(tokens[idx + 1])
                except ValueError:
                    pass

            # Timing row examples:
            #   main_clock 0.0 0.0 0
            #   SS_view main_clock 0.0 0.0 0
            if len(tokens) >= idx + 4:
                try:
                    candidate_slack = float(tokens[idx + 1])
                    candidate_tns = float(tokens[idx + 2])
                    candidate_violating_paths = int(float(tokens[idx + 3]))

                    slack = candidate_slack
                    tns = candidate_tns
                    violating_paths = candidate_violating_paths
                    timing_raw = stripped
                except ValueError:
                    pass

        if stripped.startswith("Cell Area"):
            try:
                cell_area = float(tokens[-1])
            except ValueError:
                pass

        elif stripped.startswith("Net Area"):
            try:
                net_area = float(tokens[-1])
            except ValueError:
                pass

        elif stripped.startswith("Total Area"):
            try:
                total_area = float(tokens[-1])
            except ValueError:
                pass

    if slack is None or tns is None or violating_paths is None:
        raise RuntimeError(
            f"Could not parse timing row for clock '{clock_name}' from {qor_file}"
        )

    epsilon = 1e-9
    ok = slack >= -epsilon and violating_paths == 0

    return {
        "period_ps": period,
        "slack": slack,
        "tns": tns,
        "violating_paths": violating_paths,
        "ok": ok,
        "source": "qor_report",
        "raw": timing_raw,
        "cell_area": cell_area,
        "net_area": net_area,
        "total_area": total_area,
        "qor_file": str(qor_file),
    }


# ============================================================
# Phase 1 clock stepping strategy
# ============================================================

def compute_phase1_next_clk(
    clk,
    current_result,
    history,
    fixed_small_slack_mode,
    small_slack_threshold,
    small_slack_step,
):
    """
    Compute next CLK_PERIOD during Phase 1.

    Normal rule:
        next_clk = clk - 2 * slack

    Fast small-slack mode:
        If the previous 2 successful Phase 1 iterations had slack < threshold,
        reduce CLK_PERIOD by a fixed step.

    Fixed-step mode continues until:
        - current_slack * 2 > small_slack_step
          -> return to normal rule
        - synthesis fails
          -> handled outside by switching to binary search
    """
    current_slack = float(current_result["slack_ps"])

    previous_phase1_ok = [
        row for row in history[:-1]
        if row.get("phase") == "clk_minus_2_slack" and row.get("ok")
    ]

    last_two_small = False

    if len(previous_phase1_ok) >= 2:
        last_two = previous_phase1_ok[-2:]
        last_two_small = all(
            0 <= float(row.get("slack_ps", 0)) < small_slack_threshold
            for row in last_two
        )

    if fixed_small_slack_mode or last_two_small:
        if current_slack * 2 > small_slack_step:
            fixed_small_slack_mode = False
            step = 2 * current_slack
            reason = (
                f"normal step restored because 2*slack={2 * current_slack} "
                f"> {small_slack_step}"
            )
        else:
            fixed_small_slack_mode = True
            step = small_slack_step
            reason = (
                f"fixed small-slack step={small_slack_step} ps "
                f"because previous two Phase 1 slacks were "
                f"< {small_slack_threshold} ps"
            )
    else:
        step = 2 * current_slack
        reason = f"normal step 2*slack={step}"

    next_clk = int(round(clk - step))

    if next_clk >= clk:
        next_clk = clk - 1
        reason += " | adjusted to avoid repeating same CLK"

    if next_clk <= 0:
        next_clk = max(1, clk // 2)
        reason += " | adjusted because next CLK was <= 0"

    return next_clk, fixed_small_slack_mode, reason


# ============================================================
# Synthesis flow
# ============================================================

def run_synthesis_for_clk(
    project_dir,
    clk_period,
    logs_dir,
    config_file,
    attempt_id,
    top_module,
    clock_name,
):
    """
    Set CLK_PERIOD, then run:
        cd syn
        make clean
        make syn

    After synthesis finishes, read final timing from:
        syn/reports/<top_module>.qor.rpt
    """
    syn_dir = project_dir / "syn"

    set_clk_period(config_file, clk_period)

    log_prefix = f"{attempt_id:03d}_clk_{int(clk_period)}"

    qor_report = syn_dir / "reports" / f"{top_module}.qor.rpt"
    timing_report = syn_dir / "reports" / f"{top_module}.timing.rpt"
    area_report = syn_dir / "reports" / f"{top_module}.area.rpt"

    # Avoid parsing an old report if synthesis fails before generating a new one.
    for old_report in [qor_report, timing_report, area_report]:
        if old_report.exists():
            old_report.unlink()

    _text, rc, log_file = run_make_clean_then(
        target="syn",
        cwd=syn_dir,
        logs_dir=logs_dir,
        log_prefix=log_prefix,
        check=False,
    )

    if rc != 0:
        raise RuntimeError(
            f"make syn failed.\n"
            f"CLK_PERIOD={clk_period}\n"
            f"See log: {log_file}"
        )

    timing = parse_qor_report(qor_report, clock_name=clock_name)

    saved_qor_report = logs_dir / f"{log_prefix}.qor.rpt"
    saved_timing_report = logs_dir / f"{log_prefix}.timing.rpt"
    saved_area_report = logs_dir / f"{log_prefix}.area.rpt"

    shutil.copy2(qor_report, saved_qor_report)

    if timing_report.exists():
        shutil.copy2(timing_report, saved_timing_report)
    else:
        saved_timing_report = None

    if area_report.exists():
        shutil.copy2(area_report, saved_area_report)
    else:
        saved_area_report = None

    result = {
        "clk_period_ps": int(clk_period),
        "qor_period_ps": timing["period_ps"],
        "slack_ps": timing["slack"],
        "tns_ps": timing["tns"],
        "violating_paths": timing["violating_paths"],
        "ok": timing["ok"],
        "timing_source": timing["source"],
        "timing_raw": timing["raw"],
        "area": timing["total_area"],
        "cell_area": timing["cell_area"],
        "net_area": timing["net_area"],
        "log_file": str(log_file),
        "qor_file": str(saved_qor_report),
        "timing_report": str(saved_timing_report) if saved_timing_report else "",
        "area_report": str(saved_area_report) if saved_area_report else "",
        "return_code": rc,
    }

    status = "YES" if result["ok"] else "NO"

    print(
        f"\n[RESULT] CLK_PERIOD={clk_period} ps | "
        f"slack={result['slack_ps']} ps | "
        f"TNS={result['tns_ps']} ps | "
        f"violating_paths={result['violating_paths']} | "
        f"timing={status}"
    )

    if result["area"] is not None:
        print(f"[AREA] Total Area={result['area']}")

    print(f"[QOR] {saved_qor_report}")

    return result


# ============================================================
# Simulation parsing for cycle extraction
# ============================================================

TIME_UNIT_TO_PS = {
    "FS": 1e-3,
    "PS": 1.0,
    "NS": 1e3,
    "US": 1e6,
    "MS": 1e9,
    "S": 1e12,
}


def _median(values):
    ordered = sorted(values)
    n = len(ordered)
    mid = n // 2
    if n % 2 == 1:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / 2.0


def _as_int_if_close(value, tolerance=1e-6):
    if value is None:
        return None
    rounded = round(value)
    if abs(value - rounded) <= tolerance:
        return int(rounded)
    return value


def _time_to_ps(value, unit):
    unit = unit.upper()
    if unit not in TIME_UNIT_TO_PS:
        raise RuntimeError(f"Unsupported time unit in simulation output: {unit}")
    return float(value) * TIME_UNIT_TO_PS[unit]


def _short_log_excerpt(text, max_lines=80):
    """
    Return a useful excerpt of the captured make sim output for debugging.
    Prefer lines containing xcelium/run/clock/Unrolled/assertion/finish.
    """
    interesting = []
    for line in text.splitlines():
        lower = line.lower()
        if (
            "xcelium" in lower
            or "clock period" in lower
            or "unrolled" in lower
            or "assertion" in lower
            or "has passed" in lower
            or "simulation complete" in lower
            or "$finish" in lower
        ):
            interesting.append(line)

    if not interesting:
        interesting = text.splitlines()

    return "\n".join(interesting[:max_lines])


def parse_functional_sim_log(sim_log, fallback_clk_period_ps=None, fallback_unroll_fctr=None):
    """
    Parse ONLY the captured output of `make sim` saved by run_cmd.

    Expected useful lines, for example:
        ---- clock period 1000000
        Unrolled   1 times
        xmsim: *N,ASRTST (...): (time 41500 NS) Assertion ... has passed
        xmsim: *N,ASRTST (...): (time 75500 NS) Assertion ... has passed

    Cycle extraction rule:
        cycles_per_op = median(delta_time_between_consecutive_passed_assertions_ps) / clock_period_ps

    Important:
        There is intentionally NO fallback to 64 / UNROLL. If the script cannot
        find at least two passed assertions in the captured make sim output, it
        stops with an error instead of producing incorrect metrics.
    """
    path = Path(sim_log)
    if not path.exists():
        raise RuntimeError(f"Simulation log not found: {path}")

    text = path.read_text(encoding="utf-8", errors="replace")

    clock_period_ps = None
    clock_match = re.search(
        r"----\s*clock\s+period\s+([0-9]+(?:\.[0-9]+)?)",
        text,
        flags=re.IGNORECASE,
    )
    if not clock_match:
        # More permissive variant, still only from the captured make sim output.
        clock_match = re.search(
            r"clock\s+period\s+([0-9]+(?:\.[0-9]+)?)",
            text,
            flags=re.IGNORECASE,
        )

    if clock_match:
        clock_period_ps = float(clock_match.group(1))

    if clock_period_ps is None or clock_period_ps <= 0:
        excerpt = _short_log_excerpt(text)
        raise RuntimeError(
            "Could not parse '---- clock period <value>' from captured make sim output.\n"
            f"Simulation log: {path}\n"
            "Useful captured-output excerpt:\n"
            f"{excerpt}"
        )

    unroll_from_log = None
    unroll_match = re.search(
        r"Unrolled\s+([0-9]+)\s+times",
        text,
        flags=re.IGNORECASE,
    )
    if unroll_match:
        unroll_from_log = int(unroll_match.group(1))
    elif fallback_unroll_fctr is not None:
        # The cycle calculation does not depend on this fallback; it is metadata only.
        unroll_from_log = int(fallback_unroll_fctr)

    assertion_events = []

    for line_no, line in enumerate(text.splitlines(), start=1):
        lower = line.lower()
        if "assertion" not in lower or "has passed" not in lower:
            continue

        time_match = re.search(
            r"\(time\s+([0-9]+(?:\.[0-9]+)?)\s*([fpnum]?s)\)",
            line,
            flags=re.IGNORECASE,
        )

        if not time_match:
            continue

        time_value = float(time_match.group(1))
        time_unit = time_match.group(2).upper()
        time_ps = _time_to_ps(time_value, time_unit)

        assertion_events.append(
            {
                "assertion_index": len(assertion_events) + 1,
                "line_number": line_no,
                "time_value_original": time_value,
                "time_unit_original": time_unit,
                "time_ps": time_ps,
                "line": line.strip(),
            }
        )

    if len(assertion_events) < 2:
        excerpt = _short_log_excerpt(text)
        raise RuntimeError(
            "Could not compute cycles: fewer than two passed assertion timestamps were found "
            "in the captured make sim output.\n"
            f"Found assertions with timestamps: {len(assertion_events)}\n"
            f"Simulation log: {path}\n"
            "Expected lines like: (time 41500 NS) Assertion ... has passed\n"
            "Useful captured-output excerpt:\n"
            f"{excerpt}"
        )

    assertion_times_ps = [event["time_ps"] for event in assertion_events]

    assertion_delta_details = []
    deltas_ps = []

    for previous, current in zip(assertion_events, assertion_events[1:]):
        delta_ps = current["time_ps"] - previous["time_ps"]
        if delta_ps <= 0:
            continue

        deltas_ps.append(delta_ps)
        assertion_delta_details.append(
            {
                "from_assertion_index": previous["assertion_index"],
                "to_assertion_index": current["assertion_index"],
                "from_time_ps": previous["time_ps"],
                "to_time_ps": current["time_ps"],
                "delta_ps": delta_ps,
                "delta_ns": delta_ps / 1000.0,
                "raw_cycles": delta_ps / clock_period_ps,
            }
        )

    if not deltas_ps:
        raise RuntimeError(
            "Could not compute cycles: assertion timestamps were found, but no positive "
            "delta exists between consecutive assertions."
        )

    selected_delta_ps = _median(deltas_ps)
    cycles_per_op_raw = selected_delta_ps / clock_period_ps
    cycles_per_op = _as_int_if_close(cycles_per_op_raw)
    top_ns_from_sim = selected_delta_ps / 1000.0

    finish_time_ps = None
    finish_time_event = None
    finish_match = re.search(
        r"Simulation\s+complete.*?time\s+([0-9]+(?:\.[0-9]+)?)\s*([fpnum]?s)",
        text,
        flags=re.IGNORECASE,
    )
    if finish_match:
        finish_value = float(finish_match.group(1))
        finish_unit = finish_match.group(2).upper()
        finish_time_ps = _time_to_ps(finish_value, finish_unit)
        finish_time_event = {
            "time_value_original": finish_value,
            "time_unit_original": finish_unit,
            "time_ps": finish_time_ps,
        }

    cycle_formula = (
        "Cycles = median(delta_between_consecutive_passed_assertions_ps) / "
        "clock_period_ps"
    )

    return {
        "parsed_source": "make_sim_captured_output_only",
        "cycle_source": "assertion_time_delta_from_make_sim_output",
        "cycle_formula": cycle_formula,
        "clock_period_ps_from_sim": clock_period_ps,
        "clock_period_ps_used": clock_period_ps,
        "unroll_from_sim": unroll_from_log,
        "assertion_count": len(assertion_events),
        "assertion_events": assertion_events,
        "assertion_times_ps": assertion_times_ps,
        "assertion_delta_details": assertion_delta_details,
        "assertion_deltas_ps": deltas_ps,
        "selected_delta_ps": selected_delta_ps,
        "selected_delta_ns": selected_delta_ps / 1000.0,
        "cycles_per_op_raw": cycles_per_op_raw,
        "cycles_per_op": cycles_per_op,
        "top_ns_from_sim": top_ns_from_sim,
        "finish_time_ps": finish_time_ps,
        "finish_time_event": finish_time_event,
        "sim_log": str(path),
    }


def save_cycle_calculation_details(sim_metrics, results_dir):
    """
    Save a dedicated JSON file with all values used to compute Cycles.
    """
    if not sim_metrics:
        return None

    details_file = Path(results_dir) / "cycle_calculation_details.json"
    details_file.write_text(json.dumps(sim_metrics, indent=2), encoding="utf-8")
    sim_metrics["cycle_details_file"] = str(details_file)
    return details_file


def run_functional_sim_flow(
    project_dir,
    logs_dir,
    sim_dir_name,
    clk_period_ps,
    unroll_fctr,
):
    """
    Run functional simulation to extract cycles:
        cd <sim_dir_name>
        make clean
        make sim

    The cycle parser reads only the captured output of this make sim command,
    stored in logs/functional_sim_sim.log by run_cmd.
    """
    sim_dir = project_dir / sim_dir_name

    if not sim_dir.exists():
        raise RuntimeError(
            f"Functional simulation directory not found: {sim_dir}. "
            f"Use --sim-dir-name to select the correct directory."
        )

    _text, _rc, sim_log = run_make_clean_then(
        target="sim",
        cwd=sim_dir,
        logs_dir=logs_dir,
        log_prefix="functional_sim",
        check=True,
    )

    metrics = parse_functional_sim_log(
        sim_log=sim_log,
        fallback_clk_period_ps=clk_period_ps,
        fallback_unroll_fctr=unroll_fctr,
    )

    cycle_details_file = save_cycle_calculation_details(metrics, logs_dir.parent)

    print("\n================ FUNCTIONAL SIM METRICS ================")
    print(f"Parsed source           : {metrics.get('parsed_source')}")
    print(f"Simulation log          : {metrics['sim_log']}")
    print(f"Clock period from sim   : {metrics.get('clock_period_ps_from_sim')} ps")
    print(f"UNROLL from sim         : {metrics.get('unroll_from_sim')}")
    print(f"Assertion count         : {metrics.get('assertion_count')}")
    print(f"Assertion times [ps]    : {metrics.get('assertion_times_ps')}")
    print(f"Assertion deltas [ps]   : {metrics.get('assertion_deltas_ps')}")
    print(f"Selected delta          : {metrics.get('selected_delta_ps')} ps")
    print(f"Selected delta          : {metrics.get('selected_delta_ns')} ns")
    print(f"Cycle formula           : {metrics.get('cycle_formula')}")
    print(f"Raw cycles              : {metrics.get('cycles_per_op_raw')}")
    print(f"Cycle source            : {metrics.get('cycle_source')}")
    print(f"Cycles per operation    : {metrics.get('cycles_per_op')}")
    print(f"Top from sim            : {metrics.get('top_ns_from_sim')} ns")
    print(f"Cycle details JSON      : {cycle_details_file}")
    print("========================================================")

    return metrics


# ============================================================
# Power parsing
# ============================================================

def convert_power_to_watts(value, unit):
    """
    Convert power values to W.
    """
    unit = unit.lower().replace("�", "u")

    if unit in ["w", "watt", "watts"]:
        return value

    if unit in ["mw"]:
        return value * 1e-3

    if unit in ["uw"]:
        return value * 1e-6

    if unit in ["nw"]:
        return value * 1e-9

    raise RuntimeError(f"Unknown power unit: {unit}")


def parse_power_flat_report(report_file):
    """
    Parse reports/<top_module>.power_flat.rpt.
    """
    text = report_file.read_text(encoding="utf-8", errors="replace")

    unit_match = re.search(r"Power Unit:\s*(\S+)", text)
    unit = unit_match.group(1) if unit_match else "W"

    categories = []
    subtotal = None
    percentages = {}

    category_names = {
        "memory",
        "register",
        "latch",
        "logic",
        "bbox",
        "clock",
        "pad",
        "pm",
    }

    for line in text.splitlines():
        stripped = line.strip()

        if not stripped:
            continue

        tokens = stripped.split()

        if len(tokens) >= 6 and tokens[0] in category_names:
            category = tokens[0]
            leakage = float(tokens[1])
            internal = float(tokens[2])
            switching = float(tokens[3])
            total = float(tokens[4])
            row_pct = tokens[5]

            categories.append(
                {
                    "category": category,
                    "leakage_w": convert_power_to_watts(leakage, unit),
                    "internal_w": convert_power_to_watts(internal, unit),
                    "switching_w": convert_power_to_watts(switching, unit),
                    "total_w": convert_power_to_watts(total, unit),
                    "row_pct": row_pct,
                }
            )

        elif stripped.startswith("Subtotal"):
            if len(tokens) < 5:
                continue

            leakage = float(tokens[1])
            internal = float(tokens[2])
            switching = float(tokens[3])
            total = float(tokens[4])

            subtotal = {
                "unit_in_report": unit,
                "leakage_w": convert_power_to_watts(leakage, unit),
                "internal_w": convert_power_to_watts(internal, unit),
                "switching_w": convert_power_to_watts(switching, unit),
                "total_w": convert_power_to_watts(total, unit),
                "raw_subtotal_line": stripped,
            }

        elif stripped.startswith("Percentage"):
            if len(tokens) >= 5:
                percentages = {
                    "leakage_pct": tokens[1],
                    "internal_pct": tokens[2],
                    "switching_pct": tokens[3],
                    "total_pct": tokens[4],
                }

    if subtotal is None:
        raise RuntimeError(f"Could not find Subtotal line in {report_file}")

    subtotal["categories"] = categories
    subtotal["percentages"] = percentages

    return subtotal


def parse_power_hierarchy_report(report_file):
    """
    Parse reports/<top_module>.power_hierarchy.rpt.
    """
    text = report_file.read_text(encoding="utf-8", errors="replace")

    unit_match = re.search(r"Power Unit:\s*(\S+)", text)
    unit = unit_match.group(1) if unit_match else "uw"

    rows = []

    for line in text.splitlines():
        stripped = line.strip()

        if not stripped:
            continue

        if not re.match(r"^\d+\s+", stripped):
            continue

        tokens = stripped.split()

        if len(tokens) < 8:
            continue

        cells = int(tokens[0])
        pct_cells = tokens[1]
        leakage = float(tokens[2])
        internal = float(tokens[3])
        switching = float(tokens[4])
        total = float(tokens[5])
        lvl = int(tokens[6])
        instance = " ".join(tokens[7:])

        rows.append(
            {
                "cells": cells,
                "pct_cells": pct_cells,
                "leakage_w": convert_power_to_watts(leakage, unit),
                "internal_w": convert_power_to_watts(internal, unit),
                "switching_w": convert_power_to_watts(switching, unit),
                "total_w": convert_power_to_watts(total, unit),
                "lvl": lvl,
                "instance": instance,
            }
        )

    return {
        "unit_in_report": unit,
        "rows": rows,
    }


# ============================================================
# Power flow
# ============================================================

def run_power_flow(project_dir, logs_dir, top_module, post_syn_sim_dir_name="sim_post_syn"):
    """
    Run power flow:
        cd <post_syn_sim_dir_name>
        make clean
        make sim

        cd ../syn
        make eval_power
    """
    syn_dir = project_dir / "syn"
    sim_post_syn_dir = project_dir / post_syn_sim_dir_name
    results_dir = logs_dir.parent

    if not sim_post_syn_dir.exists():
        raise RuntimeError(
            f"Post-synthesis simulation directory not found: {sim_post_syn_dir}. "
            f"Use --post-syn-sim-dir-name to select the correct directory."
        )

    _text, _rc, sim_log = run_make_clean_then(
        target="sim",
        cwd=sim_post_syn_dir,
        logs_dir=logs_dir,
        log_prefix="power_sim_post_syn",
        check=True,
    )

    eval_power_log = logs_dir / "power_eval_power.log"

    run_cmd(
        ["make", "eval_power"],
        cwd=syn_dir,
        log_file=eval_power_log,
        check=True,
    )

    flat_report = syn_dir / "reports" / f"{top_module}.power_flat.rpt"
    hierarchy_report = syn_dir / "reports" / f"{top_module}.power_hierarchy.rpt"

    if not flat_report.exists():
        raise RuntimeError(f"Power flat report not found: {flat_report}")

    if not hierarchy_report.exists():
        raise RuntimeError(f"Power hierarchy report not found: {hierarchy_report}")

    saved_flat_report = results_dir / f"{top_module}.power_flat.rpt"
    saved_hierarchy_report = results_dir / f"{top_module}.power_hierarchy.rpt"

    shutil.copy2(flat_report, saved_flat_report)
    shutil.copy2(hierarchy_report, saved_hierarchy_report)

    flat_power = parse_power_flat_report(flat_report)
    hierarchy_power = parse_power_hierarchy_report(hierarchy_report)

    return {
        "power_flat_report": str(flat_report),
        "power_hierarchy_report": str(hierarchy_report),
        "saved_power_flat_report": str(saved_flat_report),
        "saved_power_hierarchy_report": str(saved_hierarchy_report),
        "sim_log": str(sim_log),
        "eval_power_log": str(eval_power_log),

        "unit_in_report": flat_power["unit_in_report"],
        "leakage_w": flat_power["leakage_w"],
        "internal_w": flat_power["internal_w"],
        "switching_w": flat_power["switching_w"],
        "total_w": flat_power["total_w"],
        "raw_subtotal_line": flat_power["raw_subtotal_line"],

        "percentages": flat_power.get("percentages", {}),
        "categories": flat_power.get("categories", []),
        "hierarchy_rows": hierarchy_power.get("rows", []),
        "hierarchy_unit_in_report": hierarchy_power.get("unit_in_report"),
    }


# ============================================================
# Metrics for final report table
# ============================================================

def compute_final_metrics(
    unroll_fctr,
    timing,
    power=None,
    sim_metrics=None,
    manual_cycles=None,
    mode="search",
    results_dir=None,
):
    """
    Build the final report row:

        UNROLL Tclk fmax Cycles Area Power Top Throughput DPP Slack

    Units:
        Tclk                 ps
        fmax                 MHz
        Area                 um2, as reported by QoR
        Power                mW
        Top                  ns
        Throughput           Mcrypto/s
        DPP                  pJ/op
        Slack                ps

    Formulas:
        fmax_MHz = 1e6 / Tclk_ps
        Top_ns = Cycles * Tclk_ps / 1000
        Debit_Mcrypto_s = 1000 / Top_ns
        DPP_pJ_op = Puissance_mW * Top_ns

    Note:
        mW * ns = pJ
    """
    tclk_ps = timing.get("clk_period_ps")
    if not tclk_ps or tclk_ps <= 0:
        raise RuntimeError("Invalid Tclk value for final metrics.")

    fmax_mhz = 1e6 / float(tclk_ps)

    cycles = None
    cycle_source = "not_found"

    if manual_cycles is not None:
        cycles = manual_cycles
        cycle_source = "manual"
    elif sim_metrics and sim_metrics.get("cycles_per_op") is not None:
        cycles = sim_metrics.get("cycles_per_op")
        cycle_source = sim_metrics.get("cycle_source", "simulation")
    elif sim_metrics is not None:
        raise RuntimeError(
            "Functional simulation was run, but cycles_per_op is missing. "
            "The script will not use a fallback value because it could corrupt the final metrics."
        )

    power_mw = None
    if power is not None:
        power_mw = power["total_w"] * 1e3

    top_ns = None
    debit_mcrypto_s = None
    dpp_pj_op = None

    if cycles is not None:
        top_ns = float(cycles) * float(tclk_ps) / 1000.0
        if top_ns > 0:
            debit_mcrypto_s = 1000.0 / top_ns
        if power_mw is not None:
            dpp_pj_op = power_mw * top_ns

    sim_clock_period = None
    sim_unroll = None
    sim_log = ""
    assertion_times = []
    assertion_deltas = []
    assertion_events = []
    assertion_delta_details = []
    selected_delta_ps = None
    selected_delta_ns = None
    cycles_raw = None
    cycle_formula = ""
    cycle_details_file = ""
    parsed_source = ""

    if sim_metrics:
        sim_clock_period = sim_metrics.get("clock_period_ps_from_sim")
        sim_unroll = sim_metrics.get("unroll_from_sim")
        sim_log = sim_metrics.get("sim_log", "")
        assertion_times = sim_metrics.get("assertion_times_ps", [])
        assertion_deltas = sim_metrics.get("assertion_deltas_ps", [])
        assertion_events = sim_metrics.get("assertion_events", [])
        assertion_delta_details = sim_metrics.get("assertion_delta_details", [])
        selected_delta_ps = sim_metrics.get("selected_delta_ps")
        selected_delta_ns = sim_metrics.get("selected_delta_ns")
        cycles_raw = sim_metrics.get("cycles_per_op_raw")
        cycle_formula = sim_metrics.get("cycle_formula", "")
        cycle_details_file = sim_metrics.get("cycle_details_file", "")
        parsed_source = sim_metrics.get("parsed_source", "")

    return {
        "UNROLL": int(unroll_fctr),
        "Tclk_ps": int(tclk_ps),
        "fmax_MHz": fmax_mhz,
        "Cycles": cycles,
        "Aire_T_um2": timing.get("area"),
        "Puissance_mW": power_mw,
        "Top_ns": top_ns,
        "Debit_Mcrypto_s": debit_mcrypto_s,
        "DPP_pJ_op": dpp_pj_op,
        "Slack_ps": timing.get("slack_ps"),
        "TNS_ps": timing.get("tns_ps"),
        "Violating_Paths": timing.get("violating_paths"),
        "Timing_OK": timing.get("ok"),
        "Cycle_Source": cycle_source,
        "Cycle_Formula": cycle_formula,
        "Cycle_Raw": cycles_raw,
        "Cycle_Selected_Delta_ps": selected_delta_ps,
        "Cycle_Selected_Delta_ns": selected_delta_ns,
        "Cycle_Details_File": cycle_details_file,
        "Parsed_Source": parsed_source,
        "Sim_Clock_Period_ps": sim_clock_period,
        "Sim_UNROLL": sim_unroll,
        "Assertion_Times_ps": json.dumps(assertion_times),
        "Assertion_Deltas_ps": json.dumps(assertion_deltas),
        "Assertion_Events_JSON": json.dumps(assertion_events),
        "Assertion_Delta_Details_JSON": json.dumps(assertion_delta_details),
        "Leakage_mW": power["leakage_w"] * 1e3 if power is not None else None,
        "Internal_mW": power["internal_w"] * 1e3 if power is not None else None,
        "Switching_mW": power["switching_w"] * 1e3 if power is not None else None,
        "Mode": mode,
        "Result_Dir": str(results_dir) if results_dir else "",
        "QOR_File": timing.get("qor_file", ""),
        "Timing_Report": timing.get("timing_report", ""),
        "Area_Report": timing.get("area_report", ""),
        "Functional_Sim_Log": sim_log,
        "Power_Flat_Report": power.get("saved_power_flat_report", "") if power else "",
        "Power_Hierarchy_Report": power.get("saved_power_hierarchy_report", "") if power else "",
    }


def _format_csv_value(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "YES" if value else "NO"
    if isinstance(value, float):
        return f"{value:.6f}"
    return value


def final_metrics_fieldnames():
    return [
        "UNROLL",
        "Tclk_ps",
        "fmax_MHz",
        "Cycles",
        "Aire_T_um2",
        "Puissance_mW",
        "Top_ns",
        "Debit_Mcrypto_s",
        "DPP_pJ_op",
        "Slack_ps",
        "TNS_ps",
        "Violating_Paths",
        "Timing_OK",
        "Cycle_Source",
        "Cycle_Formula",
        "Cycle_Raw",
        "Cycle_Selected_Delta_ps",
        "Cycle_Selected_Delta_ns",
        "Cycle_Details_File",
        "Parsed_Source",
        "Sim_Clock_Period_ps",
        "Sim_UNROLL",
        "Assertion_Times_ps",
        "Assertion_Deltas_ps",
        "Assertion_Events_JSON",
        "Assertion_Delta_Details_JSON",
        "Leakage_mW",
        "Internal_mW",
        "Switching_mW",
        "Mode",
        "Result_Dir",
        "QOR_File",
        "Timing_Report",
        "Area_Report",
        "Functional_Sim_Log",
        "Power_Flat_Report",
        "Power_Hierarchy_Report",
    ]


def save_final_metrics_csv(metrics_rows, csv_file, append=False):
    """
    Save one or several final metric rows.
    """
    if isinstance(metrics_rows, dict):
        metrics_rows = [metrics_rows]

    csv_file.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = final_metrics_fieldnames()

    write_header = True
    if append and csv_file.exists() and csv_file.stat().st_size > 0:
        write_header = False

    mode = "a" if append else "w"

    with csv_file.open(mode, newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        if write_header:
            writer.writeheader()
        for row in metrics_rows:
            writer.writerow({key: _format_csv_value(row.get(key)) for key in fieldnames})


def save_final_metrics_latex(metrics, latex_file):
    """
    Save a LaTeX tabular row for the report.
    """
    latex_file.parent.mkdir(parents=True, exist_ok=True)

    def fmt(key, ndigits=3):
        value = metrics.get(key)
        if value is None:
            return "--"
        if isinstance(value, bool):
            return "Oui" if value else "Non"
        if isinstance(value, int):
            return str(value)
        try:
            return f"{float(value):.{ndigits}f}"
        except (TypeError, ValueError):
            return str(value)

    row = (
        f"{fmt('UNROLL', 0)} & "
        f"{fmt('Tclk_ps', 0)} & "
        f"{fmt('fmax_MHz', 3)} & "
        f"{fmt('Cycles', 3)} & "
        f"{fmt('Aire_T_um2', 3)} & "
        f"{fmt('Puissance_mW', 6)} & "
        f"{fmt('Top_ns', 3)} & "
        f"{fmt('Debit_Mcrypto_s', 6)} & "
        f"{fmt('DPP_pJ_op', 6)} & "
        f"{fmt('Slack_ps', 3)} \\\\"
    )

    latex_file.write_text(row + "\n", encoding="utf-8")
    return row


# ============================================================
# Print helpers
# ============================================================

def print_power_interpretation(power):
    """
    Print a human-friendly explanation of the power report.
    """
    total_w = power["total_w"]
    leakage_w = power["leakage_w"]
    internal_w = power["internal_w"]
    switching_w = power["switching_w"]

    print("\n================ POWER INTERPRETATION ================")

    print(f"Total power     : {total_w:.6e} W")
    print(f"Total power     : {total_w * 1e3:.6f} mW")
    print(f"Total power     : {total_w * 1e6:.3f} uW")

    print("\nPower components:")
    print(f"  Leakage        : {leakage_w:.6e} W  ({leakage_w * 1e6:.3f} uW)")
    print(f"  Internal       : {internal_w:.6e} W  ({internal_w * 1e6:.3f} uW)")
    print(f"  Switching      : {switching_w:.6e} W  ({switching_w * 1e6:.3f} uW)")

    percentages = power.get("percentages", {})
    if percentages:
        print("\nPower percentage by component:")
        print(f"  Leakage        : {percentages.get('leakage_pct', '')}")
        print(f"  Internal       : {percentages.get('internal_pct', '')}")
        print(f"  Switching      : {percentages.get('switching_pct', '')}")

    categories = power.get("categories", [])

    if categories:
        print("\nPower by category:")
        print("  Category      Total [uW]      Row%")
        print("  -----------------------------------")

        for row in categories:
            print(
                f"  {row['category']:<10} "
                f"{row['total_w'] * 1e6:>12.3f}      "
                f"{row['row_pct']:>6}"
            )

    hierarchy_rows = power.get("hierarchy_rows", [])

    if hierarchy_rows:
        print("\nPower by hierarchy:")
        print("  Instance                  Cells     Total [uW]")
        print("  ------------------------------------------------")

        for row in hierarchy_rows:
            print(
                f"  {row['instance']:<24} "
                f"{row['cells']:>6}     "
                f"{row['total_w'] * 1e6:>10.3f}"
            )

    print("\nHow to interpret:")
    print("  - Total power is the value to use as Power/Consommation.")
    print("  - Leakage is static power.")
    print("  - Internal is power consumed inside standard cells.")
    print("  - Switching is power due to signal transitions and net capacitances.")
    print("  - Category table shows whether registers, logic, clock, etc. dominate.")
    print("  - Hierarchy table shows which module consumes most power.")

    print("======================================================")


def print_report_file(title, report_path):
    """
    Print a complete report file at the end of the script.
    """
    path = Path(report_path)

    print(f"\n================ {title} ================")

    if not path.exists():
        print(f"[WARN] Report not found: {path}")
        return

    print(path.read_text(encoding="utf-8", errors="replace").strip())

    print(f"================ END {title} ================")


def print_final_metrics(metrics):
    print("\n================ FINAL REPORT METRICS ================")
    print(f"UNROLL                 : {metrics.get('UNROLL')}")
    print(f"Tclk                   : {metrics.get('Tclk_ps')} ps")
    print(f"fmax                   : {metrics.get('fmax_MHz'):.3f} MHz")
    print(f"Cycles                 : {metrics.get('Cycles')}")
    print(f"Area total             : {metrics.get('Aire_T_um2')} um2")
    if metrics.get("Puissance_mW") is not None:
        print(f"Power                  : {metrics.get('Puissance_mW'):.6f} mW")
    else:
        print("Power                  : not evaluated")
    if metrics.get("Top_ns") is not None:
        print(f"Top                    : {metrics.get('Top_ns'):.3f} ns")
    else:
        print("Top                    : not available")
    if metrics.get("Debit_Mcrypto_s") is not None:
        print(f"Throughput             : {metrics.get('Debit_Mcrypto_s'):.6f} Mcrypto/s")
    else:
        print("Throughput             : not available")
    if metrics.get("DPP_pJ_op") is not None:
        print(f"DPP                    : {metrics.get('DPP_pJ_op'):.6f} pJ/op")
    else:
        print("DPP                    : not available")
    print(f"Slack                  : {metrics.get('Slack_ps')} ps")
    print(f"Cycle source           : {metrics.get('Cycle_Source')}")
    print(f"Cycle formula          : {metrics.get('Cycle_Formula')}")
    print(f"Raw cycles             : {metrics.get('Cycle_Raw')}")
    print(f"Selected delta         : {metrics.get('Cycle_Selected_Delta_ps')} ps")
    print(f"Selected delta         : {metrics.get('Cycle_Selected_Delta_ns')} ns")
    print(f"Sim clock period       : {metrics.get('Sim_Clock_Period_ps')} ps")
    print(f"Assertion times [ps]   : {metrics.get('Assertion_Times_ps')}")
    print(f"Assertion deltas [ps]  : {metrics.get('Assertion_Deltas_ps')}")
    print(f"Cycle details JSON     : {metrics.get('Cycle_Details_File')}")
    print("======================================================")


# ============================================================
# CSV output for clock history
# ============================================================

def save_history_csv(history, csv_file, unroll_fctr):
    """
    Save all CLK_PERIOD attempts into a CSV file.
    """
    csv_file.parent.mkdir(parents=True, exist_ok=True)

    fieldnames = [
        "Try",
        "UNROLL_FCTR",
        "CLK_PERIOD_ps",
        "QOR_PERIOD_ps",
        "SLACK_ps",
        "TNS_ps",
        "Violating_Paths",
        "Frecuencia_Hz",
        "Frecuencia_MHz",
        "Result",
        "Phase",
        "Area",
        "Cell_Area",
        "Net_Area",
        "Timing_Source",
        "Timing_Raw",
        "Log_File",
        "QOR_File",
        "Timing_Report",
        "Area_Report",
    ]

    with csv_file.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()

        for i, row in enumerate(history, start=1):
            clk_period = row.get("clk_period_ps")
            slack = row.get("slack_ps")
            ok = row.get("ok")

            if clk_period is not None and clk_period > 0:
                freq_hz = 1e12 / clk_period
                freq_mhz = freq_hz / 1e6
            else:
                freq_hz = None
                freq_mhz = None

            writer.writerow(
                {
                    "Try": i,
                    "UNROLL_FCTR": unroll_fctr,
                    "CLK_PERIOD_ps": clk_period,
                    "QOR_PERIOD_ps": row.get("qor_period_ps", ""),
                    "SLACK_ps": slack,
                    "TNS_ps": row.get("tns_ps", ""),
                    "Violating_Paths": row.get("violating_paths", ""),
                    "Frecuencia_Hz": f"{freq_hz:.6f}" if freq_hz is not None else "",
                    "Frecuencia_MHz": f"{freq_mhz:.6f}" if freq_mhz is not None else "",
                    "Result": "YES" if ok else "NO",
                    "Phase": row.get("phase", ""),
                    "Area": row.get("area", ""),
                    "Cell_Area": row.get("cell_area", ""),
                    "Net_Area": row.get("net_area", ""),
                    "Timing_Source": row.get("timing_source", ""),
                    "Timing_Raw": row.get("timing_raw", ""),
                    "Log_File": row.get("log_file", ""),
                    "QOR_File": row.get("qor_file", ""),
                    "Timing_Report": row.get("timing_report", ""),
                    "Area_Report": row.get("area_report", ""),
                }
            )


# ============================================================
# Search and single-run flows
# ============================================================

def run_clock_search(args, project_dir, config_file, logs_dir):
    """
    Search minimum valid CLK_PERIOD.
    """
    history = []
    attempt = 1

    last_ok = None
    first_fail = None

    clk = args.start

    print("\n========== PHASE 1: CLK - 2*SLACK SEARCH ==========")

    fixed_small_slack_mode = False

    while attempt <= args.max_iterations:
        result = run_synthesis_for_clk(
            project_dir=project_dir,
            clk_period=clk,
            logs_dir=logs_dir,
            config_file=config_file,
            attempt_id=attempt,
            top_module=args.top_module,
            clock_name=args.clock_name,
        )

        result["phase"] = "clk_minus_2_slack"
        history.append(result)

        if result["ok"]:
            last_ok = result

            next_clk, fixed_small_slack_mode, step_reason = compute_phase1_next_clk(
                clk=clk,
                current_result=result,
                history=history,
                fixed_small_slack_mode=fixed_small_slack_mode,
                small_slack_threshold=args.small_slack_threshold,
                small_slack_step=args.small_slack_step,
            )

            print(
                f"[NEXT] CLK_PERIOD_new = {next_clk} ps | "
                f"previous CLK={clk} ps | "
                f"slack={result['slack_ps']} ps | "
                f"{step_reason}"
            )

            clk = next_clk

        else:
            first_fail = result
            break

        attempt += 1

    if last_ok is None:
        raise RuntimeError("No valid CLK_PERIOD found.")

    if first_fail is None:
        raise RuntimeError(
            "No failing CLK_PERIOD found. Increase --max-iterations or reduce --start."
        )

    if first_fail["clk_period_ps"] >= last_ok["clk_period_ps"]:
        raise RuntimeError(
            "Unexpected search interval. Failing CLK_PERIOD should be smaller "
            "than passing CLK_PERIOD."
        )

    print("\n[INFO] Initial interval found:")
    print(
        f"       FAIL: {first_fail['clk_period_ps']} ps, "
        f"slack={first_fail['slack_ps']} ps, "
        f"violating_paths={first_fail.get('violating_paths')}"
    )
    print(
        f"       OK  : {last_ok['clk_period_ps']} ps, "
        f"slack={last_ok['slack_ps']} ps, "
        f"violating_paths={last_ok.get('violating_paths')}"
    )

    low_fail = first_fail
    high_ok = last_ok

    print("\n========== PHASE 2: BINARY REFINEMENT ==========")

    while (
        high_ok["clk_period_ps"] - low_fail["clk_period_ps"] > args.tolerance
        and attempt <= args.max_iterations
    ):
        mid = (high_ok["clk_period_ps"] + low_fail["clk_period_ps"]) // 2

        attempt += 1

        result = run_synthesis_for_clk(
            project_dir=project_dir,
            clk_period=mid,
            logs_dir=logs_dir,
            config_file=config_file,
            attempt_id=attempt,
            top_module=args.top_module,
            clock_name=args.clock_name,
        )

        result["phase"] = "binary_refine"
        history.append(result)

        if result["ok"]:
            high_ok = result
        else:
            low_fail = result

        print("\n[INTERVAL]")
        print(
            f"       FAIL: {low_fail['clk_period_ps']} ps, "
            f"slack={low_fail['slack_ps']} ps, "
            f"violating_paths={low_fail.get('violating_paths')}"
        )
        print(
            f"       OK  : {high_ok['clk_period_ps']} ps, "
            f"slack={high_ok['slack_ps']} ps, "
            f"violating_paths={high_ok.get('violating_paths')}"
        )

    best = high_ok
    fail = low_fail

    print("\n========== FINAL SYNTHESIS AT BEST CLK ==========")

    attempt += 1

    final_syn = run_synthesis_for_clk(
        project_dir=project_dir,
        clk_period=best["clk_period_ps"],
        logs_dir=logs_dir,
        config_file=config_file,
        attempt_id=attempt,
        top_module=args.top_module,
        clock_name=args.clock_name,
    )

    final_syn["phase"] = "final_best_synthesis"
    history.append(final_syn)

    if not final_syn["ok"]:
        raise RuntimeError(
            "Final synthesis at best CLK_PERIOD failed. "
            "Try increasing --tolerance or using a slightly larger clock period."
        )

    return final_syn, fail, history


def run_single_synthesis(args, project_dir, config_file, logs_dir):
    """
    Run one synthesis for a manually selected CLK_PERIOD.
    """
    if args.clk_period is None:
        raise RuntimeError("--mode single requires --clk-period.")

    print("\n========== SINGLE SYNTHESIS ==========")

    result = run_synthesis_for_clk(
        project_dir=project_dir,
        clk_period=args.clk_period,
        logs_dir=logs_dir,
        config_file=config_file,
        attempt_id=1,
        top_module=args.top_module,
        clock_name=args.clock_name,
    )

    result["phase"] = "single_run"

    if not result["ok"] and not args.allow_failing_single:
        raise RuntimeError(
            "The selected CLK_PERIOD is not timing-clean. "
            "Use --allow-failing-single if you still want to continue."
        )

    return result, None, [result]


# ============================================================
# Case execution
# ============================================================

def run_complete_case(args, project_dir, config_file, results_dir, mode, unroll_fctr):
    """
    Run one complete case:
        - search or single synthesis
        - functional simulation to get cycles
        - power flow
        - final CSV / JSON / LaTeX row
    """
    logs_dir = results_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)

    set_unroll_fctr(config_file, unroll_fctr)
    print(f"[INFO] UNROLL_FCTR set to: {unroll_fctr}")

    print(f"[INFO] Results dir             : {results_dir}")
    print(f"[INFO] Top module              : {args.top_module}")
    print(f"[INFO] Clock name              : {args.clock_name}")
    print(f"[INFO] Mode                    : {mode}")

    if mode == "single":
        best, fail, history = run_single_synthesis(args, project_dir, config_file, logs_dir)
    elif mode == "search":
        print(f"[INFO] Initial CLK_PERIOD      : {args.start} ps")
        print(f"[INFO] Tolerance               : {args.tolerance} ps")
        print(f"[INFO] Small slack threshold   : {args.small_slack_threshold} ps")
        print(f"[INFO] Small slack fixed step  : {args.small_slack_step} ps")
        best, fail, history = run_clock_search(args, project_dir, config_file, logs_dir)
    else:
        raise RuntimeError(f"Unsupported case mode: {mode}")

    # ------------------------------------------------------------
    # Functional simulation for cycles
    # ------------------------------------------------------------
    sim_metrics = None

    if args.cycles is None and not args.skip_functional_sim:
        print("\n========== FUNCTIONAL SIMULATION FOR CYCLES ==========")
        sim_metrics = run_functional_sim_flow(
            project_dir=project_dir,
            logs_dir=logs_dir,
            sim_dir_name=args.sim_dir_name,
            clk_period_ps=best["clk_period_ps"],
            unroll_fctr=unroll_fctr,
        )
    elif args.cycles is not None:
        print(f"\n[INFO] Cycles forced manually with --cycles={args.cycles}")
    else:
        print("\n[INFO] Functional simulation skipped. Cycles will be unavailable.")

    # ------------------------------------------------------------
    # Power estimation
    # ------------------------------------------------------------
    power = None

    if not args.skip_power:
        print("\n========== POWER FLOW ==========")

        power = run_power_flow(
            project_dir=project_dir,
            logs_dir=logs_dir,
            top_module=args.top_module,
            post_syn_sim_dir_name=args.post_syn_sim_dir_name,
        )
    else:
        print("\n[INFO] Power flow skipped.")

    # ------------------------------------------------------------
    # Save results
    # ------------------------------------------------------------
    csv_file = results_dir / "clk_search_history.csv"
    save_history_csv(history, csv_file, unroll_fctr)

    metrics = compute_final_metrics(
        unroll_fctr=unroll_fctr,
        timing=best,
        power=power,
        sim_metrics=sim_metrics,
        manual_cycles=args.cycles,
        mode=mode,
        results_dir=results_dir,
    )

    final_metrics_csv = results_dir / "final_metrics.csv"
    save_final_metrics_csv(metrics, final_metrics_csv, append=False)

    latex_file = results_dir / "final_metrics_latex_row.tex"
    latex_row = save_final_metrics_latex(metrics, latex_file)

    summary = {
        "mode": mode,
        "unroll_fctr": unroll_fctr,
        "best_clk_period_ps": best["clk_period_ps"],
        "best_qor_period_ps": best.get("qor_period_ps"),
        "best_slack_ps": best["slack_ps"],
        "best_tns_ps": best.get("tns_ps"),
        "best_violating_paths": best.get("violating_paths"),
        "fmax_hz": 1e12 / best["clk_period_ps"],
        "fmax_mhz": 1e6 / best["clk_period_ps"],
        "area": best.get("area"),
        "cell_area": best.get("cell_area"),
        "net_area": best.get("net_area"),
        "best_qor_file": best.get("qor_file"),
        "best_timing_report": best.get("timing_report"),
        "best_area_report": best.get("area_report"),
        "fail_boundary": fail,
        "history_csv": str(csv_file),
        "final_metrics_csv": str(final_metrics_csv),
        "latex_row_file": str(latex_file),
        "latex_row": latex_row,
        "results_dir": str(results_dir),
        "small_slack_threshold": args.small_slack_threshold,
        "small_slack_step": args.small_slack_step,
        "functional_sim": sim_metrics,
        "power": power,
        "final_metrics": metrics,
    }

    summary_file = results_dir / "summary.json"
    summary_file.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print("\n================ FINAL SUMMARY ================")
    print(f"UNROLL_FCTR       : {unroll_fctr}")
    print(f"Best CLK_PERIOD   : {best['clk_period_ps']} ps")
    print(f"Final slack       : {best['slack_ps']} ps")
    print(f"Final TNS         : {best.get('tns_ps')}")
    print(f"Violating paths   : {best.get('violating_paths')}")
    print(f"Fmax              : {1e6 / best['clk_period_ps']:.3f} MHz")

    if best.get("area") is not None:
        print(f"Total area        : {best['area']}")

    if best.get("cell_area") is not None:
        print(f"Cell area         : {best['cell_area']}")

    if best.get("net_area") is not None:
        print(f"Net area          : {best['net_area']}")

    if fail is not None:
        print(
            f"Fail boundary     : {fail['clk_period_ps']} ps, "
            f"slack={fail['slack_ps']} ps, "
            f"violating_paths={fail.get('violating_paths')}"
        )

    print(f"Best QoR report   : {best.get('qor_file')}")
    print(f"Best timing rpt   : {best.get('timing_report')}")

    if power is not None:
        total_w = power["total_w"]

        print(f"Total power       : {total_w:.6e} W")
        print(f"Total power       : {total_w * 1e3:.6f} mW")
        print(f"Total power       : {total_w * 1e6:.3f} uW")
        print(f"Leakage           : {power['leakage_w']:.6e} W")
        print(f"Internal          : {power['internal_w']:.6e} W")
        print(f"Switching         : {power['switching_w']:.6e} W")
        print(f"Power flat rpt    : {power['saved_power_flat_report']}")
        print(f"Power hier rpt    : {power['saved_power_hierarchy_report']}")

    print(f"History CSV       : {csv_file}")
    print(f"Final metrics CSV : {final_metrics_csv}")
    print(f"Summary JSON      : {summary_file}")
    print(f"LaTeX row         : {latex_file}")
    print("================================================")

    print_final_metrics(metrics)

    print("\nLaTeX row:")
    print(latex_row)

    if power is not None:
        print_power_interpretation(power)

        if not args.no_print_full_power_reports:
            print_report_file(
                "FULL POWER FLAT REPORT",
                power["saved_power_flat_report"],
            )

            print_report_file(
                "FULL POWER HIERARCHY REPORT",
                power["saved_power_hierarchy_report"],
            )

    return {
        "best": best,
        "fail": fail,
        "history": history,
        "sim_metrics": sim_metrics,
        "power": power,
        "metrics": metrics,
        "results_dir": results_dir,
        "summary_file": summary_file,
        "final_metrics_csv": final_metrics_csv,
        "latex_file": latex_file,
    }


# ============================================================
# Argument parsing and main flow
# ============================================================

def parse_unroll_list(value):
    if not value:
        return []

    items = []
    for raw in value.split(","):
        raw = raw.strip()
        if not raw:
            continue
        items.append(int(raw))

    if not items:
        raise argparse.ArgumentTypeError("--unroll-list must contain at least one integer")

    return items


def build_arg_parser():
    parser = argparse.ArgumentParser(
        description=(
            "Search CLK_PERIOD, run direct single tests, extract cycles from make sim, "
            "evaluate power, and generate final report metrics."
        )
    )

    parser.add_argument(
        "--project-dir",
        default=".",
        help="Project root directory. Default: current directory.",
    )

    parser.add_argument(
        "--mode",
        choices=["search", "single", "sweep"],
        default="search",
        help=(
            "search: find minimum valid clock; "
            "single: run one selected CLK_PERIOD; "
            "sweep: run several UNROLL_FCTR values. Default: search."
        ),
    )

    parser.add_argument(
        "--single-run",
        action="store_true",
        help="Shortcut for --mode single.",
    )

    parser.add_argument(
        "--clk-period",
        type=int,
        default=None,
        help="CLK_PERIOD in ps for --mode single.",
    )

    parser.add_argument(
        "--start",
        type=int,
        default=400000,
        help="Initial CLK_PERIOD in ps for --mode search. Default: 400000.",
    )

    parser.add_argument(
        "--unroll-fctr",
        type=int,
        default=None,
        help="Set UNROLL_FCTR in design/design_conf/design_def.tcl before running.",
    )

    parser.add_argument(
        "--unroll-list",
        type=parse_unroll_list,
        default=None,
        help="Comma-separated list for --mode sweep, for example: 1,2,4,8,16.",
    )

    parser.add_argument(
        "--tolerance",
        type=int,
        default=10,
        help="Stop binary search when OK/FAIL interval is <= this value in ps. Default: 10.",
    )

    parser.add_argument(
        "--small-slack-threshold",
        type=float,
        default=10.0,
        help=(
            "If previous 2 successful Phase 1 slacks are below this value, "
            "use fixed fast step. Default: 10 ps."
        ),
    )

    parser.add_argument(
        "--small-slack-step",
        type=int,
        default=150,
        help="Fixed CLK_PERIOD reduction when small-slack fast mode is active. Default: 150 ps.",
    )

    parser.add_argument(
        "--top-module",
        default="present_v0",
        help="Top module name. Default: present_v0.",
    )

    parser.add_argument(
        "--clock-name",
        default="main_clock",
        help="Clock name / cost group in QoR report. Default: main_clock.",
    )

    parser.add_argument(
        "--max-iterations",
        type=int,
        default=80,
        help="Maximum number of synthesis attempts. Default: 80.",
    )

    parser.add_argument(
        "--cycles",
        type=float,
        default=None,
        help=(
            "Manually force cycles per encryption. If provided, the script does not "
            "need functional simulation to compute Top/throughput/DPP."
        ),
    )

    parser.add_argument(
        "--skip-functional-sim",
        action="store_true",
        help="Do not run functional make sim for cycle extraction.",
    )

    parser.add_argument(
        "--sim-dir-name",
        default="sim",
        help="Directory used for functional cycle extraction. Default: sim.",
    )

    parser.add_argument(
        "--post-syn-sim-dir-name",
        default="sim_post_syn",
        help="Directory used before make eval_power. Default: sim_post_syn.",
    )

    parser.add_argument(
        "--skip-power",
        action="store_true",
        help="Do not run post-synthesis simulation / make eval_power.",
    )

    parser.add_argument(
        "--no-print-full-power-reports",
        action="store_true",
        help="Do not print complete power_flat and power_hierarchy reports at the end.",
    )

    parser.add_argument(
        "--allow-failing-single",
        action="store_true",
        help="In --mode single, continue even if timing is not clean.",
    )

    parser.add_argument(
        "--restore-config",
        action="store_true",
        help="Restore the original design_def.tcl at the end.",
    )

    parser.add_argument(
        "--append-final-csv",
        default=None,
        help=(
            "Optional CSV path where final metric rows are appended. "
            "Useful to accumulate manual runs."
        ),
    )

    return parser


def validate_project(project_dir, config_file, args):
    syn_dir = project_dir / "syn"

    if not config_file.exists():
        raise RuntimeError(f"Config file not found: {config_file}")

    if not syn_dir.exists():
        raise RuntimeError(f"syn directory not found: {syn_dir}")

    if not args.skip_functional_sim and args.cycles is None:
        sim_dir = project_dir / args.sim_dir_name
        if not sim_dir.exists():
            raise RuntimeError(
                f"Functional simulation directory not found: {sim_dir}. "
                f"Use --sim-dir-name or --cycles."
            )

    if not args.skip_power:
        sim_post_syn_dir = project_dir / args.post_syn_sim_dir_name
        if not sim_post_syn_dir.exists():
            raise RuntimeError(
                f"Post-synthesis simulation directory not found: {sim_post_syn_dir}. "
                f"Use --post-syn-sim-dir-name or --skip-power."
            )


def main():
    parser = build_arg_parser()
    args = parser.parse_args()

    if args.single_run:
        args.mode = "single"

    project_dir = Path(args.project_dir).resolve()
    config_file = project_dir / "design" / "design_conf" / "design_def.tcl"

    validate_project(project_dir, config_file, args)

    timestamp = time.strftime("%Y%m%d_%H%M%S")
    auto_results_dir = project_dir / "auto_results"
    auto_results_dir.mkdir(parents=True, exist_ok=True)

    original_config_text = config_file.read_text(encoding="utf-8", errors="replace")

    print(f"[INFO] Script version          : {SCRIPT_VERSION}")
    print(f"[INFO] Project dir             : {project_dir}")
    print(f"[INFO] Config file             : {config_file}")

    all_case_outputs = []

    try:
        if args.mode == "sweep":
            if not args.unroll_list:
                raise RuntimeError("--mode sweep requires --unroll-list, for example --unroll-list 1,2,4,8,16")

            sweep_dir = auto_results_dir / f"sweep_{timestamp}"
            sweep_dir.mkdir(parents=True, exist_ok=True)

            backup_file = sweep_dir / "design_def.tcl.backup"
            shutil.copy2(config_file, backup_file)
            print(f"[INFO] Backup file             : {backup_file}")
            print(f"[INFO] Sweep results dir       : {sweep_dir}")

            case_mode = "single" if args.clk_period is not None else "search"
            print(f"[INFO] Sweep case mode         : {case_mode}")

            combined_csv = sweep_dir / "comparison_final_metrics.csv"
            combined_rows = []

            for unroll in args.unroll_list:
                print("\n############################################################")
                print(f"# SWEEP CASE: UNROLL_FCTR={unroll}")
                print("############################################################")

                case_results_dir = sweep_dir / f"unroll_{unroll}"
                case_results_dir.mkdir(parents=True, exist_ok=True)

                output = run_complete_case(
                    args=args,
                    project_dir=project_dir,
                    config_file=config_file,
                    results_dir=case_results_dir,
                    mode=case_mode,
                    unroll_fctr=unroll,
                )

                all_case_outputs.append(output)
                combined_rows.append(output["metrics"])

                save_final_metrics_csv(output["metrics"], combined_csv, append=True)

            # Also rewrite a clean combined CSV with all rows in case the user reruns with the same dir.
            save_final_metrics_csv(combined_rows, combined_csv, append=False)

            combined_summary = {
                "mode": "sweep",
                "case_mode": case_mode,
                "unroll_list": args.unroll_list,
                "combined_csv": str(combined_csv),
                "sweep_dir": str(sweep_dir),
                "cases": [
                    {
                        "unroll": out["metrics"].get("UNROLL"),
                        "results_dir": str(out["results_dir"]),
                        "summary_file": str(out["summary_file"]),
                        "final_metrics_csv": str(out["final_metrics_csv"]),
                    }
                    for out in all_case_outputs
                ],
            }

            combined_summary_file = sweep_dir / "sweep_summary.json"
            combined_summary_file.write_text(json.dumps(combined_summary, indent=2), encoding="utf-8")

            print("\n================ SWEEP SUMMARY ================")
            print(f"Combined CSV      : {combined_csv}")
            print(f"Sweep summary JSON: {combined_summary_file}")
            print("================================================")

            if args.append_final_csv:
                append_path = Path(args.append_final_csv).resolve()
                save_final_metrics_csv(combined_rows, append_path, append=True)
                print(f"[INFO] Rows appended to: {append_path}")

        else:
            if args.unroll_fctr is not None:
                effective_unroll_fctr = args.unroll_fctr
            else:
                effective_unroll_fctr = int(get_defglobalvar(config_file, "UNROLL_FCTR"))
                print(f"[INFO] UNROLL_FCTR not modified. Current value: {effective_unroll_fctr}")

            if args.mode == "single" and args.clk_period is None:
                raise RuntimeError("--mode single requires --clk-period.")

            run_name = f"{args.mode}_unroll_{effective_unroll_fctr}_{timestamp}"
            results_dir = auto_results_dir / run_name
            results_dir.mkdir(parents=True, exist_ok=True)

            backup_file = results_dir / "design_def.tcl.backup"
            shutil.copy2(config_file, backup_file)
            print(f"[INFO] Backup file             : {backup_file}")

            output = run_complete_case(
                args=args,
                project_dir=project_dir,
                config_file=config_file,
                results_dir=results_dir,
                mode=args.mode,
                unroll_fctr=effective_unroll_fctr,
            )

            all_case_outputs.append(output)

            if args.append_final_csv:
                append_path = Path(args.append_final_csv).resolve()
                save_final_metrics_csv(output["metrics"], append_path, append=True)
                print(f"[INFO] Row appended to: {append_path}")

    finally:
        if args.restore_config:
            config_file.write_text(original_config_text, encoding="utf-8")
            print("\n[NOTE] design_def.tcl was restored to its original content.")
        else:
            print(
                "\n[NOTE] design_def.tcl was left with the last CLK_PERIOD "
                "and selected UNROLL_FCTR. Use --restore-config to undo changes automatically."
            )


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"\n[ERROR] {e}", file=sys.stderr)
        sys.exit(1)
