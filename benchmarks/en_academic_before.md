# Visual Defect Inspection via Lightweight Feature Attention

In today's industrial inspection landscape, automated surface defect recognition plays a pivotal role in manufacturing quality control. Notably, our experiments on 4,800 steel-strip samples demonstrate that the proposed `ResNet-50` variant achieves a 92.6% `F1-score`, surpassing the uncalibrated `baseline` by 3.4 percentage points while running at 41 FPS (`p < 0.003`).

Importantly, the structured `ablation` study sheds light on why multi-scale channel weighting suppresses specular reflections, thereby highlighting the significant potential of compact attention blocks. Furthermore, these findings offer valuable insights into the broader landscape of real-time edge vision systems, serving as a stark reminder that architectural simplicity often outperforms oversized backbones, thereby reflecting the continued relevance of lightweight feature calibration.
