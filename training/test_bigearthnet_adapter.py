from pathlib import Path

from backend.adaptation import predict


checkpoint = Path("models/checkpoints/bigearthnet_adapter.npz")
sample = Path("data/processed/bigearthnet_adapter/crop_r2_c0.png")
result = predict(sample, checkpoint)
print(result)