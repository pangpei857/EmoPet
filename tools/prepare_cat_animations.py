"""Turn the numbered cat videos into aligned RGBA sprite sheets."""
import argparse
from dataclasses import dataclass
import json
from pathlib import Path

import cv2
import numpy as np


ROOT = Path(__file__).resolve().parents[1]
VIEW_WIDTH, VIEW_HEIGHT = 392, 420
WIDTH, HEIGHT = 648, 518
FPS, COLUMNS = 24, 10
FLOOR = HEIGHT - 40
UNIFIED_CENTER = 650
UNIFIED_FLOOR = 626
UNIFIED_SCALE = 0.74


@dataclass(frozen=True)
class Clip:
    source: str
    name: str
    start: float | None = None
    end: float | None = None
    center: int = UNIFIED_CENTER
    floor: int = UNIFIED_FLOOR
    scale: float = UNIFIED_SCALE
    white: bool = False
    loop: bool = False
    drop_last: bool = False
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


# All seated clips share the exact same 16:9 full-body green-screen anchor pose.
# Rest uses a 3-stage sequence: rest_enter (sit->sleep) -> rest (loop) -> rest_exit (sleep->sit).
# Looping clips drop the duplicate final frame so frame N-1 steps seamlessly into frame 0.
CLIPS = (
    Clip("01.mp4", "idle", loop=True, drop_last=True),
    Clip("02.mp4", "pet"),
    Clip("03.mp4", "poke"),
    Clip("04.mp4", "tail"),
    Clip("05.mp4", "care"),
    Clip("06.mp4", "remind"),
    Clip("07.mp4", "encourage"),
    Clip("08a_rest_enter.mp4", "rest_enter"),
    Clip("08b_rest_loop.mp4", "rest", loop=True, drop_last=True),
    Clip("08c_rest_exit.mp4", "rest_exit"),
    Clip("09.mp4", "walk"),
    Clip("10.mp4", "stretch"),
    Clip("11.mp4", "groom"),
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
    alpha = np.clip((alpha - 0.04) / 0.96, 0, 1).astype(np.float32)
    corners = np.concatenate([part.reshape(-1, 3) for part in
                              (frame[:20, :20], frame[:20, -20:], frame[-20:, :20], frame[-20:, -20:])])
    backdrop = np.median(corners, axis=0).astype(np.float32)
    # Recover foreground fur color, remove green spill, and replace edge dark-halo with interior fur color.
    foreground = (frame - backdrop * (1 - alpha[:, :, None])) / np.maximum(alpha[:, :, None], .12)
    warm_limit = .72 * foreground[:, :, 2] + .28 * foreground[:, :, 0] + 3
    spill = np.maximum(foreground[:, :, 1] - warm_limit, 0)
    foreground[:, :, 1] -= spill
    foreground[:, :, 2] += .25 * spill
    foreground = np.clip(foreground, 0, 255)
    # Smooth color decontamination for semi-transparent edge pixels prevents dark outlines on light desktops.
    solid = (alpha > 0.92).astype(np.float32)
    weight = cv2.GaussianBlur(solid, (15, 15), 4.0)
    blurred_fg = cv2.GaussianBlur(foreground * solid[:, :, None], (15, 15), 4.0)
    interior = blurred_fg / np.maximum(weight[:, :, None], 1e-4)
    edge_mix = np.clip((0.92 - alpha) / 0.72, 0.0, 1.0) * (weight > 0.02)
    foreground = foreground * (1.0 - edge_mix[:, :, None]) + interior * edge_mix[:, :, None]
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

    CENTERS = ((591, 294), (645, 292))
    HALF_WIDTH, HALF_HEIGHT = 16, 14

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
            left, top = x - 36, y - 36
            search = gray[top:y + 36, left:x + 36]
            scores = cv2.matchTemplate(search, template, cv2.TM_CCOEFF_NORMED)
            _, strength, _, (dx, dy) = cv2.minMaxLoc(scores)
            if strength < .72:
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
        if fps <= 0 or frame_count <= 0:
            raise ValueError(f"Invalid video metadata for {source}")
        first = 0 if clip.start is None else round(clip.start * fps)
        last = (frame_count - 1) if clip.end is None else min(round(clip.end * fps), frame_count - 1)
        if clip.drop_last and last > first:
            last -= 1
        if first > last:
            raise ValueError(f"No video frames in the requested cut of {source}")
        if abs(fps - FPS) < 0.25:
            indexes = list(range(first, last + 1))
        else:
            count = round((last - first) / fps * FPS) + 1
            indexes = [int(i) for i in np.rint(np.linspace(first, last, count))]
        count = len(indexes)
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
    sources = [args.source / clip.source for clip in CLIPS]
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
