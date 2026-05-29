import cv2
import base64
import numpy as np
import requests
import json
import sys

MODEL = "qwen2.5vl:3b"
URL = "http://localhost:11434/api/generate"

FPS_SAMPLE = 1
MOTION_THRESHOLD = 25  # sensitivity (lower = more sensitive)


# -------------------------
# ENCODE IMAGE
# -------------------------
def encode(frame):
    _, buffer = cv2.imencode(".jpg", frame)
    return base64.b64encode(buffer).decode("utf-8")


# -------------------------
# FRAME EXTRACTION
# -------------------------
def extract_frames(video_path):
    cap = cv2.VideoCapture(video_path)

    fps = cap.get(cv2.CAP_PROP_FPS)
    step = int(fps / FPS_SAMPLE)

    frames = []
    times = []

    i = 0
    sec = 0

    while True:
        ret, frame = cap.read()
        if not ret:
            break

        if i % step == 0:
            frames.append(frame)
            times.append(sec)
            sec += 1

        i += 1

    cap.release()
    return frames, times


# -------------------------
# MOTION DETECTION (KEY PART)
# -------------------------
def detect_boundaries(frames):
    boundaries = [0]

    prev = cv2.cvtColor(frames[0], cv2.COLOR_BGR2GRAY)

    for i in range(1, len(frames)):
        curr = cv2.cvtColor(frames[i], cv2.COLOR_BGR2GRAY)

        diff = cv2.absdiff(prev, curr)
        score = np.mean(diff)

        if score > MOTION_THRESHOLD:
            boundaries.append(i)

        prev = curr

    boundaries.append(len(frames) - 1)
    return sorted(list(set(boundaries)))


# -------------------------
# QWEN LABELING
# -------------------------
def label_segment(frames_segment, start_t, end_t):
    images = [encode(f) for f in frames_segment]

    prompt = f"""
You are an Atlas egocentric annotator.

TASK:
Label ONLY ego vehicle action in this segment.

RULES:
- verb + object only
- no conjunctions
- no pronouns
- no -ing words
- no speculation
- precise action only

Allowed verbs:
pick up, place, move, hold, press, push, pull, lift,
rotate, turn, slide, shift, straighten, align

Return JSON ONLY:

{{
  "start_sec": {start_t},
  "end_sec": {end_t},
  "action": "..."
}}
"""

    res = requests.post(URL, json={
        "model": MODEL,
        "prompt": prompt,
        "images": images,
        "stream": False
    })

    return res.json()["response"]


# -------------------------
# MAIN PIPELINE
# -------------------------
def process(video_path):
    frames, times = extract_frames(video_path)

    boundaries = detect_boundaries(frames)

    results = []

    for i in range(len(boundaries) - 1):
        a = boundaries[i]
        b = boundaries[i + 1]

        segment_frames = frames[a:b+1]

        print(f"[SEGMENT] {times[a]} → {times[b]}")

        raw = label_segment(segment_frames, times[a], times[b])

        try:
            data = json.loads(raw)
        except:
            data = [{
                "start_sec": times[a],
                "end_sec": times[b],
                "action": raw
            }]

        results.extend(data)

    return results


# -------------------------
# RUN
# -------------------------
if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python atlas_auto_detector.py video.mp4")
        exit()

    output = process(sys.argv[1])

    with open("atlas_output.json", "w") as f:
        json.dump(output, f, indent=2)

    print("[DONE] atlas_output.json saved")