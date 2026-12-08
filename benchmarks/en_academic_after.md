# Surface Defect Classification with Channel-Calibrated `ResNet-50`

To suppress specular glare on rolled steel strips, we inserted a two-stage channel calibration block into `ResNet-50`. On our 4,800-image benchmark, the network achieved a 92.6% `F1-score` at 41 FPS, outperforming the `baseline` by 3.4 percentage points (`p < 0.003`).

We ran an `ablation` across both stages. Removing the high-resolution calibration block cut recall on hairline cracks far more than dropping the deeper stage. Because the extra overhead is small, the design fits real-time line-scan cameras under controlled lighting, though heavy oil occlusion remains untested.
