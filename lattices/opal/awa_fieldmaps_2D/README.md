# 2D Field Maps

2D electromagnetic field maps used in the AWA OPAL model, generated with SUPERFISH (RF cavities) and POISSON (solenoids).

## Solenoids

On-axis fields with excitation currents and corresponding peak values (absolute value in Gauss):

![Solenoid summary](./awaSolSummary.png)

| File | Element | Code |
|------|---------|------|
| `GUNSOL_B550A.T7` | Bucking solenoid | POISSON |
| `GUNSOL_F550A.T7` | Focusing solenoid | POISSON |
| `GUNSOL_M440A.T7` | Matching solenoid (current model, KR tech design) | POISSON |
| `GUNSOL_M440A_until2025.T7` | Matching solenoid (pre-2025) | POISSON |
| `GUNSOL_BF550A.T7` | Bucking + focusing, opposite current | POISSON |
| `LINSOL_500A.T7` | Standard linac solenoid | POISSON |
| `LINSOL_LB_500A.T7` | Large-bore linac solenoid | POISSON |

## RF Cavities

| File | Element | Code |
|------|---------|------|
| `driveGun.T7` | RF gun | SUPERFISH |
| `driveLinac2D.T7` | 7-cell linac | SUPERFISH |
