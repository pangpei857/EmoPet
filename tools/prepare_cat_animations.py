"""Turn the numbered cat videos into aligned RGBA sprite sheets."""
import argparse
from dataclasses import dataclass
import json
from pathlib import Path

import cv2
import numpy as np


ROOT = Path(__file__).resolve().parents[1]
VIEW_WIDTH, VIEW_HEIGHT = 392, 420
WIDTH, HEIGHT = 532, 518
FPS, COLUMNS = 18, 7
FLOOR = HEIGHT - (VIEW_HEIGHT - 394)


@dataclass(frozen=True)
class Clip:
    number: int
    name: str
    start: float
    end: float
    center: int
    floor: int
    scale: float
    white: bool = False
    loop: bool = False
    ground_track: tuple[tuple[float, float], ...] = ()
    center_track: tuple[tuple[float, float], ...] = ()
    return_landmarks: tuple[tuple[float, float], ...] = ()

    def transform(self, progress):
        floor = track_position(self.floor, self.ground_track, progress)
        center = track_position(self.center, self.center_track, progress)
        return np.float32([
            [self.scale, 0, WIDTH / 2 - center * self.scale],
            [0, self.scale, FLOOR - floor * self.scale],
        ])


# Calibrate the apparent head size against idle's eye spacing where both eyes are visible.
# The side-on tail and curled sleep clips already match the cat's scale in those poses.
CLIPS = (
    Clip(1, "idle", .33, 3.38, 637, 688, .54, loop=True),
    Clip(2, "pet", .75, 4.38, 650, 698, .54),
    Clip(3, "poke", 2.05, 4.68, 488, 900, .41, white=True),
    Clip(4, "tail", 3.36, 4.98, 495, 884, .41, white=True),
    Clip(5, "care", .48, 4.20, 650, 700, .55),
    Clip(6, "remind", .35, 4.30, 660, 674, .58),
    Clip(7, "encourage", .65, 4.22, 673, 696, .70,
         center_track=((0.0, 673), (.58, 673), (1.0, 620)),
         return_landmarks=((560, 402), (589, 696))),
    Clip(8, "rest", .08, 4.84, 639, 646, .46, loop=True),
    Clip(9, "walk", .28, 4.10, 485, 680, .63,
         ground_track=((0.0, 652), (.20, 653), (.32, 667), (.52, 672), (.78, 676), (1.0, 680)),
         return_landmarks=((750, 275), (725, 680))),
    Clip(10, "stretch", 1.31, 3.78, 660, 712, .63,
         ground_track=((0.0, 712), (.49, 710), (.64, 678), (.80, 674), (.95, 654), (1.0, 654)),
         return_landmarks=((533, 245), (524, 654))),
    Clip(11, "groom", .12, 4.73, 658, 690, .52),
)


def track_position(default, track, progress):
    if not track:
        return default
    times, positions = zip(*track)
    return float(np.interp(progress, times, positions))


def main_component(mask):
    _, labels, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    if len(stats) < 2:
        raise ValueError("Unable to isolate a cat in this frame")
    label = 1 + np.argmax(stats[1:, cv2.CC_STAT_AREA])
    return (labels == label).astype(np.uint8)


def key_green(frame):
    pixels = frame.astype(np.int16)
    blue, green, red = cv2.split(pixels)
    neutral = np.maximum(red, blue)
    excess = green - neutral
    corner_patches = (excess[:20, :20], excess[:20, -20:], excess[-20:, :20], excess[-20:, -20:])
    threshold = min(np.median(patch) for patch in corner_patches) * .88
    if threshold < 42:
        raise ValueError("Expected a green background")
    body = main_component((excess < threshold * .65).astype(np.uint8))
    envelope = cv2.dilate(body, np.ones((9, 9), np.uint8))
    alpha = (np.clip((threshold - excess) / (threshold - 10), 0, 1) * envelope).astype(np.float32)
    corners = np.concatenate([part.reshape(-1, 3) for part in
                              (frame[:20, :20], frame[:20, -20:], frame[-20:, :20], frame[-20:, -20:])])
    backdrop = np.median(corners, axis=0).astype(np.float32)
    # Recover the fur color from the semi-transparent transition, then remove green spill.
    foreground = (frame - backdrop * (1 - alpha[:, :, None])) / np.maximum(alpha[:, :, None], .08)
    warm_limit = .72 * foreground[:, :, 2] + .28 * foreground[:, :, 0] + 3
    spill = np.maximum(foreground[:, :, 1] - warm_limit, 0)
    foreground[:, :, 1] -= spill
    foreground[:, :, 2] += .25 * spill
    frame[:] = np.clip(foreground, 0, 255).astype(np.uint8)
    return alpha


def key_white(frame):
    contrast = 251 - frame.min(axis=2).astype(np.int16)
    body = main_component((contrast >= 15).astype(np.uint8))
    contours, _ = cv2.findContours(body, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(body, contours, -1, 1, cv2.FILLED)
    weight = cv2.GaussianBlur(body.astype(np.float32), (7, 7), .9)
    outer_fur = np.clip((contrast - 5) / 22, 0, 1)
    return np.where(body, weight, weight * outer_fur).astype(np.float32)


def normalized_frame(frame, alpha, transform):
    # Interpolate premultiplied colors so discarded background cannot bleed into the fur.
    packed = np.dstack((frame.astype(np.float32) * alpha[:, :, None], alpha * 255))
    packed = cv2.warpAffine(packed, transform, (WIDTH, HEIGHT))
    divisor = np.maximum(packed[:, :, 3:4] / 255, .001)
    packed[:, :, :3] /= divisor
    return np.clip(np.rint(packed), 0, 255).astype(np.uint8)


class IdleEyes:
    """Locate open eyes near the known landmarks in the supplied seated clip."""

    CENTERS = ((568, 219), (647, 216))
    HALF_WIDTH, HALF_HEIGHT = 18, 16

    def __init__(self, first_frame):
        gray = cv2.cvtColor(first_frame, cv2.COLOR_BGR2GRAY)
        self.templates = tuple(
            gray[y - self.HALF_HEIGHT:y + self.HALF_HEIGHT, x - self.HALF_WIDTH:x + self.HALF_WIDTH].copy()
            for x, y in self.CENTERS
        )

    def locate(self, frame, transform):
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        locations = []
        for (x, y), template in zip(self.CENTERS, self.templates):
            left, top = x - 38, y - 39
            search = gray[top:y + 39, left:x + 38]
            scores = cv2.matchTemplate(search, template, cv2.TM_CCOEFF_NORMED)
            _, strength, _, (dx, dy) = cv2.minMaxLoc(scores)
            if strength < .73:
                return []
            point = transform @ [left + dx + self.HALF_WIDTH, top + dy + self.HALF_HEIGHT, 1]
            locations.append([round(float(value), 1) for value in point])
        return locations


def frames_for(clip, source):
    capture = cv2.VideoCapture(str(source))
    if not capture.isOpened():
        raise ValueError(f"Could not open {source}")
    try:
        fps = capture.get(cv2.CAP_PROP_FPS)
        frame_count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
        first, last = round(clip.start * fps), min(round(clip.end * fps), frame_count - 1)
        if fps <= 0 or first > last:
            raise ValueError(f"No video frames in the requested cut of {source}")
        count = round((last - first) / fps * FPS) + 1
        indexes = [int(i) for i in np.rint(np.linspace(first, last, count))]
        transform = clip.transform(0.0)
        capture.set(cv2.CAP_PROP_POS_FRAMES, first)
        eyes = None
        index = first
        for i, wanted in enumerate(indexes):
            if clip.ground_track or clip.center_track:
                transform = clip.transform(i / max(1, count - 1))
            if wanted >= index:
                while index < wanted:
                    capture.grab()
                    index += 1
                ok, decoded = capture.read()
                if not ok:
                    raise ValueError(f"Could not decode frame {wanted} of {source}")
                index += 1
            frame = decoded.copy()
            gaze = []
            if clip.name == "idle":
                if eyes is None:
                    eyes = IdleEyes(frame)
                gaze = eyes.locate(frame, transform)
            alpha = key_white(frame) if clip.white else key_green(frame)
            yield normalized_frame(frame, alpha, transform), gaze
    finally:
        capture.release()


def write_asset(path, data):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_bytes(data)
    temporary.replace(path)


def write_sheet(target, frames, columns, quality):
    # Keep the wider drawing area without decoding its empty margins into the atlas.
    image_height, image_width = frames[0].shape[:2]
    content = np.zeros((image_height, image_width), dtype=bool)
    for frame in frames:
        content |= frame[:, :, 3] > 0
    ys, xs = np.nonzero(content)
    if not len(xs):
        raise ValueError(f"No visible frames for {target}")
    left, top = max(0, int(xs.min()) - 1), max(0, int(ys.min()) - 1)
    right, bottom = min(image_width, int(xs.max()) + 2), min(image_height, int(ys.max()) + 2)
    cell_width, cell_height = right - left, bottom - top
    rows = (len(frames) + columns - 1) // columns
    atlas = np.zeros((rows * cell_height, columns * cell_width, 4), np.uint8)
    for i, frame in enumerate(frames):
        row, col = divmod(i, columns)
        x, y = col * cell_width, row * cell_height
        atlas[y:y + cell_height, x:x + cell_width] = frame[top:bottom, left:right]
    ok, data = cv2.imencode(".webp", atlas, [cv2.IMWRITE_WEBP_QUALITY, quality])
    if not ok:
        raise RuntimeError(f"Could not encode {target}")
    write_asset(target, data.tobytes())
    return [left, top, cell_width, cell_height]


def build_sheet(clip, source, target):
    frames, eye_points = zip(*frames_for(clip, source))
    bounds = write_sheet(target, frames, COLUMNS, quality=90)
    entry = {"frames": len(frames), "loop": clip.loop, "bounds": bounds}
    if clip.return_landmarks:
        transform = clip.transform(1.0)
        entry["return_landmarks"] = [
            (transform @ [x, y, 1]).round(1).tolist() for x, y in clip.return_landmarks
        ]
    if clip.name == "idle":
        entry["eyes"] = eye_points
        ok, icon = cv2.imencode(".png", frames[0])
        if not ok:
            raise RuntimeError("Could not encode the cat portrait")
        write_asset(target.with_name("portrait.png"), icon.tobytes())
    return entry


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "动作video")
    parser.add_argument("--output", type=Path, default=ROOT / "assets" / "cat-animations")
    args = parser.parse_args()
    sources = [args.source / f"{clip.number:02}.mp4" for clip in CLIPS]
    for source in sources:
        if not source.is_file():
            parser.error(f"Missing source: {source}")
    args.output.mkdir(parents=True, exist_ok=True)
    entries = {}
    for clip, source in zip(CLIPS, sources):
        target = args.output / f"{clip.name}.webp"
        entries[clip.name] = build_sheet(clip, source, target)
        print(f"{source.name} → {clip.name}: {entries[clip.name]['frames']} frames")
    manifest = {
        "width": WIDTH, "height": HEIGHT, "view_width": VIEW_WIDTH, "view_height": VIEW_HEIGHT,
        "floor": FLOOR, "fps": FPS, "columns": COLUMNS, "clips": entries,
    }
    write_asset(args.output / "clips.json", (json.dumps(manifest, indent=2) + "\n").encode("utf-8"))


if __name__ == "__main__":
    main()
