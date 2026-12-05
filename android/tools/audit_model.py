"""Inspect artifacts and create a deterministic checkpoint reference; never retrain."""
from pathlib import Path
import hashlib
import json
import sys

root = Path(__file__).resolve().parents[1]
import numpy as np
import torch
import timm
sys.path.insert(0, str(root / 'tools/vendor'))
import tflite

checkpoint = root / 'final_b0_kd_student_final.pth'
model_file = root.parents[1] / 'run/student_fp32.tflite'
data = model_file.read_bytes()
fb = tflite.Model.GetRootAsModel(data, 0)
graph = fb.Subgraphs(0)
def tensor(i):
    t = graph.Tensors(i)
    return {'index': int(i), 'name': t.Name().decode(), 'shape': [int(t.Shape(j)) for j in range(t.ShapeLength())], 'type': int(t.Type())}
inputs = [tensor(graph.Inputs(i)) for i in range(graph.InputsLength())]
outputs = [tensor(graph.Outputs(i)) for i in range(graph.OutputsLength())]
sd = torch.load(checkpoint, map_location='cpu', weights_only=True)
model = timm.create_model('efficientnet_b0', pretrained=False, num_classes=31)
model.load_state_dict(sd, strict=True)
model.eval()
# Already-normalized constant fixture, no image data or patient information.
x = torch.zeros((1, 3, 224, 224))
with torch.no_grad():
    reference = model(x).numpy()[0].tolist()
    yy, xx = np.mgrid[:224, :224]
    rgb = np.stack([xx % 256, yy % 256, (xx + yy) % 256], axis=-1).astype(np.float32) / 255
    normalized = (rgb - np.array([.485, .456, .406], dtype=np.float32)) / np.array([.229, .224, .225], dtype=np.float32)
    pattern = torch.from_numpy(normalized.transpose(2, 0, 1).copy()).unsqueeze(0)
    rgb_reference = model(pattern).numpy()[0].tolist()
report = {
    'checkpoint_sha256': hashlib.sha256(checkpoint.read_bytes()).hexdigest(),
    'tflite_sha256': hashlib.sha256(data).hexdigest(),
    'inputs': inputs, 'outputs': outputs,
    'fixture': 'normalized-zero-nchw-1x3x224x224',
    'reference_logits': reference,
    'reference_rgb_logits': rgb_reference,
    'validated_for_user_predictions': False,
    'limitations': ['Fixture parity must be checked on device', 'Quality/energy/calibration thresholds not validated', 'Resize/preprocessing parity on real images still required'],
}
out = root / 'app/src/main/assets'
out.mkdir(parents=True, exist_ok=True)
(out / 'model_audit.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
(out / 'student_fp32.tflite').write_bytes(data)
print(json.dumps({k:v for k,v in report.items() if k != 'reference_logits'}, indent=2))
