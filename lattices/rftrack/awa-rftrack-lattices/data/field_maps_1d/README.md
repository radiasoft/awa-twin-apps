## generation of B-field axial 1D maps

For the matching, bucking, and focusing solenoids, "0" corresponds to the cathode location.

#### matching 
```bash
wine ~/Simulations/lanl/automesh.exe 
wine ~/Simulations/lanl/poisson.exe 
wine ~/Simulations/lanl/sf7.exe 
awk -f  GetBzFieldMap_from_OUTSF7.awk < OUTSF7.TXT > sol_focusing_m550A.dat 
``` 
#### bucking 
```bash
wine ~/Simulations/lanl/automesh.exe 
wine ~/Simulations/lanl/poisson.exe 
wine ~/Simulations/lanl/sf7.exe 
awk -f  GetBzFieldMap_from_OUTSF7.awk < OUTSF7.TXT > sol_bucking_p550A.dat
```
#### focusing 
```bash
wine ~/Simulations/lanl/automesh.exe 
wine ~/Simulations/lanl/poisson.exe 
wine ~/Simulations/lanl/sf7.exe 
awk -f  GetBzFieldMap_from_OUTSF7.awk < OUTSF7.TXT > sol_matching_m440A.dat
```

For the linac solenoids, "0" corresponds to the solenoids' centers

#### linac 
```bash
wine ~/Simulations/lanl/automesh.exe 
wine ~/Simulations/lanl/poisson.exe 
wine ~/Simulations/lanl/sf7.exe 
```
set offset to 0.5 in awk line print 0.01*$2-0.0"\t" $4
```bash
awk -f  GetBzFieldMap_from_OUTSF7.awk < OUTSF7.TXT > sol_linac_500A.dat
```

#### linac (large bore only after 1st linac)
```bash
wine ~/Simulations/lanl/automesh.exe 
wine ~/Simulations/lanl/poisson.exe 
wine ~/Simulations/lanl/sf7.exe 
```

set offset to 0.5 in awk file to 
```bash
print 0.01*$2-0.5"\t" $4
```
```bash
awk -f  GetBzFieldMap_from_OUTSF7.awk < OUTSF7.TXT > sol_linacLB_500A.dat
```

---------------------------------
GetBzFieldMap_from_OUTSF7.awk

```awk
{
if ( NF < 9) next;
if ( NF > 9) next;
if ( $1 == "For") next;
if ( $1 == "R") next;
if ( $1 == "Kmax") next;
if ( $1 == "(cm)") next;
if ( $1 == "by") next;
if ( $1 == "community") next;
if ( $1 == "Magnetic") next;
if ( NF == 9 ) {
  if ($1==0) {
      print 0.01*$2-0.0"\t" $4
  }    
  }
}
```
## generation of E-field axial 1D maps

### RF gun 
```bash
wine ~/Simulations/lanl/autofish.exe 
wine ~/Simulations/lanl/sf7.exe 
awk -f GetEzFieldMap_from_OUTSF7.awk OUTSF7.TXT  > rf_gun.dat
```

### Linac
```bash
wine ~/Simulations/lanl/autofish.exe 
wine ~/Simulations/lanl/sf7.exe 
[modified GetEzFieldMap_from_OUTSF7 w/ print $1*0.01- 0.603566770384615 "\t" $3
awk -f GetEzFieldMap_from_OUTSF7.awk OUTSF7.TXT  > linac.dat
```

---------
GetEzFieldMap_from_OUTSF7.awk
```awk
{
if ( $1 =="Solution") next; 
if ( $1 =="Program") next; 
if ( $1 =="Problem") next; 
if ( $1 =="Solution") next; 
if ( $1 =="ITOT") next; 
if ( $1 =="IMAX") next; 
if ( $1 =="T'") next; 
if ( $1 =="T\"") next; 
if ( $1 =="Z(cm)") next; 
if ( $1 =="Automesh") next; 
if ( $1 =="SFO") next; 
if ( $1 =="df/f") next; 
if ( $1 =="Transit-time") next; 
if ( $1 =="Wall") next; 
if ( $1 =="Total") next; 
if ( $1 =="Warning") next;
if ( $1 =="0.0000") next;
if ( $1 =="Beta") next;
#if ( $1*0.01 == 0) next;
if ( NF == 6 ) {
  if ($2 == "0.00000") {
   print $1*0.01- 0.603566770384615 "\t" $3 
  }
}
}
```
