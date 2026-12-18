NeuralCompact retraining tests

These are synthetic variations of the project data for software testing only.
Open http://127.0.0.1:3000/fizi and choose Attach CSV / TXT.
Send one device per message. For MTJ, select 06a and 06b together.
Suggested prompt: Retrain this notebook and show the new benchmark scores.
Compare results at http://127.0.0.1:3000/experiments.

01_GAA-FET_modified.csv  (2057 rows)
Ids multiplied by 1.05.

02_CMOS_45nm_modified.csv  (438 rows)
Ids multiplied by 0.96 and Cgg by 1.03.

03_TFT_modified.csv  (2940 rows)
Ids multiplied by 1.06.

04_ReRAM_modified.csv  (615 rows)
Current magnitude increased by up to 6% with increasing absolute voltage.

05_FeRAM_modified.csv  (4010 rows)
Polarization and current multiplied by 1.04.

06a_MTJ_trajectories_modified.csv  (5418 rows)
Magnetization sampled at t / 1.03 on the original time grid, normalized, and resistance recalculated using the notebook model.

06b_MTJ_switching_modified.csv  (9600 rows)
Switching times increased by 3%.

07_GaN_RF_modified.csv  (94720 rows)
I/Q output gain reduced with input power by up to 5%.
