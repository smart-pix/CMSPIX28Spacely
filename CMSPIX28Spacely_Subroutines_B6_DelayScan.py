# spacely
from Master_Config import *

# python modules
import sys
try:
    import os
    import time
    import tqdm
    import numpy as np
    import math
    import json
    from datetime import datetime
except ImportError as e:
    loud_message(header_import_error, f"{__file__}: {str(e)}")
    sys.exit(1)  # Exit script immediately


#-----------------------------------------------------------------------
# helpers shared by PulseDelayScan and ScurveDelaySweep
#-----------------------------------------------------------------------

def DelayScanPlan(delay_min_ns, delay_max_ns, delay_step_ns, delayMode="PG", injection_delay='7', bxclk_period='28'):
    # plan for every delay point: (total delay offset [ns], pulse generator delay offset [ns], injection_delay in hex)
    # returns None if the settings are not valid
    if delayMode == "FW":
        period = int(bxclk_period, 16)
        inj0 = int(injection_delay, 16)
        half = period//2
        if not 1 <= inj0 < period:
            print(f"injection_delay = {injection_delay} must be between 1 and bxclk_period-1 = {period-1:X} (hex) for delayMode='FW'.")
            return None
        # above period/2 (= test_delay 0x14) the trigger fires one BxCLK period earlier: effective value inj0 - period (e.g. '1A' = -14)
        if inj0 > half:
            inj0 -= period
        # 2.5 ns grid; only injection_delay in the first half of the BxCLK period (1..period/2) injects a pulse
        # points on the grid inside [delay_min_ns, delay_max_ns], step rounded to a multiple of 2.5 ns (at least 2.5 ns)
        k = max(1, int(round(delay_step_ns/2.5)))
        n = np.arange(int(np.ceil(delay_min_ns/2.5 - 1e-6)), int(np.floor(delay_max_ns/2.5 + 1e-6)) + 1, k)
        if abs(k*2.5 - delay_step_ns) > 1e-6 or abs(n[0]*2.5 - delay_min_ns) > 1e-6:
            print(f"delayMode='FW': using the 2.5 ns firmware grid, {n[0]*2.5:.1f} to {n[-1]*2.5:.1f} ns in steps of {k*2.5:.1f} ns")
        seg = np.floor((n + inj0 - 1)/half).astype(int)      # half BxCLK periods the pulse generator has to move
        inj = inj0 + n - seg*half                             # injection_delay for this point, always in 1..period/2
        plan = [(round(2.5*ni, 3), round(2.5*half*si, 3), f"{ii:X}") for ni, si, ii in zip(n, seg, inj)]
        if len(set(seg)) > 1:
            print(f"delayMode='FW': the range spans {len(set(seg))} half BxCLK periods, the pulse generator delay changes by {2.5*half:.1f} ns between them. "
                  "Its delay resolution can offset the segments from each other by up to one of its steps: check the continuity at the segment boundaries.")
    else:
        # exact steps of delay_step_ns from delay_min_ns, last point is the largest one <= delay_max_ns
        n_step = int(np.floor((delay_max_ns - delay_min_ns)/delay_step_ns + 1e-6))+1
        delay_steps_ns = delay_min_ns + delay_step_ns*np.arange(n_step)
        plan = [(round(d, 3), round(d, 3), injection_delay) for d in delay_steps_ns]
    return plan

def DelayScanStatic(nPix, nsample, scan_load_delay, startBxclkState, bxclk_delay, bxclk_period, scanLoadPhase):
    # static configuration for IP2 test 5 - same as PreProgSCurveBurst
    nPixHex = int_to_32bit_hex(nPix)
    nsampleHex = int_to_32bit_hex(nsample)
    x = bin(int(scanLoadPhase, 16))[2:].zfill(6)
    scanLoadPhase1= hex(int(x[:2], 2))[2:]
    scanLoadPhase0= hex(int(x[2:], 2))[2:]
    hex_lists = [
        ["4'h2", "4'h2", f"4'h{scanLoadPhase0}", "1'h0",f"6'h{scan_load_delay}", "1'h1", f"1'h{startBxclkState}", f"5'h{bxclk_delay}", f"6'h{bxclk_period}"],
        ["4'h2", "4'h4", "3'h3", f"2'h{scanLoadPhase1}", f"11'h{nsampleHex}", f"8'h{nPixHex}"],
    ]
    sw_write32_0(hex_lists)
    sw_read32_0= sw_read32()

def DelayScanBurst(inj_hex, nsample, nIter, scanLoopBackBit, test_sample, test_delay):
    # run IP2 test 5 nIter times and return the samples, shape (nsample*nIter, 3)
    save_data = []
    for j in tqdm.tqdm(range(nIter), desc="Number of Samples", leave=False):

        # write configuration
        hex_lists = [
            [
                "4'h2",  # firmware id
                "4'hF",  # op code for execute
                "1'h1",  # 1 bit for w_execute_cfg_test_mask_reset_not_index
                f"6'h{inj_hex}", # 6 bits for w_execute_cfg_test_injection_delay_index_max
                f"1'h{scanLoopBackBit}",  # 1 bit for w_execute_cfg_test_loopback
                "4'h3",  # Test 5 is the only test none thermometrically encoded because of lack of code space
                f"6'h{test_sample}", # 6 bits for w_execute_cfg_test_sample_index_max - w_execute_cfg_test_sample_index_min
                f"6'h{test_delay}"  # 6 bits for w_execute_cfg_test_delay_index_max - w_execute_cfg_test_delay_index_min
            ]
        ]
        sw_write32_0(hex_lists)

        # prepare the word list to read
        maxWordFWArray = 128
        nword = math.ceil(nsample*3/32)
        base_addr = maxWordFWArray - nword  # first word address to read: from 128-nword to 127
        words = ["0"*32] * nword
        # added time for burst to complete
        time.sleep(100e-6*nsample)

        # read all nword words from DATA_ARRAY_1 (opcode 0xD) in a single round trip
        raw_words, _, _, _ = sw_readStream(do_sw_read32_1 = False, N = nword, opcode = 0xD, base_addr = base_addr)
        for i, iW in enumerate(range(base_addr, maxWordFWArray)):
            words[(maxWordFWArray-1)-iW] = int_to_32bit(raw_words[i])

        # save words
        s = [int(i) for i in "".join(words)]
        # Cutting last bit because 3x1365 = 4095
        s = s[:nsample*3]
        save_data.append(s)

    # same bit ordering as PreProgSCurveBurst
    save_data = np.stack(save_data, 0)
    save_data = save_data.reshape(nsample*nIter, 3)
    # samples are 0/1: saved as uint8 (8x smaller files than int64, same hit rates in the analysis)
    return np.ascontiguousarray(save_data[:,::-1], dtype=np.uint8)

def DelayScanSettings(outDir, **settings):
    # save the timing settings of this run, so scope measurements of the timing (for the 2D map overlay) can be matched to the settings
    with open(os.path.join(outDir, "scan_settings.json"), "w") as fs:
        json.dump(settings, fs, indent=1)


#-----------------------------------------------------------------------
# PulseDelayScan function
#-----------------------------------------------------------------------
# This test measures the hit rate of a single pixel as a function of the
# pulse generator delay (ie: when the injected charge arrives w.r.t. BxCLK / scanLoad)
# This function programs a single pixel (optional) and uses IP2 test 5 (burst) for statistics
# 1. Set static array 0 and static array 1 to configure the correct frequency and scanLoad arrival time and phases.
# 2. Static array 1 needs to be configured also with the number of samples (nSample) and the pixel number to stack (nPix)
# 3. Set the pulse generator amplitude to a fixed v_asic
# 4. loop over the pulse generator burst delay: base_delay + [delay_min_ns, delay_max_ns] in steps of delay_step_ns
# 5. Execute IP2 test 5, read DATA_ARRAY_1 and save the samples to delay_<ns>.npy
# delayMode = "PG": every delay step is a pulse generator delay change (resolution limited by the pulse generator, ~8 ns for the BK4065)
# delayMode = "FW": 2.5 ns steps with the firmware injection_delay (the 400 MHz FPGA clock, trigger position within one BxCLK period),
#                   only injection_delay = 1..period/2 injects (21..40 gave no hits at bxclk_period '28'), so the pulse generator
#                   delay changes by half BxCLK periods when the scan range needs more than one half period
# The pulse generator must already be initialized (BK4600_INIT(), SDG7102A_INIT() or A81104A_INIT())
# pulseGen = None uses the bench default FNAL_SETTINGS["pulseGen"] in CMSPIX28Spacely_Config.py (set "A81104A" on the 81104A bench)
# Analysis and plots: CMSPIX28_DAQ/lab_analysis/PulseDelayScan.py (run through launchAnalysis.py)
#-----------------------------------------------------------------------

def PulseDelayScan(
        nPix = 1,
        progPixel = True,
        v_asic = 0.1,
        delay_min_ns = 0,
        delay_max_ns = 100,
        delay_step_ns = 1,
        pulseGen = None, # key of PULSEGEN in A0, None = bench default FNAL_SETTINGS["pulseGen"]
        base_delay = None, # None uses the delay from the pulse generator INIT. The scan is an offset from this. Set to 0 for absolute delays
        scan_load_delay = '5',
        startBxclkState = '0',
        bxclk_delay = '10',
        bxclk_period = '28',
        injection_delay = '7',
        scanLoopBackBit = '0',
        test_sample = '0F',
        scanLoadPhase = '26',
        test_delay = '14',
        tsleep = 250e-3, # wait after setting the pulse amplitude
        tsleep_delay = 100e-3, # wait after each pulse generator delay change
        nsample = 1365,
        nIter = 1,
        verify = False,
        dataDir = FNAL_SETTINGS["storageDirectory"],
        dateTime = None,
        testType = "PulseDelayScan",
        vthLabel = "vth0", # threshold used to name the sub folder for PulseDelayScanVTH
        delayMode = "PG", # "PG": pulse generator delay steps, "FW": 2.5 ns firmware injection_delay steps (see above)
):

    if nsample>1365:
        print("You asked for more samples per iteration that the firmware can achieve. Max allowed is nsample = 1365. Please increase nIter instead and rerun.")
        return

    pulseGen = pulseGenName(pulseGen)
    if base_delay is None:
        base_delay = PULSEGEN[pulseGen]["base_delay"]

    # program single pixel
    if progPixel:
        ProgPixelsOnly(configclk_period='64', cfg_test_delay='5', cfg_test_sample='20',cfg_test_gate_config_clk ='1', pixelList = [nPix], pixelValue=[1])

    DelayScanStatic(nPix, nsample, scan_load_delay, startBxclkState, bxclk_delay, bxclk_period, scanLoadPhase)

    # delay points (in ns, offset from base_delay)
    plan = DelayScanPlan(delay_min_ns, delay_max_ns, delay_step_ns, delayMode, injection_delay, bxclk_period)
    if plan is None:
        return

    # negative offsets are fine as long as the absolute pulse generator delay stays positive
    if base_delay + min(p[1] for p in plan)*1e-9 < 0:
        print(f"delay_min_ns = {delay_min_ns} ns would give a negative pulse generator delay (base delay is {base_delay*1e9:.1f} ns). Increase delay_min_ns or base_delay and rerun.")
        return

    # 400MHz is the FPGA clock
    bxclk_period_inMhz = 400/int(bxclk_period, 16)
    injection_delay_in_ns = int(injection_delay,16)*2.5
    bxclk_delay_in_ns = int(bxclk_delay,16)*2.5

    # configure chip info
    chipInfo = f"ChipVersion{FNAL_SETTINGS['chipVersion']}_ChipID{FNAL_SETTINGS['chipID']}_SuperPix{2 if V_LEVEL['SUPERPIX'] == 0.9 else 1}"
    # configure test info
    testInfo = (dateTime if dateTime else datetime.now().strftime("%Y.%m.%d_%H.%M.%S")) + f"_{testType}"
    # configure based on test type
    if testType == "PulseDelayScanVTH":
        testInfo += f"_vasic{v_asic:.3f}_baseDly{base_delay*1e9:.1f}_dlyMin{delay_min_ns:.1f}_dlyMax{delay_max_ns:.1f}_dlyStep{delay_step_ns:.2f}_nSample{nsample*nIter}_vdda{V_LEVEL['vdda']:.3f}_BXCLKf{bxclk_period_inMhz:.2f}_BxCLKDly{bxclk_delay_in_ns:.2f}_injDly{injection_delay_in_ns:.2f}_Ibias{V_LEVEL['Ibias']:.3f}_nPix{nPix}"
        pixelInfo = f"vth{V_LEVEL[vthLabel]:.3f}"
    elif testType == "PulseDelayScanMatrix":
        testInfo += f"_vasic{v_asic:.3f}_baseDly{base_delay*1e9:.1f}_dlyMin{delay_min_ns:.1f}_dlyMax{delay_max_ns:.1f}_dlyStep{delay_step_ns:.2f}_nSample{nsample*nIter}_vdda{V_LEVEL['vdda']:.3f}_BXCLKf{bxclk_period_inMhz:.2f}_BxCLKDly{bxclk_delay_in_ns:.2f}_injDly{injection_delay_in_ns:.2f}_Ibias{V_LEVEL['Ibias']:.3f}"
        pixelInfo = os.path.join(f"nPix{nPix}", f"vth{V_LEVEL[vthLabel]:.3f}")
    else:
        testInfo += f"_vasic{v_asic:.3f}_baseDly{base_delay*1e9:.1f}_dlyMin{delay_min_ns:.1f}_dlyMax{delay_max_ns:.1f}_dlyStep{delay_step_ns:.2f}_nSample{nsample*nIter}_vdda{V_LEVEL['vdda']:.3f}_BXCLKf{bxclk_period_inMhz:.2f}_BxCLKDly{bxclk_delay_in_ns:.2f}_injDly{injection_delay_in_ns:.2f}_vth0-{V_LEVEL['vth0']:.3f}_vth1-{V_LEVEL['vth1']:.3f}_vth2-{V_LEVEL['vth2']:.3f}_Ibias{V_LEVEL['Ibias']:.3f}_nPix{nPix}"
        pixelInfo = ""

    if delayMode == "FW":
        testInfo += "_dlyModeFW"

    # output directory
    outDir = os.path.join(dataDir, chipInfo, testInfo, pixelInfo)
    print(f"Saving results to {outDir}")
    os.makedirs(outDir, exist_ok=True)
    os.chmod(outDir, mode=0o777)

    # set the injected amplitude once
    # The Pulse generator voltage is divided by 2 at the ASIC input vin_test due to the 50ohm divider
    PULSEGEN[pulseGen]["set_hlev"](v_asic*2)
    time.sleep(tsleep)

    try:
        # timing settings of this run, to match scope measurements of the timing (for the 2D map overlay) to the settings
        DelayScanSettings(outDir, bxclk_period=bxclk_period, bxclk_delay=bxclk_delay, scanLoadPhase=scanLoadPhase, scan_load_delay=scan_load_delay,
                          injection_delay=injection_delay, test_delay=test_delay, test_sample=test_sample, base_delay_ns=base_delay*1e9,
                          pulseGen=pulseGen, delayMode=delayMode, v_asic=v_asic, nPix=nPix)

        # save the plan for FW mode: which pulse generator delay and injection_delay gave each point
        if delayMode == "FW":
            np.savez(os.path.join(outDir, "delay_plan.npz"), delay_ns=[p[0] for p in plan], pg_delay_ns=[p[1] for p in plan], injection_delay=[int(p[2], 16) for p in plan])

        # loop over the delay steps
        pg_set, readback = None, None
        for dly_ns, pg_ns, inj_hex in tqdm.tqdm(plan, desc="Delay Step"):

            # only touch the pulse generator when its delay changes
            if pg_ns != pg_set:
                readback = PULSEGEN_DLAY_SWEEP(base_delay + pg_ns*1e-9, pulseGen=pulseGen, verify=verify)
                time.sleep(tsleep_delay) # added time for pulse generator to settle after the delay change
                pg_set = pg_ns

            save_data = DelayScanBurst(inj_hex, nsample, nIter, scanLoopBackBit, test_sample, test_delay)

            # save data
            outFileName = os.path.join(outDir, f"delay_{dly_ns:.3f}.npy")
            np.save(outFileName, save_data)

            # quick look at the bench, full analysis is in lab_analysis/PulseDelayScan.py
            readbackInfo = f" (PG reports {(readback - base_delay)*1e9:.3f} ns)" if readback is not None else ""
            if delayMode == "FW":
                readbackInfo += f" [PG offset {pg_ns:.1f} ns, injection_delay {inj_hex}]"
            tqdm.tqdm.write(f"delay {dly_ns:.3f} ns{readbackInfo}: hit rate any bit = {100*np.any(save_data, axis=1).mean():.1f}%")

    finally:
        # always put the pulse generator delay back to where it was
        PULSEGEN_DLAY_SWEEP(base_delay, pulseGen=pulseGen)

    return outDir


#-----------------------------------------------------------------------
# PulseDelayScanSweepVTH function
#-----------------------------------------------------------------------
# This function programs a single pixel and runs PulseDelayScan while sweeping the threshold voltages
# By default vth0, vth1 and vth2 are set to the same value (like SCurveSweepVTH); use vthNames to sweep only some of them
# All thresholds are stored in the same test folder, one vth<value> sub folder per threshold (like MatrixVTH)
# The thresholds are restored to their starting values at the end
# Analysis, 1D plots and the 2D hit map (delay vs threshold): CMSPIX28_DAQ/lab_analysis/PulseDelayScan.py
#-----------------------------------------------------------------------

def PulseDelayScanSweepVTH(
        nPix = 1,
        vth_min = 0.01,
        vth_max = 0.2,
        vth_step = 0.01,
        vthNames = ["vth0", "vth1", "vth2"],
        v_asic = 0.1,
        delay_min_ns = 0,
        delay_max_ns = 100,
        delay_step_ns = 1,
        pulseGen = None,
        base_delay = None,
        nsample = 1365,
        nIter = 1,
        verify = False,
        tsleep_vth = 0.1,
        tsleep_delay = 100e-3, # wait after each pulse generator delay change
        dataDir = FNAL_SETTINGS["storageDirectory"],
        dateTime = None, # set by PulseDelayScanMatrix so all pixels share one test folder
        testType = "PulseDelayScanVTH",
        **kwargs, # any other PulseDelayScan setting (injection_delay, bxclk_delay, ...)
):

    # program single pixel once, PulseDelayScan does not need to reprogram it
    ProgPixelsOnly(configclk_period='64', cfg_test_delay='5', cfg_test_sample='20',cfg_test_gate_config_clk ='1', pixelList = [nPix], pixelValue=[1])

    # same timestamp for every threshold so they end up in the same folder
    now = dateTime if dateTime else datetime.now().strftime("%Y.%m.%d_%H.%M.%S")

    # Sweep range
    # exact steps of vth_step from vth_min, last point is the largest one <= vth_max
    n_step = int(np.floor((vth_max - vth_min)/vth_step + 1e-6))+1
    vthList = vth_min + vth_step*np.arange(n_step)

    # remember starting thresholds to restore at the end
    vthStart = {name : V_LEVEL[name] for name in vthNames}

    outDir = None
    try:
        for vth in vthList:
            vth = round(vth, 4)
            print(f"Setting {vthNames} = {vth:.3f} V")
            for name in vthNames:
                V_PORT[name].set_voltage(vth)
                V_LEVEL[name] = vth
            time.sleep(tsleep_vth) # let the bias settle
            V_PORT["vdda"].get_current()

            # read back what the board actually set
            for name in vthNames:
                v_rd = V_PORT[name].get_voltage()
                print(f"  {name}: set {vth:.4f} V, read back {v_rd:.4f} V")
                if abs(v_rd - vth) > vth_step/2:
                    print(f"  WARNING: {name} read back differs from the set value by more than half a step ({vth_step/2*1e3:.1f} mV)")

            vthDir = PulseDelayScan(
                nPix = nPix,
                progPixel = False,
                v_asic = v_asic,
                delay_min_ns = delay_min_ns,
                delay_max_ns = delay_max_ns,
                delay_step_ns = delay_step_ns,
                pulseGen = pulseGen,
                base_delay = base_delay,
                nsample = nsample,
                nIter = nIter,
                verify = verify,
                dataDir = dataDir,
                dateTime = now,
                testType = testType,
                vthLabel = vthNames[0],
                tsleep_delay = tsleep_delay,
                **kwargs
            )
            outDir = os.path.dirname(os.path.normpath(vthDir))

    finally:
        # put the thresholds back
        for name, v in vthStart.items():
            V_PORT[name].set_voltage(v)
            V_LEVEL[name] = v

    return outDir


#-----------------------------------------------------------------------
# PulseDelayScanMatrix function
#-----------------------------------------------------------------------
# Runs PulseDelayScanSweepVTH (delay vs threshold hit map) for every pixel in pixelList, like SCurveMatrix
# Each pixel is programmed alone, then swept over thresholds and pulse generator delays
# All pixels are stored in the same test folder: <test>/nPix<n>/vth<V>/delay_<ns>.npy
# A full sweep is long: the time per pixel is printed before starting; use pixelList to run a subset
# Analysis (2D maps per bit, cumulative hit rate vs threshold, width at half maximum threshold per pixel):
# CMSPIX28_DAQ/lab_analysis/PulseDelayScan.py (run through launchAnalysis.py)
#-----------------------------------------------------------------------

def PulseDelayScanMatrix(
        pixelList = None, # None = all 256 pixels
        vth_min = 0.002,
        vth_max = 0.120,
        vth_step = 0.004,
        vthNames = ["vth0", "vth1", "vth2"],
        v_asic = 0.1,
        delay_min_ns = -50,
        delay_max_ns = 50,
        delay_step_ns = 2,
        tsleep_delay = 100e-3,
        tsleep_vth = 0.1,
        nsample = 1365,
        nIter = 1,
        dataDir = FNAL_SETTINGS["storageDirectory"],
        **kwargs, # any other PulseDelayScan setting (injection_delay, bxclk_delay, scan_load_delay, pulseGen, base_delay, ...)
):

    if pixelList is None:
        pixelList = list(range(256))

    # rough time estimate: delay wait + burst (100us per sample) + ~50 ms readout per point
    nVth = int(np.floor((vth_max - vth_min)/vth_step + 1e-6))+1
    nDelay = int(np.floor((delay_max_ns - delay_min_ns)/delay_step_ns + 1e-6))+1
    if kwargs.get("delayMode", "PG") == "FW":
        nSeg = int(np.ceil((delay_max_ns - delay_min_ns)/(2.5*(int(kwargs.get("bxclk_period", '28'), 16)//2)))) + 1
        tPixel = nVth*(nDelay*(100e-6*nsample*nIter + 0.05) + nSeg*tsleep_delay + tsleep_vth)
    else:
        tPoint = tsleep_delay + 100e-6*nsample*nIter + 0.05
        tPixel = nVth*(nDelay*tPoint + tsleep_vth)
    print(f"PulseDelayScanMatrix: {len(pixelList)} pixels x {nVth} thresholds x {nDelay} delays")
    print(f"Estimated time: ~{tPixel/60:.1f} min per pixel, ~{len(pixelList)*tPixel/3600:.1f} h in total")

    # same timestamp for every pixel so they end up in the same folder
    now = datetime.now().strftime("%Y.%m.%d_%H.%M.%S")

    outDir = None
    for iP, nPix in enumerate(pixelList):
        print(f"Pixel {nPix} ({iP+1}/{len(pixelList)})")
        pixDir = PulseDelayScanSweepVTH(
            nPix = nPix,
            vth_min = vth_min,
            vth_max = vth_max,
            vth_step = vth_step,
            vthNames = vthNames,
            v_asic = v_asic,
            delay_min_ns = delay_min_ns,
            delay_max_ns = delay_max_ns,
            delay_step_ns = delay_step_ns,
            tsleep_delay = tsleep_delay,
            tsleep_vth = tsleep_vth,
            nsample = nsample,
            nIter = nIter,
            dataDir = dataDir,
            dateTime = now,
            testType = "PulseDelayScanMatrix",
            **kwargs
        )
        if pixDir is not None:
            outDir = os.path.dirname(os.path.normpath(pixDir))

    return outDir


#-----------------------------------------------------------------------
# ScurveDelaySweep function
#-----------------------------------------------------------------------
# Same 2D hit map (delay vs threshold) as PulseDelayScanSweepVTH, but with the loops swapped:
# at every delay the threshold is swept like PreProgSCurveBurst_StaticPulse (fixed pulse amplitude v_asic, vth swept),
# then the delay moves to the next point. The pulse generator delay changes once per delay instead of once per point
# delayMode = "PG" or "FW" with the same delay plan as PulseDelayScan (see above)
# By default vth0, vth1 and vth2 are set to the same value; use vthNames to sweep only some of them
# Output: <test>/delay_<ns>/vth_<V>.npy (matrix: <test>/nPix<n>/delay_<ns>/vth_<V>.npy)
# The thresholds and the pulse generator delay are restored at the end
# Analysis (2D maps per bit, cumulative hit rate vs threshold, matrix width at half maximum threshold):
# CMSPIX28_DAQ/lab_analysis/PulseDelayScan.py (run through launchAnalysis.py)
#-----------------------------------------------------------------------

def ScurveDelaySweep(
        nPix = 1,
        progPixel = True,
        v_asic = 0.1,
        vth_min = 0.001,
        vth_max = 0.080,
        vth_step = 0.002,
        vthNames = ["vth0", "vth1", "vth2"],
        delay_min_ns = -50,
        delay_max_ns = 50,
        delay_step_ns = 2.5,
        pulseGen = None, # key of PULSEGEN in A0, None = bench default FNAL_SETTINGS["pulseGen"]
        base_delay = None, # None uses the delay from the pulse generator INIT. The scan is an offset from this
        scan_load_delay = '5',
        startBxclkState = '0',
        bxclk_delay = '10',
        bxclk_period = '28',
        injection_delay = '7',
        scanLoopBackBit = '0',
        test_sample = '0F',
        scanLoadPhase = '26',
        test_delay = '14',
        tsleep = 250e-3, # wait after setting the pulse amplitude
        tsleep_vth = 10e-3, # wait after each threshold change (same as PreProgSCurveBurst_StaticPulse)
        tsleep_delay = 100e-3, # wait after each pulse generator delay change
        nsample = 1365,
        nIter = 1,
        verify = False,
        dataDir = FNAL_SETTINGS["storageDirectory"],
        dateTime = None, # set by ScurveDelaySweepMatrix / ScurveDelaySweepISource so all runs share one test folder
        testType = "ScurveDelaySweep",
        delayMode = "PG", # "PG": pulse generator delay steps, "FW": 2.5 ns firmware injection_delay steps
):

    if nsample>1365:
        print("You asked for more samples per iteration that the firmware can achieve. Max allowed is nsample = 1365. Please increase nIter instead and rerun.")
        return

    pulseGen = pulseGenName(pulseGen)
    if base_delay is None:
        base_delay = PULSEGEN[pulseGen]["base_delay"]

    # delay points (in ns, offset from base_delay)
    plan = DelayScanPlan(delay_min_ns, delay_max_ns, delay_step_ns, delayMode, injection_delay, bxclk_period)
    if plan is None:
        return
    if base_delay + min(p[1] for p in plan)*1e-9 < 0:
        print(f"delay_min_ns = {delay_min_ns} ns would give a negative pulse generator delay (base delay is {base_delay*1e9:.1f} ns). Increase delay_min_ns or base_delay and rerun.")
        return

    # thresholds: exact steps of vth_step from vth_min, last point is the largest one <= vth_max
    n_step = int(np.floor((vth_max - vth_min)/vth_step + 1e-6))+1
    vthList = [round(v, 4) for v in vth_min + vth_step*np.arange(n_step)]

    # rough time estimate: threshold wait + burst (100us per sample) + ~50 ms readout per point
    nPG = len(set(p[1] for p in plan))
    tTotal = len(plan)*len(vthList)*(tsleep_vth + 100e-6*nsample*nIter + 0.05) + nPG*tsleep_delay
    print(f"ScurveDelaySweep pixel {nPix}: {len(plan)} delays x {len(vthList)} thresholds, ~{tTotal/60:.1f} min")

    # program single pixel
    if progPixel:
        ProgPixelsOnly(configclk_period='64', cfg_test_delay='5', cfg_test_sample='20',cfg_test_gate_config_clk ='1', pixelList = [nPix], pixelValue=[1])

    DelayScanStatic(nPix, nsample, scan_load_delay, startBxclkState, bxclk_delay, bxclk_period, scanLoadPhase)

    # 400MHz is the FPGA clock
    bxclk_period_inMhz = 400/int(bxclk_period, 16)
    injection_delay_in_ns = int(injection_delay,16)*2.5
    bxclk_delay_in_ns = int(bxclk_delay,16)*2.5

    # configure chip info
    chipInfo = f"ChipVersion{FNAL_SETTINGS['chipVersion']}_ChipID{FNAL_SETTINGS['chipID']}_SuperPix{2 if V_LEVEL['SUPERPIX'] == 0.9 else 1}"
    # configure test info
    testInfo = (dateTime if dateTime else datetime.now().strftime("%Y.%m.%d_%H.%M.%S")) + f"_{testType}"
    testInfo += f"_vasic{v_asic:.3f}_baseDly{base_delay*1e9:.1f}_dlyMin{delay_min_ns:.1f}_dlyMax{delay_max_ns:.1f}_dlyStep{delay_step_ns:.2f}_vthMin{vth_min:.3f}_vthMax{vth_max:.3f}_vthStep{vth_step:.4f}_nSample{nsample*nIter}_vdda{V_LEVEL['vdda']:.3f}_BXCLKf{bxclk_period_inMhz:.2f}_BxCLKDly{bxclk_delay_in_ns:.2f}_injDly{injection_delay_in_ns:.2f}_Ibias{V_LEVEL['Ibias']:.3f}"
    if testType == "ScurveDelaySweepMatrix":
        pixelInfo = f"nPix{nPix}"
    elif testType == "ScurveDelaySweepISource":
        testInfo += f"_nPix{nPix}"
        pixelInfo = f"ISource{I_LEVEL['ISource10uA']*1e6:.2f}uA"
    else:
        testInfo += f"_nPix{nPix}"
        pixelInfo = ""
    if delayMode == "FW":
        testInfo += "_dlyModeFW"

    # output directory
    outDir = os.path.join(dataDir, chipInfo, testInfo, pixelInfo)
    print(f"Saving results to {outDir}")
    os.makedirs(outDir, exist_ok=True)
    os.chmod(outDir, mode=0o777)

    # set the injected amplitude once
    # The Pulse generator voltage is divided by 2 at the ASIC input vin_test due to the 50ohm divider
    PULSEGEN[pulseGen]["set_hlev"](v_asic*2)
    time.sleep(tsleep)

    # remember starting thresholds to restore at the end
    vthStart = {name : V_LEVEL[name] for name in vthNames}

    try:
        # timing settings of this run, to match scope measurements of the timing (for the 2D map overlay) to the settings
        DelayScanSettings(outDir, bxclk_period=bxclk_period, bxclk_delay=bxclk_delay, scanLoadPhase=scanLoadPhase, scan_load_delay=scan_load_delay,
                          injection_delay=injection_delay, test_delay=test_delay, test_sample=test_sample, base_delay_ns=base_delay*1e9,
                          pulseGen=pulseGen, delayMode=delayMode, v_asic=v_asic, nPix=nPix, vthNames=vthNames)

        # save the plan for FW mode: which pulse generator delay and injection_delay gave each point
        if delayMode == "FW":
            np.savez(os.path.join(outDir, "delay_plan.npz"), delay_ns=[p[0] for p in plan], pg_delay_ns=[p[1] for p in plan], injection_delay=[int(p[2], 16) for p in plan])

        # loop over the delay steps, sweep the threshold at each delay
        pg_set = None
        for iD, (dly_ns, pg_ns, inj_hex) in enumerate(tqdm.tqdm(plan, desc="Delay Step")):

            # only touch the pulse generator when its delay changes
            if pg_ns != pg_set:
                PULSEGEN_DLAY_SWEEP(base_delay + pg_ns*1e-9, pulseGen=pulseGen, verify=verify)
                time.sleep(tsleep_delay) # added time for pulse generator to settle after the delay change
                pg_set = pg_ns

            dlyDir = os.path.join(outDir, f"delay_{dly_ns:.3f}")
            os.makedirs(dlyDir, exist_ok=True)

            hitAny = []
            for vth in tqdm.tqdm(vthList, desc="Threshold Step", leave=False):
                for name in vthNames:
                    V_PORT[name].set_voltage(vth)
                    V_LEVEL[name] = vth
                time.sleep(tsleep_vth) # let the bias settle

                # read back what the board actually set, once for every threshold (first delay only, it is the same afterwards)
                if iD == 0:
                    for name in vthNames:
                        v_rd = V_PORT[name].get_voltage()
                        if abs(v_rd - vth) > vth_step/2:
                            tqdm.tqdm.write(f"  WARNING: {name} set {vth:.4f} V, read back {v_rd:.4f} V (more than half a step off)")

                save_data = DelayScanBurst(inj_hex, nsample, nIter, scanLoopBackBit, test_sample, test_delay)
                np.save(os.path.join(dlyDir, f"vth_{vth:.4f}.npy"), save_data)
                hitAny.append(100*np.any(save_data, axis=1).mean())

            # quick look at the bench, full analysis is in lab_analysis/PulseDelayScan.py
            hitAny = np.array(hitAny)
            above = [v for v, h in zip(vthList, hitAny) if h >= 50]
            pgInfo = f" [PG offset {pg_ns:.1f} ns, injection_delay {inj_hex}]" if delayMode == "FW" else ""
            tqdm.tqdm.write(f"delay {dly_ns:.3f} ns{pgInfo}: max hit rate any bit = {hitAny.max():.1f}%, "
                            + (f"highest threshold with >= 50% = {1000*max(above):.1f} mV" if above else "no threshold with >= 50%"))

    finally:
        # put the thresholds and the pulse generator delay back
        for name, v in vthStart.items():
            V_PORT[name].set_voltage(v)
            V_LEVEL[name] = v
        PULSEGEN_DLAY_SWEEP(base_delay, pulseGen=pulseGen)

    return outDir


#-----------------------------------------------------------------------
# ScurveDelaySweepMatrix function
#-----------------------------------------------------------------------
# Runs ScurveDelaySweep for every pixel in pixelList, like PulseDelayScanMatrix
# Each pixel is programmed alone; all pixels are stored in the same test folder: <test>/nPix<n>/delay_<ns>/vth_<V>.npy
# A full sweep is long: the time per pixel is printed before starting; use pixelList to run a subset
#-----------------------------------------------------------------------

def ScurveDelaySweepMatrix(
        pixelList = None, # None = all 256 pixels
        dataDir = FNAL_SETTINGS["storageDirectory"],
        **kwargs, # any other ScurveDelaySweep setting (v_asic, vth_min, delay_min_ns, delayMode, injection_delay, ...)
):

    if pixelList is None:
        pixelList = list(range(256))
    print(f"ScurveDelaySweepMatrix: {len(pixelList)} pixels")

    # same timestamp for every pixel so they end up in the same folder
    now = datetime.now().strftime("%Y.%m.%d_%H.%M.%S")

    outDir = None
    for iP, nPix in enumerate(pixelList):
        print(f"Pixel {nPix} ({iP+1}/{len(pixelList)})")
        pixDir = ScurveDelaySweep(
            nPix = nPix,
            progPixel = True,
            dataDir = dataDir,
            dateTime = now,
            testType = "ScurveDelaySweepMatrix",
            **kwargs
        )
        if pixDir is None:
            print("ScurveDelaySweep did not run, stopping the matrix scan.")
            break
        outDir = os.path.dirname(os.path.normpath(pixDir))

    return outDir


#-----------------------------------------------------------------------
# ScurveDelaySweepISource function
# ScurveDelaySweep of one pixel repeated for several ISource10uA currents
# Output: <test folder>/ISource<I>uA/delay_<ns>/vth_<V>.npy, one sub folder per current (I in uA)
# Analysis: CMSPIX28_DAQ/lab_analysis/PulseDelayScan.py (2D maps per current, Vmax and width at Vmax/2 vs current)
#-----------------------------------------------------------------------

def ScurveDelaySweepISource(
        nPix = 1,
        isourceList = [1e-6, 2e-6, 3e-6, 4e-6, 5e-6, 6e-6], # ISource10uA currents [A]
        tsleep_isource = 0.5, # wait after each current change
        dataDir = FNAL_SETTINGS["storageDirectory"],
        **kwargs, # any other ScurveDelaySweep setting (v_asic, vth_min, delay_min_ns, delayMode, injection_delay, ...)
):

    print(f"ScurveDelaySweepISource pixel {nPix}: ISource10uA = {', '.join(f'{i*1e6:.2f}' for i in isourceList)} uA")

    # same timestamp for every current so they end up in the same folder
    now = datetime.now().strftime("%Y.%m.%d_%H.%M.%S")

    # remember the starting current to restore at the end
    iStart = I_LEVEL["ISource10uA"]

    outDir = None
    try:
        for iI, isource in enumerate(isourceList):
            print(f"ISource10uA = {isource*1e6:.2f} uA ({iI+1}/{len(isourceList)})")
            I_PORT["ISource10uA"].set_current(isource)
            I_LEVEL["ISource10uA"] = isource
            time.sleep(tsleep_isource) # let the bias settle
            V_PORT["vdda"].get_current()

            iDir = ScurveDelaySweep(
                nPix = nPix,
                progPixel = (iI == 0), # program the pixel once, the current change does not touch the configuration
                dataDir = dataDir,
                dateTime = now,
                testType = "ScurveDelaySweepISource",
                **kwargs
            )
            if iDir is None:
                print("ScurveDelaySweep did not run, stopping the ISource10uA sweep.")
                break
            outDir = os.path.dirname(os.path.normpath(iDir))

    finally:
        I_PORT["ISource10uA"].set_current(iStart)
        I_LEVEL["ISource10uA"] = iStart

    return outDir


#-----------------------------------------------------------------------
# ScurveDelaySweepAmp function
#-----------------------------------------------------------------------
# Same 2D scan as ScurveDelaySweep, but the threshold is kept constant and the pulse generator amplitude is swept:
# at every delay the injected amplitude v_asic is swept from vasic_min to vasic_max, then the delay moves to the next point
# vth is applied to all vthNames once at the start (default vth0, vth1 and vth2 at the same value)
# delayMode = "PG" or "FW" with the same delay plan as PulseDelayScan (see above)
# The first point after a pulse generator delay change is at vasic_min (small pulse, normally no hits), so a delay change
# that has not settled yet does not show up as a hit
# Output: <test>/delay_<ns>/vasic_<V>.npy (v_asic at the ASIC input, half of the pulse generator high level)
#         (matrix: <test>/nPix<n>/delay_<ns>/vasic_<V>.npy)
# The thresholds and the pulse generator delay are restored at the end; the amplitude is left at the last point
# Analysis (2D maps delay vs v_asic per bit, 50% amplitude vs delay, hit window edges vs amplitude):
# CMSPIX28_DAQ/lab_analysis/PulseDelayScan.py (run through launchAnalysis.py)
#-----------------------------------------------------------------------

def ScurveDelaySweepAmp(
        nPix = 1,
        progPixel = True,
        vth = 0.030, # fixed threshold [V]
        vthNames = ["vth0", "vth1", "vth2"],
        vasic_min = 0.010, # injected amplitude at the ASIC input [V]
        vasic_max = 0.200,
        vasic_step = 0.005,
        delay_min_ns = -62.5,
        delay_max_ns = 30,
        delay_step_ns = 2.5,
        pulseGen = None, # key of PULSEGEN in A0, None = bench default FNAL_SETTINGS["pulseGen"]
        base_delay = None, # None uses the delay from the pulse generator INIT. The scan is an offset from this
        scan_load_delay = '5',
        startBxclkState = '0',
        bxclk_delay = '10',
        bxclk_period = '28',
        injection_delay = '7',
        scanLoopBackBit = '0',
        test_sample = '0F',
        scanLoadPhase = '26',
        test_delay = '14',
        tsleep = 250e-3, # wait after setting the threshold
        tsleep_amp = 50e-3, # wait after each amplitude change
        tsleep_delay = 100e-3, # wait after each pulse generator delay change
        nsample = 1365,
        nIter = 1,
        verify = False,
        dataDir = FNAL_SETTINGS["storageDirectory"],
        dateTime = None,
        testType = "ScurveDelaySweepAmp",
        delayMode = "PG", # "PG": pulse generator delay steps, "FW": 2.5 ns firmware injection_delay steps
):

    if nsample>1365:
        print("You asked for more samples per iteration that the firmware can achieve. Max allowed is nsample = 1365. Please increase nIter instead and rerun.")
        return

    pulseGen = pulseGenName(pulseGen)
    if base_delay is None:
        base_delay = PULSEGEN[pulseGen]["base_delay"]

    # delay points (in ns, offset from base_delay)
    plan = DelayScanPlan(delay_min_ns, delay_max_ns, delay_step_ns, delayMode, injection_delay, bxclk_period)
    if plan is None:
        return
    if base_delay + min(p[1] for p in plan)*1e-9 < 0:
        print(f"delay_min_ns = {delay_min_ns} ns would give a negative pulse generator delay (base delay is {base_delay*1e9:.1f} ns). Increase delay_min_ns or base_delay and rerun.")
        return

    # amplitudes: exact steps of vasic_step from vasic_min, last point is the largest one <= vasic_max
    n_step = int(np.floor((vasic_max - vasic_min)/vasic_step + 1e-6))+1
    vasicList = [round(v, 4) for v in vasic_min + vasic_step*np.arange(n_step)]

    # rough time estimate: amplitude wait + ~20 ms to set it + burst (100us per sample) + ~50 ms readout per point
    nPG = len(set(p[1] for p in plan))
    tTotal = len(plan)*len(vasicList)*(tsleep_amp + 0.02 + 100e-6*nsample*nIter + 0.05) + nPG*tsleep_delay
    print(f"ScurveDelaySweepAmp pixel {nPix}: {len(plan)} delays x {len(vasicList)} amplitudes at vth = {vth*1000:.1f} mV, ~{tTotal/60:.1f} min")

    # program single pixel
    if progPixel:
        ProgPixelsOnly(configclk_period='64', cfg_test_delay='5', cfg_test_sample='20',cfg_test_gate_config_clk ='1', pixelList = [nPix], pixelValue=[1])

    DelayScanStatic(nPix, nsample, scan_load_delay, startBxclkState, bxclk_delay, bxclk_period, scanLoadPhase)

    # 400MHz is the FPGA clock
    bxclk_period_inMhz = 400/int(bxclk_period, 16)
    injection_delay_in_ns = int(injection_delay,16)*2.5
    bxclk_delay_in_ns = int(bxclk_delay,16)*2.5

    # configure chip info
    chipInfo = f"ChipVersion{FNAL_SETTINGS['chipVersion']}_ChipID{FNAL_SETTINGS['chipID']}_SuperPix{2 if V_LEVEL['SUPERPIX'] == 0.9 else 1}"
    # configure test info
    testInfo = (dateTime if dateTime else datetime.now().strftime("%Y.%m.%d_%H.%M.%S")) + f"_{testType}"
    testInfo += f"_vth{vth:.3f}_baseDly{base_delay*1e9:.1f}_dlyMin{delay_min_ns:.1f}_dlyMax{delay_max_ns:.1f}_dlyStep{delay_step_ns:.2f}_vasicMin{vasic_min:.3f}_vasicMax{vasic_max:.3f}_vasicStep{vasic_step:.4f}_nSample{nsample*nIter}_vdda{V_LEVEL['vdda']:.3f}_BXCLKf{bxclk_period_inMhz:.2f}_BxCLKDly{bxclk_delay_in_ns:.2f}_injDly{injection_delay_in_ns:.2f}_Ibias{V_LEVEL['Ibias']:.3f}"
    if testType == "ScurveDelaySweepAmpMatrix":
        pixelInfo = f"nPix{nPix}"
    else:
        testInfo += f"_nPix{nPix}"
        pixelInfo = ""
    if delayMode == "FW":
        testInfo += "_dlyModeFW"

    # output directory
    outDir = os.path.join(dataDir, chipInfo, testInfo, pixelInfo)
    print(f"Saving results to {outDir}")
    os.makedirs(outDir, exist_ok=True)
    os.chmod(outDir, mode=0o777)

    # remember starting thresholds to restore at the end
    vthStart = {name : V_LEVEL[name] for name in vthNames}

    try:
        # set the fixed threshold once and check what the board actually set
        for name in vthNames:
            V_PORT[name].set_voltage(vth)
            V_LEVEL[name] = vth
        time.sleep(tsleep) # let the bias settle
        for name in vthNames:
            v_rd = V_PORT[name].get_voltage()
            if abs(v_rd - vth) > 0.5e-3:
                print(f"WARNING: {name} set {vth:.4f} V, read back {v_rd:.4f} V")

        # timing settings of this run, to match scope measurements of the timing (for the 2D map overlay) to the settings
        DelayScanSettings(outDir, bxclk_period=bxclk_period, bxclk_delay=bxclk_delay, scanLoadPhase=scanLoadPhase, scan_load_delay=scan_load_delay,
                          injection_delay=injection_delay, test_delay=test_delay, test_sample=test_sample, base_delay_ns=base_delay*1e9,
                          pulseGen=pulseGen, delayMode=delayMode, vth=vth, nPix=nPix, vthNames=vthNames,
                          vasic_min=vasic_min, vasic_max=vasic_max, vasic_step=vasic_step)

        # save the plan for FW mode: which pulse generator delay and injection_delay gave each point
        if delayMode == "FW":
            np.savez(os.path.join(outDir, "delay_plan.npz"), delay_ns=[p[0] for p in plan], pg_delay_ns=[p[1] for p in plan], injection_delay=[int(p[2], 16) for p in plan])

        # loop over the delay steps, sweep the amplitude at each delay
        pg_set = None
        for dly_ns, pg_ns, inj_hex in tqdm.tqdm(plan, desc="Delay Step"):

            # only touch the pulse generator delay when it changes
            if pg_ns != pg_set:
                PULSEGEN_DLAY_SWEEP(base_delay + pg_ns*1e-9, pulseGen=pulseGen, verify=verify)
                time.sleep(tsleep_delay) # added time for pulse generator to settle after the delay change
                pg_set = pg_ns

            dlyDir = os.path.join(outDir, f"delay_{dly_ns:.3f}")
            os.makedirs(dlyDir, exist_ok=True)

            hitAny = []
            for v_asic in tqdm.tqdm(vasicList, desc="Amplitude Step", leave=False):
                # The Pulse generator voltage is divided by 2 at the ASIC input vin_test due to the 50ohm divider
                PULSEGEN[pulseGen]["set_hlev"](v_asic*2)
                time.sleep(tsleep_amp)

                save_data = DelayScanBurst(inj_hex, nsample, nIter, scanLoopBackBit, test_sample, test_delay)
                np.save(os.path.join(dlyDir, f"vasic_{v_asic:.4f}.npy"), save_data)
                hitAny.append(100*np.any(save_data, axis=1).mean())

            # quick look at the bench, full analysis is in lab_analysis/PulseDelayScan.py
            hitAny = np.array(hitAny)
            above = [v for v, h in zip(vasicList, hitAny) if h >= 50]
            pgInfo = f" [PG offset {pg_ns:.1f} ns, injection_delay {inj_hex}]" if delayMode == "FW" else ""
            tqdm.tqdm.write(f"delay {dly_ns:.3f} ns{pgInfo}: max hit rate any bit = {hitAny.max():.1f}%, "
                            + (f"lowest amplitude with >= 50% = {1000*min(above):.1f} mV" if above else "no amplitude with >= 50%"))

    finally:
        # put the thresholds and the pulse generator delay back
        for name, v in vthStart.items():
            V_PORT[name].set_voltage(v)
            V_LEVEL[name] = v
        PULSEGEN_DLAY_SWEEP(base_delay, pulseGen=pulseGen)

    return outDir


#-----------------------------------------------------------------------
# ScurveDelaySweepAmpMatrix function
#-----------------------------------------------------------------------
# Runs ScurveDelaySweepAmp for every pixel in pixelList, like ScurveDelaySweepMatrix
# Each pixel is programmed alone; all pixels are stored in the same test folder: <test>/nPix<n>/delay_<ns>/vasic_<V>.npy
# A full sweep is long: the time per pixel is printed before starting; use pixelList to run a subset
# Analysis: CMSPIX28_DAQ/lab_analysis/PulseDelayScan.py (amplitude threshold and time walk maps per bit)
#-----------------------------------------------------------------------

def ScurveDelaySweepAmpMatrix(
        pixelList = None, # None = all 256 pixels
        dataDir = FNAL_SETTINGS["storageDirectory"],
        **kwargs, # any other ScurveDelaySweepAmp setting (vth, vasic_min, delay_min_ns, delayMode, injection_delay, ...)
):

    if pixelList is None:
        pixelList = list(range(256))
    print(f"ScurveDelaySweepAmpMatrix: {len(pixelList)} pixels")

    # same timestamp for every pixel so they end up in the same folder
    now = datetime.now().strftime("%Y.%m.%d_%H.%M.%S")

    outDir = None
    for iP, nPix in enumerate(pixelList):
        print(f"Pixel {nPix} ({iP+1}/{len(pixelList)})")
        pixDir = ScurveDelaySweepAmp(
            nPix = nPix,
            progPixel = True,
            dataDir = dataDir,
            dateTime = now,
            testType = "ScurveDelaySweepAmpMatrix",
            **kwargs
        )
        if pixDir is None:
            print("ScurveDelaySweepAmp did not run, stopping the matrix scan.")
            break
        outDir = os.path.dirname(os.path.normpath(pixDir))

    return outDir


#-----------------------------------------------------------------------
# SCurve2D function
#-----------------------------------------------------------------------
# 2D S-curve map of one pixel: hit rate vs injected charge (v_asic) and threshold (vth), at the fixed injection timing of
# PreProgSCurveBurst_StaticPulse (pulse generator at its base delay, firmware injection_delay)
# Scanned "horizontally": the injected charge is set once (outer loop) and the threshold is swept at each charge (inner loop),
# so the pulse generator amplitude only changes len(vasicList) times
# vasicList (in V at the ASIC) overrides vasic_min / vasic_max / vasic_step
# By default vth0, vth1 and vth2 are set to the same value; use vthNames to sweep only some of them
# injSource = "PG": pulse generator (pulseGen, None = bench default FNAL_SETTINGS["pulseGen"]), "CAR": CaR board INJ_1 (see SetInjection)
# With the 81104A every charge is checked against its range (attenuator included) before the scan starts: ~10 mV minimum with 20 dB
# Output: <test>/vasic_<V>/vth_<V>.npy (matrix: <test>/nPix<n>/vasic_<V>/vth_<V>.npy)
# The thresholds are restored at the end
# Analysis (2D maps per bit, 50% threshold vs v_asic with a linear fit per bit, matrix gain and offset maps):
# CMSPIX28_DAQ/lab_analysis/PulseDelayScan.py (run through launchAnalysis.py)
#-----------------------------------------------------------------------

def SCurve2D(
        nPix = 1,
        progPixel = True,
        vasic_min = 0.020,
        vasic_max = 0.400,
        vasic_step = 0.020,
        vasicList = None,
        vth_min = 0.000,
        vth_max = 0.300,
        vth_step = 0.005,
        vthNames = ["vth0", "vth1", "vth2"],
        injSource = "PG",
        pulseGen = None, # key of PULSEGEN in A0, None = bench default FNAL_SETTINGS["pulseGen"]
        scan_load_delay = '5',
        startBxclkState = '0',
        bxclk_delay = '10',
        bxclk_period = '28',
        injection_delay = '3', # TB3 default (81104A, inverted polarity), TB2 uses '7'
        scanLoopBackBit = '0',
        test_sample = '0F',
        scanLoadPhase = '26',
        test_delay = '14',
        tsleep_vasic = 250e-3, # wait after each pulse amplitude change
        tsleep_vth = 10e-3, # wait after each threshold change (same as PreProgSCurveBurst_StaticPulse)
        nsample = 1365,
        nIter = 1,
        dataDir = FNAL_SETTINGS["storageDirectory"],
        dateTime = None, # set by SCurve2DMatrix so all pixels share one test folder
        testType = "SCurve2D",
):

    if nsample>1365:
        print("You asked for more samples per iteration that the firmware can achieve. Max allowed is nsample = 1365. Please increase nIter instead and rerun.")
        return
    if not CheckInjSource(injSource):
        return
    if injSource == "PG":
        pulseGen = pulseGenName(pulseGen)

    # injected charges and thresholds: exact steps from the minimum, last point is the largest one <= maximum
    if vasicList is None:
        n_step = int(np.floor((vasic_max - vasic_min)/vasic_step + 1e-6))+1
        vasicList = vasic_min + vasic_step*np.arange(n_step)
    vasicList = sorted(round(float(v), 4) for v in vasicList)

    # check every charge against the pulse generator range before programming or saving anything
    # (81104A + attenuator: ~10 mV minimum and ~1 V maximum at the chip with 20 dB, see A81104A_SETTINGS)
    if injSource == "PG" and pulseGen == "A81104A":
        bad = []
        for v in vasicList:
            try:
                _a81104a_hlev(2*v)
            except ValueError as e:
                bad.append((v, str(e)))
        if bad:
            print(f"SCurve2D not started: {len(bad)} of {len(vasicList)} charges are outside the 81104A range "
                  f"({', '.join(f'{1000*v:.1f}' for v, _ in bad)} mV).")
            print(bad[0][1])
            return
    if len(vasicList) == 0 or min(vasicList) <= 0:
        print("SCurve2D not started: the injected charges must be > 0 V.")
        return
    n_step = int(np.floor((vth_max - vth_min)/vth_step + 1e-6))+1
    vthList = [round(v, 4) for v in vth_min + vth_step*np.arange(n_step)]

    # rough time estimate: threshold wait + burst (100us per sample) + ~50 ms readout per point
    tTotal = len(vasicList)*len(vthList)*(tsleep_vth + 100e-6*nsample*nIter + 0.05) + len(vasicList)*tsleep_vasic
    print(f"SCurve2D pixel {nPix}: {len(vasicList)} charges x {len(vthList)} thresholds, ~{tTotal/60:.1f} min")

    # program single pixel
    if progPixel:
        ProgPixelsOnly(configclk_period='64', cfg_test_delay='5', cfg_test_sample='20',cfg_test_gate_config_clk ='1', pixelList = [nPix], pixelValue=[1])

    DelayScanStatic(nPix, nsample, scan_load_delay, startBxclkState, bxclk_delay, bxclk_period, scanLoadPhase)

    # 400MHz is the FPGA clock
    bxclk_period_inMhz = 400/int(bxclk_period, 16)
    injection_delay_in_ns = int(injection_delay,16)*2.5
    bxclk_delay_in_ns = int(bxclk_delay,16)*2.5

    # configure chip info
    chipInfo = f"ChipVersion{FNAL_SETTINGS['chipVersion']}_ChipID{FNAL_SETTINGS['chipID']}_SuperPix{2 if V_LEVEL['SUPERPIX'] == 0.9 else 1}"
    # configure test info
    testInfo = (dateTime if dateTime else datetime.now().strftime("%Y.%m.%d_%H.%M.%S")) + f"_{testType}"
    testInfo += f"_vasicMin{min(vasicList):.3f}_vasicMax{max(vasicList):.3f}_nVasic{len(vasicList)}_vthMin{vth_min:.3f}_vthMax{vth_max:.3f}_vthStep{vth_step:.4f}_nSample{nsample*nIter}_vdda{V_LEVEL['vdda']:.3f}_BXCLKf{bxclk_period_inMhz:.2f}_BxCLKDly{bxclk_delay_in_ns:.2f}_injDly{injection_delay_in_ns:.2f}_Ibias{V_LEVEL['Ibias']:.3f}"
    if testType == "SCurve2DMatrix":
        pixelInfo = f"nPix{nPix}"
    else:
        testInfo += f"_nPix{nPix}"
        pixelInfo = ""
    if injSource == "CAR":
        testInfo += "_injSrcCAR"

    # output directory
    outDir = os.path.join(dataDir, chipInfo, testInfo, pixelInfo)
    print(f"Saving results to {outDir}")
    os.makedirs(outDir, exist_ok=True)
    os.chmod(outDir, mode=0o777)

    # remember starting thresholds to restore at the end
    vthStart = {name : V_LEVEL[name] for name in vthNames}

    try:
        DelayScanSettings(outDir, bxclk_period=bxclk_period, bxclk_delay=bxclk_delay, scanLoadPhase=scanLoadPhase, scan_load_delay=scan_load_delay,
                          injection_delay=injection_delay, test_delay=test_delay, test_sample=test_sample, injSource=injSource,
                          pulseGen=pulseGen if injSource == "PG" else None, vasicList=vasicList, nPix=nPix, vthNames=vthNames)

        # loop over the injected charges, sweep the threshold at each charge
        for iA, v_asic in enumerate(tqdm.tqdm(vasicList, desc="Charge Step")):

            # set the injected amplitude once per charge
            # The Pulse generator voltage is divided by 2 at the ASIC input vin_test due to the 50ohm divider
            if injSource == "PG":
                PULSEGEN[pulseGen]["set_hlev"](v_asic*2)
            else:
                SetInjection(v_asic, injSource)
            time.sleep(tsleep_vasic)

            vasicDir = os.path.join(outDir, f"vasic_{v_asic:.4f}")
            os.makedirs(vasicDir, exist_ok=True)

            hitAny = []
            for vth in tqdm.tqdm(vthList, desc="Threshold Step", leave=False):
                for name in vthNames:
                    V_PORT[name].set_voltage(vth)
                    V_LEVEL[name] = vth
                time.sleep(tsleep_vth) # let the bias settle

                # read back what the board actually set, once for every threshold (first charge only, it is the same afterwards)
                if iA == 0:
                    for name in vthNames:
                        v_rd = V_PORT[name].get_voltage()
                        if abs(v_rd - vth) > vth_step/2:
                            tqdm.tqdm.write(f"  WARNING: {name} set {vth:.4f} V, read back {v_rd:.4f} V (more than half a step off)")

                save_data = DelayScanBurst(injection_delay, nsample, nIter, scanLoopBackBit, test_sample, test_delay)
                np.save(os.path.join(vasicDir, f"vth_{vth:.4f}.npy"), save_data)
                hitAny.append(100*np.any(save_data, axis=1).mean())

            # quick look at the bench, full analysis is in lab_analysis/PulseDelayScan.py
            above = [v for v, h in zip(vthList, hitAny) if h >= 50]
            tqdm.tqdm.write(f"v_asic {1000*v_asic:.1f} mV: " + (f"highest threshold with >= 50% (any bit) = {1000*max(above):.1f} mV" if above else "no threshold with >= 50%"))

    finally:
        # put the thresholds and the injection back
        for name, v in vthStart.items():
            V_PORT[name].set_voltage(v)
            V_LEVEL[name] = v
        RestoreInjection(injSource)

    return outDir


#-----------------------------------------------------------------------
# SCurve2DMatrix function
#-----------------------------------------------------------------------
# Runs SCurve2D for every pixel in pixelList, like ScurveDelaySweepMatrix
# Each pixel is programmed alone; all pixels are stored in the same test folder: <test>/nPix<n>/vasic_<V>/vth_<V>.npy
# A full sweep is long: the time per pixel is printed before starting; use pixelList to run a subset
#-----------------------------------------------------------------------

def SCurve2DMatrix(
        pixelList = None, # None = all 256 pixels
        dataDir = FNAL_SETTINGS["storageDirectory"],
        **kwargs, # any other SCurve2D setting (vasic_min, vasicList, vth_min, injSource, injection_delay, ...)
):

    if pixelList is None:
        pixelList = list(range(256))
    print(f"SCurve2DMatrix: {len(pixelList)} pixels")

    # same timestamp for every pixel so they end up in the same folder
    now = datetime.now().strftime("%Y.%m.%d_%H.%M.%S")

    outDir = None
    for iP, nPix in enumerate(pixelList):
        print(f"Pixel {nPix} ({iP+1}/{len(pixelList)})")
        pixDir = SCurve2D(
            nPix = nPix,
            progPixel = True,
            dataDir = dataDir,
            dateTime = now,
            testType = "SCurve2DMatrix",
            **kwargs
        )
        if pixDir is None:
            print("SCurve2D did not run, stopping the matrix scan.")
            break
        outDir = os.path.dirname(os.path.normpath(pixDir))

    return outDir
