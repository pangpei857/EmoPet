"""Export the official SemiUHPE ResNet50 checkpoint to a standalone ONNX file.

Run in a separate environment with torch, torchvision and onnx installed.
The desktop app only needs the exported ONNX model and ONNX Runtime.
"""
import argparse
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('checkpoint', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()

    import torch
    from torch import nn
    from torchvision.models import resnet50

    model = resnet50(weights=None)
    model.fc = nn.Sequential(
        nn.Dropout(.2), nn.Linear(2048, 512), nn.BatchNorm1d(512),
        nn.ReLU6(inplace=True), nn.Linear(512, 128), nn.BatchNorm1d(128),
        nn.ReLU6(inplace=True), nn.Linear(128, 9),
    )
    # This is the official published checkpoint, downloaded explicitly by the
    # developer. PyTorch checkpoint loading can execute pickled objects.
    checkpoint = torch.load(args.checkpoint, map_location='cpu', weights_only=False)
    model.load_state_dict(checkpoint['model_state_dict'], strict=True)
    model.eval()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with torch.no_grad():
        torch.onnx.export(model, torch.zeros(1, 3, 224, 224), args.output,
                          input_names=['image'], output_names=['fisher'],
                          opset_version=17, dynamo=False)
    print(f'Exported {args.output} ({args.output.stat().st_size} bytes)')


if __name__ == '__main__':
    main()
