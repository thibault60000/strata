---
description: Verify the active model (alerts + iso, exploded, and section captures)
argument-hint: (optional) specific areas to inspect
---
Verify the currently active model in STRATA. $ARGUMENTS

1. Run `.venv/Scripts/python -m engine.pilote etat` and review all alerts, dimensions, and errors.
2. Capture and visually inspect:
   - `.venv/Scripts/python -m engine.pilote capture --vue iso --eclate 0 --coupe non --nom verif_iso`
   - `.venv/Scripts/python -m engine.pilote capture --vue iso --eclate 1 --coupe non --nom verif_eclate`
   - `.venv/Scripts/python -m engine.pilote capture --vue face --eclate 0 --coupe y --pos 0.5 --nom verif_coupe`
3. Check collisions, fit clearances, wall thickness (>= 1.2 mm), overhangs (> 45 deg), build plate fit, and print orientation.
4. Fix any issues in the model and repeat until zero errors remain.
5. Reset view: `.venv/Scripts/python -m engine.pilote vue --vue iso --eclate 0 --coupe non`.
