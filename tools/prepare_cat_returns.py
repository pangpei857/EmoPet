"""Build the short pose transitions from the cat's one-shot clips to idle."""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from prepare_cat_animations import write_asset, write_sheet


ASSETS = Path(__file__).resolve().parents[1] / "assets" / "cat-animations"
FPS = 30
FRAMES = 5


def linear_blend(first, last, frames=FRAMES):
    """Exact premultiplied RGBA cross-fade for pose-locked first/last frames."""
    for frame in range(1, frames + 1):
        t = frame / (frames + 1)
        # Smoothstep easing for buttery micro-transition into idle frame 0.
        s = t * t * (3.0 - 2.0 * t)
        mixed = first * (1.0 - s) + last * s
        yield unpremultiply(mixed)


def read_cells(path, width, height, columns, count, bounds):
    atlas = cv2.imdecode(np.frombuffer(path.read_bytes(), np.uint8), cv2.IMREAD_UNCHANGED)
    if atlas is None or atlas.ndim != 3 or atlas.shape[2] != 4:
        raise ValueError(f"Expected a transparent sprite sheet: {path}")
    left, top, cell_width, cell_height = bounds
    for index in range(count):
        row, column = divmod(index, columns)
        x, y = column * cell_width, row * cell_height
        frame = np.zeros((height, width, 4), np.uint8)
        frame[top:top + cell_height, left:left + cell_width] = atlas[y:y + cell_height, x:x + cell_width]
        yield frame


def premultiply(image):
    pixels = image.astype(np.float32) / 255
    pixels[:, :, :3] *= pixels[:, :, 3:4]
    return pixels


def portrait_features(image):
    small = cv2.resize(image, (84, 90), interpolation=cv2.INTER_AREA)
    small[:, :, 3] *= .65
    return small


def unpremultiply(image):
    image[:, :, :3] /= np.maximum(image[:, :, 3:4], .001)
    return np.uint8(np.clip(np.rint(image * 255), 0, 255))


def luminance(image):
    gray = cv2.cvtColor(image[:, :, :3], cv2.COLOR_BGR2GRAY)
    return np.uint8(np.clip(np.rint(gray * 255), 0, 255))


def silhouette_distance(image):
    mask = (image[:, :, 3] > .5).astype(np.uint8)
    inside = cv2.distanceTransform(mask, cv2.DIST_L2, 5)
    outside = cv2.distanceTransform(1 - mask, cv2.DIST_L2, 5)
    return inside - outside


def guide_transform(standing, idle_eyes, floor):
    (eye_x, eye_y), (foot_x, foot_y) = standing
    target_x, target_y = np.mean(idle_eyes, axis=0)
    span = foot_y - eye_y
    shift = target_x - eye_x
    # The resting head and front paws are almost vertically aligned in idle.
    shear = (target_x - foot_x - shift) / span
    scale = (floor - target_y) / span
    return np.float32([[1, shear, shift - shear * eye_y], [0, scale, target_y - scale * eye_y]])


def interpolate(first, last, guide=None, frames=FRAMES):
    """Warp both premultiplied frames along optical flow before blending."""
    height, width = first.shape[:2]
    border = 144 if guide is not None else 0
    if guide is not None:
        first = cv2.copyMakeBorder(first, border, border, border, border, cv2.BORDER_CONSTANT)
        last = cv2.copyMakeBorder(last, border, border, border, border, cv2.BORDER_CONSTANT)
        guide[:, 2] += border - guide[:, :2].sum(axis=1) * border
        canvas = (first.shape[1], first.shape[0])
        first = cv2.warpAffine(first, guide, canvas)
    gray_a, gray_b = luminance(first), luminance(last)
    decoder = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    forward = decoder.calc(gray_a, gray_b, None)
    backward = decoder.calc(gray_b, gray_a, None)
    edge_a, edge_b = silhouette_distance(first), silhouette_distance(last)
    grid_y, grid_x = np.indices(gray_a.shape, dtype=np.float32)
    grid = np.dstack((grid_x, grid_y))
    for frame in range(1, frames + 1):
        fraction = frame / (frames + 1)
        map_a, map_b = grid - forward * fraction, grid - backward * (1 - fraction)
        part_a = cv2.remap(first, map_a, None, cv2.INTER_LINEAR)
        part_b = cv2.remap(last, map_b, None, cv2.INTER_LINEAR)
        distance_a = cv2.remap(edge_a, map_a, None, cv2.INTER_LINEAR, borderValue=-48)
        distance_b = cv2.remap(edge_b, map_b, None, cv2.INTER_LINEAR, borderValue=-48)
        distance = distance_a * (1 - fraction) + distance_b * fraction
        mixed = part_a * (1 - fraction) + part_b * fraction
        # One moving silhouette keeps the standing and seated poses from showing as two cats.
        opacity = np.minimum(np.clip(.5 + distance / 4, 0, 1), np.maximum(part_a[:, :, 3], part_b[:, :, 3]))
        mixed[:, :, :3] *= (opacity / np.maximum(mixed[:, :, 3], .001))[:, :, None]
        mixed[:, :, 3] = opacity
        if guide is not None:
            identity = np.eye(2, 3, dtype=np.float32)
            pose = guide * (1 - fraction) + identity * fraction
            mixed = cv2.warpAffine(mixed, cv2.invertAffineTransform(pose), canvas)
        yield unpremultiply(mixed[border:border + height, border:border + width])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path, default=ASSETS)
    args = parser.parse_args()
    assets = args.assets
    manifest = json.loads((assets / "clips.json").read_text(encoding="utf-8"))
    width, height, columns = (manifest[k] for k in ("width", "height", "columns"))
    clips = manifest["clips"]
    idle_clip = clips["idle"]
    idle = [
        premultiply(frame) for frame in
        read_cells(assets / "idle.webp", width, height, columns, idle_clip["frames"], idle_clip["bounds"])
    ]
    candidates = [i for i, eyes in enumerate(clips["idle"]["eyes"]) if eyes]
    features = np.stack([portrait_features(idle[i]) for i in candidates])
    results = {}
    for name, clip in clips.items():
        if clip["loop"] or name == "rest_enter":
            continue
        *_, final_image = read_cells(assets / f"{name}.webp", width, height, columns, clip["frames"], clip["bounds"])
        first = premultiply(final_image)
        distances = np.abs(features - portrait_features(first)).mean(axis=(1, 2, 3))
        best_idx = int(np.argmin(distances))
        target = candidates[best_idx]
        min_dist = float(distances[best_idx])
        # When the clip ends on the locked anchor pose (matches idle[0]), prefer frame 0 with clean cross-fade.
        dist_zero = float(np.abs(portrait_features(idle[0]) - portrait_features(first)).mean())
        if dist_zero <= 0.02:
            target = 0
            frames = FRAMES
            bridge = list(linear_blend(first, idle[0], frames))
            mode = f"linear (dist={dist_zero:.4f})"
        else:
            landmarks = clip.get("return_landmarks")
            guide = guide_transform(landmarks, clips["idle"]["eyes"][target], manifest["floor"]) if landmarks else None
            frames = 9 if guide is not None else 7
            bridge = list(interpolate(first, idle[target], guide, frames))
            mode = f"flow (dist={min_dist:.4f})"
        bounds = write_sheet(assets / f"{name}-to-idle.webp", bridge, frames, quality=92)
        results[name] = {"idle_frame": target, "frames": frames, "bounds": bounds}
        print(f"{name} to idle frame {target} [{mode}]")
    metadata = {"fps": FPS, "frames": FRAMES, "clips": results}
    write_asset(assets / "returns.json", (json.dumps(metadata, indent=2) + "\n").encode("utf-8"))


if __name__ == "__main__":
    main()
