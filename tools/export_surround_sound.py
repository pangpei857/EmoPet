"""Export the authorized Surround Sound checkpoint for local desktop inference."""
import argparse
import importlib.util
import json
from pathlib import Path
import tempfile

import numpy as np
import onnx
import onnxruntime as ort
from safetensors.torch import load_file
import torch

ROOT = Path(__file__).resolve().parents[1]


def export(source, checkpoint, output):
    spec = importlib.util.spec_from_file_location('surround_model', source / 'sed' / 'model.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    labels = json.loads((checkpoint / 'config.json').read_text(encoding='utf-8'))['classes']
    index = labels.index('sigh')
    model = module.SED(len(labels)).eval()
    model.load_state_dict(load_file(str(checkpoint / 'model.safetensors')))
    mel = module.LogMel().eval()
    overrides_file = checkpoint / 'threshold_overrides.json'
    overrides = json.loads(overrides_file.read_text()) if overrides_file.exists() else {}
    thresholds = {}
    for profile, filename in [('balanced', 'thresholds.json'), ('sensitive', 'thresholds_sensitive.json')]:
        values = json.loads((checkpoint / filename).read_text())
        thresholds[profile] = float(overrides.get(profile, {}).get('sigh', values['sigh']))

    class SighDetector(torch.nn.Module):
        def __init__(self):
            super().__init__()
            self.network = model
            self.mel_scale = mel.m.mel_scale

        def forward(self, power):
            features = 10 * torch.log10(self.mel_scale(power) + 1e-9)
            norm = ((features + 60) / 20).clamp(-1, 3)
            front = self.network.front(norm.unsqueeze(1))
            batch, channels, freq_bins, time_steps = front.shape
            hidden = self.network.proj(
                front.permute(0, 3, 1, 2).reshape(batch, time_steps, channels * freq_bins)
            ) + self.network.pe[:time_steps]
            encoded = self.network.enc(hidden)
            logits = self.network.head(encoded)
            return logits[0, :, index].sigmoid(), encoded[0]

    import sys
    sys.path.insert(0, str(ROOT))
    from study_pet.surround_sound import power_spectrum

    detector = SighDetector().eval()
    torch.set_num_threads(2)
    torch.backends.mha.set_fastpath_enabled(False)
    wave = np.random.default_rng(47).normal(0, .04, 128000).astype(np.float32)
    spectrum = power_spectrum(wave)
    with torch.no_grad():
        mel_feat = mel(torch.from_numpy(wave[None]))
        front = model.front(mel_feat.unsqueeze(1))
        batch, channels, freq_bins, time_steps = front.shape
        hidden = model.proj(
            front.permute(0, 3, 1, 2).reshape(batch, time_steps, channels * freq_bins)
        ) + model.pe[:time_steps]
        expected_emb = model.enc(hidden)[0].numpy()
        expected = model.head(model.enc(hidden))[0, :, index].sigmoid().numpy()
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        staged = Path(temp) / 'surround-sigh.onnx'
        torch.onnx.export(detector, (torch.from_numpy(spectrum),), str(staged),
                          input_names=['power'], output_names=['sigh', 'embedding'], opset_version=17,
                          dynamo=False)
        graph = onnx.load(str(staged))
        onnx.helper.set_model_props(graph, {f'sigh_{key}': str(value) for key, value in thresholds.items()})
        onnx.save(graph, str(staged))
        session = ort.InferenceSession(str(staged), providers=['CPUExecutionProvider'])
        actual, actual_emb = session.run(['sigh', 'embedding'], {'power': spectrum})
        np.testing.assert_allclose(actual, expected, rtol=2e-4, atol=2e-5)
        np.testing.assert_allclose(actual_emb, expected_emb, rtol=2e-4, atol=2e-5)
        del session
        staged.replace(output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path, help='Official surround-sound source directory')
    parser.add_argument('checkpoint', type=Path, help='Authorized Hugging Face checkpoint directory')
    parser.add_argument('--output', type=Path, default=ROOT / 'assets/models/surround-sigh.onnx')
    args = parser.parse_args()
    export(args.source, args.checkpoint, args.output)
