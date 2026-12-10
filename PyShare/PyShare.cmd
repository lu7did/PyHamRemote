
@Rem *-------------------------------------------------------------------------------------------
@Rem * PyShare
@Rem * Takes CAT streams from up to 3 different sources mapped as virtual COM ports and 
@Rem * manages the consolidation into a single real COM port connected with the
@Rem * transceiver.
@Rem * This is optimized for a Yaesu FT-2000 rig but can be tweaked to other rigs
@Rem * as long at they carry a dual VFO setup (single VFO setups doesn´t really serves
@Rem * any useful purpose)
@Rem 
@Rem Setup
@Rem       Define two virtual COM port pairs      COM8--CNC8 and COM9--CNC9
@Rem       Define a OmniRig rig with transposed status commands define it as FT2000BX
@Rem                 FA; by FB;
@Rem                 IF; by OI;
@Rem       Connect one CAT source (i.e. CW-Skimmer) to COM8 (FT2000) and the other to COM9 (FT2000BX)
@Rem       Call the Splitter before you bring the user programs
@Rem       Define the other end of the virtual port COM8 to --inA and the other to --inB
@Rem       Define --out as the physical COM port where the transceiver really is
@Rem       Add --verbose to a detailed (debug grade) telemetry
@Rem       Add --quiet to reduce the detail of the telemetry
@Rem       Add --queue nn if the messages trend to get piled up (default is 10)
@Rem       Voila! (Enjoy)
@Rem
@Rem Copyright Dr. Pedro E. Colla (LU7DZ) 2026
@Rem Creative Commons BY-AS 4.0
@Rem *------------------------------------------------------------------------------------------------
@Set CAT=COM3
@Set INA=\\.\CNC8
@Set INB=\\.\CNC9
@Set INC=\\.\CNCB1
@Set BIN=115200
@Set BOUT=38400
@Echo "Starting Share Bridge" 
python PyShare.py --inA %INA% --inB %INB% --inC %INC% --out %CAT% --bA %BIN% --bB %BIN% --bC 38400 --quiet --bOut %BOUT%

@Rem python PySplit.py --inA CNC8 --inB CNC9 --out COM3 --bIn 115200 --bOut 38400
@Rem python PySplit.py --inA \\.\CNC8 --inB \\.\CNC9 --out COM3 --bIn 115200 --bOut 38400 --verbose
