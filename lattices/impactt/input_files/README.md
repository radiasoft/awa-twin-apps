# input files for impact-T

These files were produced with POIRSSON/SUPERFISH; see [repository](https://git.cels.anl.gov/awa/awa-em-field) . 

## list of files
- [ ] 1T1.T7   2D Gun RF field
- [ ] 1T2.T7   2D Linac RF field checked OK
- [ ] 1T3.T7   2D Buc. Sol alone GUNSOL_B550A.T7
- [ ] 1T4.T7   2D Foc. Sol alone GUNSOL_F550A.T7(
- [ ] 1T5.T7   2D Matching solenoid generated on mac GUNSOL_M440A.T7
- [ ] 1T6.T7   2D linac solenoid 500A (checked ok but had mistake in dump length) 
- [ ] 1T7.T7   2D Buc+Foc together and reversed powered (generated on mac GUNSOL_BF550A.T7)
- [ ] 1T26.T7  2D TDC field converted from CST (small issue with jumps but OK)



## know issues
Soelnid after linac L1 sould be updated to be longer; see [input file](https://git.cels.anl.gov/awa/awa-em-field/-/blob/main/solenoids/LSL500.am).


