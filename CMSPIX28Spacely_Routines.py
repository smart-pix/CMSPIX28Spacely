'''
Author: Anthony Badea, Benjamin Parpillon
Date: June, 2024
'''

# spacely
from Master_Config import *
import Spacely_Globals as sg
from Spacely_Utils import *

def onstartup():

    # GLOBAL CONFIG VARIABLES
    assume_defaults = False
    
    print("====================================")
    print("=== Starting CMSPIX28 Default Setup ===")

    if not assume_defaults:
        do_setup = input("Press enter to begin or 'n' to skip >")
        if 'n' in do_setup:
            print("Skipping all setup!")
            return

    init_car =  input("Step 2: Initializing CaR Board ('n' to skip)>>>")

    if 'n' in init_car:
        print("Skipped!")
    else:

        #Basic initialization of CaR board
        sg.INSTR["car"].init_car()

        #Init CMOS I/O voltages
        print(">  Setting CMOS In/Out Voltage = 0.9 V",end='')
        if not assume_defaults: 
            set_cmos_voltage = input("('n' to skip)")
        if assume_defaults or not 'n' in set_cmos_voltage:
            sg.INSTR["car"].set_input_cmos_level(0.9)
            sg.INSTR["car"].set_output_cmos_level(0.9)
        print("finished setting CMOS")
       

    init_asic = input("Step 3: Initializing ASIC ('n' to skip)>>>")

    if 'n' in init_asic:
        print("Skipped!")
    else:
        iDVDD = V_PORT["vddd"].get_current()
        iAVDD = V_PORT["vdda"].get_current()
        I_PORT["ISource10uA"].set_current(0.000003) # just to initialize the current readout for the chip
        I_LEVEL["ISource10uA"] = 0.000003

        I_PORT["ThresholdOut"].set_current(0.000001) # just to initialize the current readout for the chip
        I_LEVEL["ThresholdOut"] = 0.000001
        I_PORT["ThresholdDown"].set_current(0.000001) # just to initialize the current readout for the chip
        I_LEVEL["ThresholdDown"] = 0.000001
        I_PORT["ThresholdUp"].set_current(0.000001) # just to initialize the current readout for the chip
        I_LEVEL["ThresholdUp"] = 0.000001

        print(f"DVDD current is {iDVDD}")
        print(f"AVDD current is {iAVDD}")
        print(f"Ibias current is {I_LEVEL['OUTsink']*1000000}uA")
        print("Programming of the ASIC shift register")
        # ROUTINE_IP1_test1() -> converted to ROUTINE_ProgPixelsOnly()
        print("shift register Programmed")
        iDVDD = V_PORT["vddd"].get_current()
        iAVDD = V_PORT["vdda"].get_current()
        print(f"DVDD current is {iDVDD}")
        print(f"AVDD current is {iAVDD}")

# TB3 (Agilent 81104A, inverted polarity): injection_delay defaults are 4 steps (10 ns) earlier than on TB2
# ('5' -> '1', '7' -> '3'), so the delay vs Vth scan lines up with TB2 at base_delay 668 ns. Values above test_delay = 0x14
# fire the trigger one BxCLK period earlier than values <= 0x14 (effective value = inj - 0x28).
#<<Registered w/ Spacely as ROUTINE 0, call as ~r0>>
def ROUTINE_ProgShiftRegRaw(configclk_period='64', cfg_test_delay='5', cfg_test_sample='20',cfg_test_gate_config_clk='1'):
    return ProgShiftRegRaw(configclk_period, cfg_test_delay, cfg_test_sample,cfg_test_gate_config_clk)

#<<Registered w/ Spacely as ROUTINE 1, call as ~r1>>
def ROUTINE_ProgPixelsOnly( configclk_period='64', cfg_test_delay='5', cfg_test_sample='20',cfg_test_gate_config_clk='1',pixelList = [1], pixelValue=[1]):
    return ProgPixelsOnly(configclk_period, cfg_test_delay, cfg_test_sample,cfg_test_gate_config_clk,pixelList, pixelValue) 

#<<Registered w/ Spacely as ROUTINE 2, call as ~r2>>
def ROUTINE_ProgShiftRegs(progDebug=False, verbose=False, configclk_period='64', cfg_test_delay='5', cfg_test_sample='20',cfg_test_gate_config_clk='1', iP=0, timeSleep=0.011):
    return ProgShiftRegs(progDebug, verbose, configclk_period, cfg_test_delay, cfg_test_sample,cfg_test_gate_config_clk, iP, timeSleep)

#<<Registered w/ Spacely as ROUTINE 3, call as ~r3>>
def ROUTINE_ScanChainOneShot(scan_load_delay='5', startBxclkState='0', bxclk_delay='10', bxclk_period='28', injection_delay='1', scanLoopBackBit='0', test_sample='F', test_delay='14', scanLoadPhase ='26'):
    return ScanChainOneShot(scan_load_delay, startBxclkState, bxclk_delay, bxclk_period, injection_delay, scanLoopBackBit, test_sample, test_delay, scanLoadPhase )

#<<Registered w/ Spacely as ROUTINE 4, call as ~r4>>
def ROUTINE_PreProgSCurve(scanLoadPhase = '26', scan_load_delay='5', startBxclkState='0', bxclk_delay='10', bxclk_period='28', injection_delay='1', scanLoopBackBit='0', test_sample='0F', test_delay='14', v_min = 0.1, v_max=0.4, v_step=0.1, nsample=1000, nPix=1, injSource="PG"):
    return PreProgSCurve(scanLoadPhase, scan_load_delay, startBxclkState, bxclk_delay, bxclk_period, injection_delay, scanLoopBackBit, test_sample, test_delay, v_min, v_max, v_step, nsample, nPix, injSource=injSource)

#<<Registered w/ Spacely as ROUTINE 5, call as ~r5>>
def ROUTINE_SCurveMatrix():
    return SCurveMatrix()

#<<Registered w/ Spacely as ROUTINE 6, call as ~r6>>
def ROUTINE_DNN(
        progDebug=False, loopbackBit=0, patternIndexes = [0], verbose=False, 
        injection_delay='10', bxclk_period='28', startBxclkState='0',scan_load_delay='13', 
        cfg_test_delay='5', cfg_test_sample='20', progResetMask='0', configclk_period='64', 
        test_delay='14', test_sample='0F', bxclk_delay='12',configClkGate='0',scanLoadPhase ='26',
        vth0 = 0.08, vth1=0.16, vth2=0.32, readYproj=True, pixel_compout_csv=None, dnn_csv=None
):
        return DNN(progDebug,loopbackBit, patternIndexes, verbose, injection_delay, bxclk_period, startBxclkState, scan_load_delay, cfg_test_delay, cfg_test_sample, progResetMask, configclk_period, test_delay, test_sample, bxclk_delay,configClkGate, scanLoadPhase, vth0=vth0, vth1=vth1, vth2=vth2, readYproj=readYproj, pixel_compout_csv=pixel_compout_csv, dnn_csv=dnn_csv)

#<<Registered w/ Spacely as ROUTINE 7, call as ~r7>>
def ROUTINE_DiscrimTuneScanChain(nEvents=1000, time_sleep = 1, dnn_Pattern=0,  scan_load_delay='13', startBxclkState='0', bxclk_delay='12', bxclk_period='28', injection_delay='10', scanLoopBackBit='0', test_sample='F', test_delay='14', scanLoadPhase ='26'):
    ROUTINE_DNN(patternIndexes=[dnn_Pattern])
    print("Routine_DNN completed, starting ScanChainOneShot loop.")
    for evt_iter in range(nEvents):
        ScanChainOneShot(scan_load_delay, startBxclkState, bxclk_delay, bxclk_period, injection_delay, scanLoopBackBit, test_sample, test_delay, scanLoadPhase )
        print(f'ScanChainOneShot number {evt_iter+1} executed, sleeping 1s.')
        time.sleep(1)


#<<Registered w/ Spacely as ROUTINE 8, call as ~r8>>
def ROUTINE_SettingsScan(
        loopbackBit=0, patternIndexes = [2], verbose=False, vin_test='1D', 
        freq='3f', start_bxclk_state='0', cfg_test_delay='08', cfg_test_sample='08', 
        bxclk_delay='0B', scanload_delay='13'
):
    return SettingsScan(loopbackBit, patternIndexes, verbose, vin_test, freq, start_bxclk_state, cfg_test_delay, cfg_test_sample, bxclk_delay, scanload_delay)

#<<Registered w/ Spacely as ROUTINE 9, call as ~r9>>
def ROUTINE_DNNTraining(asic_training=False):
    return DNNTraining(asic_training = asic_training)

#<<Registered w/ Spacely as ROUTINE 10, call as ~r10>>
def ROUTINE_PulseDelayScan(nPix=1, progPixel=True, v_asic=0.1, delay_min_ns=-50, delay_max_ns=50, delay_step_ns=2, pulseGen=None, base_delay=None, injection_delay='3', bxclk_delay='10', scan_load_delay='5', scanLoadPhase='26', nsample=1365, nIter=1, verify=False, tsleep_delay=0.1, delayMode="PG"):
    return PulseDelayScan(nPix=nPix, progPixel=progPixel, v_asic=v_asic, delay_min_ns=delay_min_ns, delay_max_ns=delay_max_ns, delay_step_ns=delay_step_ns, pulseGen=pulseGen, base_delay=base_delay, injection_delay=injection_delay, bxclk_delay=bxclk_delay, scan_load_delay=scan_load_delay, scanLoadPhase=scanLoadPhase, nsample=nsample, nIter=nIter, verify=verify, tsleep_delay=tsleep_delay, delayMode=delayMode)

#<<Registered w/ Spacely as ROUTINE 11, call as ~r11>>
def ROUTINE_PulseDelayScanSweepVTH(nPix=1, vth_min=0.001, vth_max=0.120, vth_step=0.002, vthNames=["vth0", "vth1", "vth2"], v_asic=0.100, delay_min_ns=-50, delay_max_ns=50, delay_step_ns=1, pulseGen=None, base_delay=None, injection_delay='3', bxclk_delay='10', scan_load_delay='5', scanLoadPhase='26', nsample=1365, nIter=1, verify=False, tsleep_delay=0.010, delayMode="FW"):
    return PulseDelayScanSweepVTH(nPix=nPix, vth_min=vth_min, vth_max=vth_max, vth_step=vth_step, vthNames=vthNames, v_asic=v_asic, delay_min_ns=delay_min_ns, delay_max_ns=delay_max_ns, delay_step_ns=delay_step_ns, pulseGen=pulseGen, base_delay=base_delay, injection_delay=injection_delay, bxclk_delay=bxclk_delay, scan_load_delay=scan_load_delay, scanLoadPhase=scanLoadPhase, nsample=nsample, nIter=nIter, verify=verify, tsleep_delay=tsleep_delay, delayMode=delayMode)

#<<Registered w/ Spacely as ROUTINE 12, call as ~r12>>
def ROUTINE_PulseDelayScanMatrix(pixelList=None, vth_min=0.000, vth_max=0.300, vth_step=0.010, vthNames=["vth0", "vth1", "vth2"], v_asic=0.100, delay_min_ns=-50, delay_max_ns=30, delay_step_ns=2.5, pulseGen=None, base_delay=None, injection_delay='3', bxclk_delay='10', scan_load_delay='5', scanLoadPhase='26', nsample=1365, nIter=1, tsleep_delay=0.010, delayMode="FW"):
    return PulseDelayScanMatrix(pixelList=pixelList, vth_min=vth_min, vth_max=vth_max, vth_step=vth_step, vthNames=vthNames, v_asic=v_asic, delay_min_ns=delay_min_ns, delay_max_ns=delay_max_ns, delay_step_ns=delay_step_ns, pulseGen=pulseGen, base_delay=base_delay, injection_delay=injection_delay, bxclk_delay=bxclk_delay, scan_load_delay=scan_load_delay, scanLoadPhase=scanLoadPhase, nsample=nsample, nIter=nIter, tsleep_delay=tsleep_delay, delayMode=delayMode)

#<<Registered w/ Spacely as ROUTINE 13, call as ~r13>>
def ROUTINE_ScurveDelaySweep(nPix=1, v_asic=0.100, vth_min=0.001, vth_max=0.080, vth_step=0.002, vthNames=["vth0", "vth1", "vth2"], delay_min_ns=-62.5, delay_max_ns=30, delay_step_ns=2.5, pulseGen=None, base_delay=None, injection_delay='3', bxclk_delay='10', scan_load_delay='5', scanLoadPhase='26', nsample=1365, nIter=1, verify=False, tsleep_vth=0.010, tsleep_delay=0.200, delayMode="FW"):
    return ScurveDelaySweep(nPix=nPix, v_asic=v_asic, vth_min=vth_min, vth_max=vth_max, vth_step=vth_step, vthNames=vthNames, delay_min_ns=delay_min_ns, delay_max_ns=delay_max_ns, delay_step_ns=delay_step_ns, pulseGen=pulseGen, base_delay=base_delay, injection_delay=injection_delay, bxclk_delay=bxclk_delay, scan_load_delay=scan_load_delay, scanLoadPhase=scanLoadPhase, nsample=nsample, nIter=nIter, verify=verify, tsleep_vth=tsleep_vth, tsleep_delay=tsleep_delay, delayMode=delayMode)

#<<Registered w/ Spacely as ROUTINE 14, call as ~r14>>
def ROUTINE_ScurveDelaySweepMatrix(pixelList=None, v_asic=0.100, vth_min=0.000, vth_max=0.072, vth_step=0.003, vthNames=["vth0", "vth1", "vth2"], delay_min_ns=-62.5, delay_max_ns=30, delay_step_ns=2.5, pulseGen=None, base_delay=None, injection_delay='3', bxclk_delay='10', scan_load_delay='5', scanLoadPhase='26', nsample=1365, nIter=1, tsleep_vth=0.010, tsleep_delay=0.200, delayMode="FW"):
    return ScurveDelaySweepMatrix(pixelList=pixelList, v_asic=v_asic, vth_min=vth_min, vth_max=vth_max, vth_step=vth_step, vthNames=vthNames, delay_min_ns=delay_min_ns, delay_max_ns=delay_max_ns, delay_step_ns=delay_step_ns, pulseGen=pulseGen, base_delay=base_delay, injection_delay=injection_delay, bxclk_delay=bxclk_delay, scan_load_delay=scan_load_delay, scanLoadPhase=scanLoadPhase, nsample=nsample, nIter=nIter, tsleep_vth=tsleep_vth, tsleep_delay=tsleep_delay, delayMode=delayMode)

#<<Registered w/ Spacely as ROUTINE 15, call as ~r15>>
def ROUTINE_PreProgSCurveBurst_StaticPulse(scan_load_delay='5', startBxclkState='0', bxclk_delay='10', bxclk_period='28', injection_delay='3', scanLoopBackBit='0', test_sample='0F', scanLoadPhase='26', test_delay='14', tsleep=10e-3, v_min=0.001, v_max=0.2, v_step=0.001, nsample=1365, nIter=1, nPix=1, v_asic=0.05, injSource="PG"):
    return PreProgSCurveBurst_StaticPulse(scan_load_delay=scan_load_delay, startBxclkState=startBxclkState, bxclk_delay=bxclk_delay, bxclk_period=bxclk_period, injection_delay=injection_delay, scanLoopBackBit=scanLoopBackBit, test_sample=test_sample, scanLoadPhase=scanLoadPhase, test_delay=test_delay, tsleep=tsleep, v_min=v_min, v_max=v_max, v_step=v_step, nsample=nsample, nIter=nIter, nPix=nPix, v_asic=v_asic, injSource=injSource)

#<<Registered w/ Spacely as ROUTINE 16, call as ~r16>>
def ROUTINE_ScurveDelaySweepISource(nPix=1, isourceList=[1e-6, 2e-6, 3e-6, 4e-6, 5e-6, 6e-6], tsleep_isource=0.5, v_asic=0.100, vth_min=0.001, vth_max=0.080, vth_step=0.002, vthNames=["vth0", "vth1", "vth2"], delay_min_ns=-62.5, delay_max_ns=30, delay_step_ns=2.5, pulseGen=None, base_delay=None, injection_delay='3', bxclk_delay='10', scan_load_delay='5', scanLoadPhase='26', nsample=1365, nIter=1, verify=False, tsleep_vth=0.010, tsleep_delay=0.200, delayMode="FW"):
    return ScurveDelaySweepISource(nPix=nPix, isourceList=isourceList, tsleep_isource=tsleep_isource, v_asic=v_asic, vth_min=vth_min, vth_max=vth_max, vth_step=vth_step, vthNames=vthNames, delay_min_ns=delay_min_ns, delay_max_ns=delay_max_ns, delay_step_ns=delay_step_ns, pulseGen=pulseGen, base_delay=base_delay, injection_delay=injection_delay, bxclk_delay=bxclk_delay, scan_load_delay=scan_load_delay, scanLoadPhase=scanLoadPhase, nsample=nsample, nIter=nIter, verify=verify, tsleep_vth=tsleep_vth, tsleep_delay=tsleep_delay, delayMode=delayMode)

#<<Registered w/ Spacely as ROUTINE 17, call as ~r17>>
def ROUTINE_ScurveDelaySweepAmp(nPix=1, vth=0.030, vthNames=["vth0", "vth1", "vth2"], vasic_min=0.010, vasic_max=0.200, vasic_step=0.005, delay_min_ns=-62.5, delay_max_ns=30, delay_step_ns=2.5, pulseGen=None, base_delay=None, injection_delay='3', bxclk_delay='10', scan_load_delay='5', scanLoadPhase='26', nsample=1365, nIter=1, verify=False, tsleep_amp=0.050, tsleep_delay=0.200, delayMode="FW"):
    return ScurveDelaySweepAmp(nPix=nPix, vth=vth, vthNames=vthNames, vasic_min=vasic_min, vasic_max=vasic_max, vasic_step=vasic_step, delay_min_ns=delay_min_ns, delay_max_ns=delay_max_ns, delay_step_ns=delay_step_ns, pulseGen=pulseGen, base_delay=base_delay, injection_delay=injection_delay, bxclk_delay=bxclk_delay, scan_load_delay=scan_load_delay, scanLoadPhase=scanLoadPhase, nsample=nsample, nIter=nIter, verify=verify, tsleep_amp=tsleep_amp, tsleep_delay=tsleep_delay, delayMode=delayMode)

#<<Registered w/ Spacely as ROUTINE 18, call as ~r18>>
def ROUTINE_ScurveDelaySweepAmpMatrix(pixelList=None, vth=0.030, vthNames=["vth0", "vth1", "vth2"], vasic_min=0.010, vasic_max=0.200, vasic_step=0.005, delay_min_ns=-62.5, delay_max_ns=30, delay_step_ns=2.5, pulseGen=None, base_delay=None, injection_delay='3', bxclk_delay='10', scan_load_delay='5', scanLoadPhase='26', nsample=1365, nIter=1, tsleep_amp=0.050, tsleep_delay=0.200, delayMode="FW"):
    return ScurveDelaySweepAmpMatrix(pixelList=pixelList, vth=vth, vthNames=vthNames, vasic_min=vasic_min, vasic_max=vasic_max, vasic_step=vasic_step, delay_min_ns=delay_min_ns, delay_max_ns=delay_max_ns, delay_step_ns=delay_step_ns, pulseGen=pulseGen, base_delay=base_delay, injection_delay=injection_delay, bxclk_delay=bxclk_delay, scan_load_delay=scan_load_delay, scanLoadPhase=scanLoadPhase, nsample=nsample, nIter=nIter, tsleep_amp=tsleep_amp, tsleep_delay=tsleep_delay, delayMode=delayMode)

#<<Registered w/ Spacely as ROUTINE 19, call as ~r19>>
def ROUTINE_SCurve2D(nPix=1, vasic_min=0.020, vasic_max=0.400, vasic_step=0.020, vasicList=None, vth_min=0.000, vth_max=0.300, vth_step=0.005, vthNames=["vth0", "vth1", "vth2"], injSource="PG", pulseGen=None, injection_delay='3', bxclk_delay='10', scan_load_delay='5', scanLoadPhase='26', nsample=1365, nIter=1, tsleep_vasic=0.250, tsleep_vth=0.010):
    return SCurve2D(nPix=nPix, vasic_min=vasic_min, vasic_max=vasic_max, vasic_step=vasic_step, vasicList=vasicList, vth_min=vth_min, vth_max=vth_max, vth_step=vth_step, vthNames=vthNames, injSource=injSource, pulseGen=pulseGen, injection_delay=injection_delay, bxclk_delay=bxclk_delay, scan_load_delay=scan_load_delay, scanLoadPhase=scanLoadPhase, nsample=nsample, nIter=nIter, tsleep_vasic=tsleep_vasic, tsleep_vth=tsleep_vth)

#<<Registered w/ Spacely as ROUTINE 20, call as ~r20>>
def ROUTINE_SCurve2DMatrix(pixelList=None, vasic_min=0.020, vasic_max=0.400, vasic_step=0.020, vasicList=None, vth_min=0.000, vth_max=0.300, vth_step=0.005, vthNames=["vth0", "vth1", "vth2"], injSource="PG", pulseGen=None, injection_delay='3', bxclk_delay='10', scan_load_delay='5', scanLoadPhase='26', nsample=1365, nIter=1, tsleep_vasic=0.250, tsleep_vth=0.010):
    return SCurve2DMatrix(pixelList=pixelList, vasic_min=vasic_min, vasic_max=vasic_max, vasic_step=vasic_step, vasicList=vasicList, vth_min=vth_min, vth_max=vth_max, vth_step=vth_step, vthNames=vthNames, injSource=injSource, pulseGen=pulseGen, injection_delay=injection_delay, bxclk_delay=bxclk_delay, scan_load_delay=scan_load_delay, scanLoadPhase=scanLoadPhase, nsample=nsample, nIter=nIter, tsleep_vasic=tsleep_vasic, tsleep_vth=tsleep_vth)
