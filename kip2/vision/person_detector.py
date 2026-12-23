"""Find people in a camera frame with EfficientDet-Lite0 (int8), run by LiteRT.

MediaPipe can't run on the Pi 4 (its build needs CPU AES instructions the Pi lacks),
so we run the model ourselves and do the three jobs MediaPipe used to hide:

1. PREPROCESS  camera frame (640x480 BGR) -> the model's input (320x320 RGB, uint8)
2. DECODE      the model's raw output -> boxes and scores
               The model doesn't output boxes directly. It has a fixed grid of 19,206
               "anchor" boxes (template boxes of several sizes and shapes, tiled over the
               image) and, for each anchor, predicts
                 - 4 numbers: how to nudge the anchor (shift its centre, stretch it), and
                 - 90 numbers: one score (0..1) per COCO class.
               Checked against MediaPipe on the laptop (same model, same frames): anchor
               scale 3 and no extra sigmoid give the same boxes.
3. NMS         several neighbouring anchors usually fire on the same person; Non-Maximum
               Suppression keeps the best box and drops boxes overlapping it too much.
"""
import math
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from ai_edge_litert.interpreter import Interpreter

MODEL = Path(__file__).resolve().parents[1] / "data" / "models" / "efficientdet_lite0_int8.tflite"
SCORE_THRESHOLD = 0.5      # lower: sees more people but also "ghosts"; higher: misses real people
NMS_IOU = 0.5              # boxes overlapping the best one by more than this are duplicates
PERSON = 0                 # class index of "person" in the model's labels.txt
SIZE = 320                 # the model's input is 320x320


@dataclass
class Person:
    x: int          # left edge of the box, pixels in the camera frame
    y: int          # top edge
    w: int          # width
    h: int          # height
    score: float    # 0..1

    @property
    def center_x(self):
        return self.x + self.w / 2

    @property
    def area(self):
        return self.w * self.h


def make_anchors(size=SIZE, levels=range(3, 8), octaves=3, aspects=(1.0, 2.0, 0.5), anchor_scale=3.0,
                 even_grid=True):
    """The 19,206 template boxes, as rows of (y_center, x_center, height, width) in model pixels.

    Level L looks at the image in cells of 2**L pixels (8, 16, 32, 64, 128): fine levels for
    small things, coarse levels for big things. Every cell gets 9 anchors: 3 sizes x 3 shapes
    (square, wide, tall). Order: level, then row, then column, then the 9 anchors.
    """
    rows = []
    for level in levels:
        stride = 2 ** level
        cells = math.ceil(size / stride)                     # 40, 20, 10, 5, 3
        step = size / cells if even_grid else stride         # where the cell centres sit
        centres = (np.arange(cells) + 0.5) * step
        for cy in centres:
            for cx in centres:
                for octave in range(octaves):
                    base = anchor_scale * stride * 2 ** (octave / octaves)
                    for aspect in aspects:
                        ax = math.sqrt(aspect)
                        rows.append((cy, cx, base / ax, base * ax))
    return np.array(rows, dtype=np.float32)


def decode(raw_boxes, anchors):
    """Apply the model's nudges to the anchors -> (y_center, x_center, h, w) in model pixels."""
    ty, tx, th, tw = raw_boxes.T
    ya, xa, ha, wa = anchors.T
    return np.stack([ty * ha + ya, tx * wa + xa, np.exp(th) * ha, np.exp(tw) * wa], axis=1)


def sigmoid(x):
    return 1.0 / (1.0 + np.exp(-x))


class PersonDetector:
    def __init__(self, score_threshold=SCORE_THRESHOLD, model=MODEL, threads=4, even_grid=True):
        self.threshold = score_threshold
        self.it = Interpreter(model_path=str(model), num_threads=threads)
        self.it.allocate_tensors()
        self.input = self.it.get_input_details()[0]["index"]
        outs = {tuple(d["shape"]): d["index"] for d in self.it.get_output_details()}
        self.out_boxes = next(i for s, i in outs.items() if s[-1] == 4)
        self.out_scores = next(i for s, i in outs.items() if s[-1] == 90)
        self.anchors = make_anchors(even_grid=even_grid)

    def detect(self, frame_bgr):
        """People in the frame, biggest (usually nearest) first."""
        fh, fw = frame_bgr.shape[:2]
        # 1. preprocess: shrink to 320x320 (stretching 4:3 to square) and BGR -> RGB
        small = cv2.resize(frame_bgr, (SIZE, SIZE), interpolation=cv2.INTER_AREA)
        rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
        self.it.set_tensor(self.input, rgb[np.newaxis])
        self.it.invoke()
        raw_boxes = self.it.get_tensor(self.out_boxes)[0]          # (19206, 4)
        raw_scores = self.it.get_tensor(self.out_scores)[0]        # (19206, 90)

        # 2. decode, only for anchors that are confident about "person"
        #    (this model's scores are already 0..1; a second sigmoid would turn 0 into 0.5)
        scores = raw_scores[:, PERSON]
        keep = scores >= self.threshold
        if not keep.any():
            return []
        boxes = decode(raw_boxes[keep], self.anchors[keep])
        scores = scores[keep]
        sx, sy = fw / SIZE, fh / SIZE                               # back to camera pixels
        xywh = [[int((xc - w / 2) * sx), int((yc - h / 2) * sy), int(w * sx), int(h * sy)]
                for yc, xc, h, w in boxes]

        # 3. NMS: drop duplicate boxes on the same person
        kept = cv2.dnn.NMSBoxes(xywh, scores.tolist(), self.threshold, NMS_IOU)
        people = []
        for i in np.array(kept).flatten():
            x, y, w, h = xywh[i]
            x0, y0 = max(0, x), max(0, y)                            # clip to the frame
            x1, y1 = min(fw, x + w), min(fh, y + h)
            people.append(Person(x0, y0, x1 - x0, y1 - y0, float(scores[i])))
        return sorted(people, key=lambda p: p.area, reverse=True)


def draw(frame, people):
    """Draw boxes and scores on a copy of the frame."""
    out = frame.copy()
    for i, p in enumerate(people):
        colour = (0, 200, 0) if i == 0 else (0, 160, 255)    # green = the one KIP would follow
        cv2.rectangle(out, (p.x, p.y), (p.x + p.w, p.y + p.h), colour, 2)
        cv2.putText(out, f"person {p.score:.2f}", (p.x + 4, max(18, p.y + 18)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, colour, 2)
    return out
