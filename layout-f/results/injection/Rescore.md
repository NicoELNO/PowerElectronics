# Recheck the switched injection

The plus and minus decks were regenerated on FW8 `ed334be3f722ee61726b90dc3da6ddff548f092a9327b5b0e92fa017158b31ab`. The two archived time-domain captures came from FW7 `e0b913b8702aaf28708b46cafd2b1cc957a9cafc72af69432cf089e0306b8400`. Each source deck had the fitted 1.5 µF CC14 initialized at 5.05 V. Both executable circuits and their reference models match on the two boards. The compact array contains the actual ±3 mV-per-tone command, drive, J2, latch and precision-servo traces. The DC trim is held fixed for the fast return.

From the extracted release directory, use PowerShell to score a scratch copy. The script validates both deck identities, reference libraries, latch and stop time before taking the signed half-difference.

```powershell
$resultCopy = Join-Path (Split-Path (Get-Location) -Parent) 'Group15_injection_rescore'
Copy-Item -Recurse -LiteralPath 'results/injection' -Destination $resultCopy
python simulator/verification_FW/optical_nonlinearity/fast_injection.py --score-only --calibration simulator/verification_FW/optical_nonlinearity/RP1_28k7_11n_delayed_UV/selection_result.json --params extraction/qualified_params.json --fast-reference results/control/nominal/native_bode.csv --out $resultCopy
```

The full release replay also runs both board-native polarities in ngspice.
