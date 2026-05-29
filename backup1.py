import os
# THE NUCLEAR KILL-SWITCH: Forces Python to ignore GPUs and use CPU.
os.environ["CUDA_VISIBLE_DEVICES"] = "-1" 

import torch
import torchvision.io
import cv2
import numpy as np
import gradio as gr
from transformers import AutoProcessor, AutoModelForImageTextToText

# --- THE TROJAN HORSE: Monkeypatching PyTorch's broken video engine ---
def custom_read_video(filename, start_pts=0, end_pts=None, pts_unit="sec", **kwargs):
    cap = cv2.VideoCapture(filename)
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    if total_frames <= 0: total_frames = 100
    
    # Extract 16 evenly spaced frames across the whole video
    num_target_frames = 16 
    step = max(1, total_frames // num_target_frames)
    
    frames = []
    for i in range(num_target_frames):
        cap.set(cv2.CAP_PROP_POS_FRAMES, i * step)
        ret, frame = cap.read()
        if not ret:
            break
        # Downscale to 448x448 to save system RAM
        frame = cv2.resize(frame, (448, 448))
        frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        frames.append(frame)
        
    cap.release()
    
    vframes = torch.tensor(np.array(frames))
    return vframes, torch.empty((0,)), {"video_fps": 30.0}

torchvision.io.read_video = custom_read_video
# ----------------------------------------------------------------------

# --- 1. Load Model Once ---
print("Loading SmolVLM2 500M into memory (Forcing CPU Mode)...")
processor = AutoProcessor.from_pretrained("HuggingFaceTB/SmolVLM2-500M-Video-Instruct")
model = AutoModelForImageTextToText.from_pretrained(
    "HuggingFaceTB/SmolVLM2-500M-Video-Instruct",
    torch_dtype=torch.float32 
).to("cpu")
print("Model loaded successfully. Starting UI...")

def annotate_video_raw(video_path):
    if not video_path:
        return "Error: Please upload a video clip."
        
    # THE NEW PROMPT: Abstract structure so it can't parrot, predefined object (glass), and strict segmentation rules.
    system_prompt = """You are an expert egocentric video annotation assistant. Watch the ego's hands.
1. The ego is handling a piece of GLASS or a transparent SHEET. Use these nouns.
2. ONLY use the verbs: pick up, place, move, hold, shift, slide, flip, rotate.
3. Segmentation Rule: Break actions into segments of a minimum of 1 second and a maximum of 10 seconds.
4. Output ONLY the chronological actions using the exact structure below. Do not add conversational text.

Structure:
[Time Segment] - [Verb] [Object].
[Time Segment] - [Verb] [Object], [Verb] [Object]."""

    messages = [
        {
            "role": "user",
            "content": [
                {"type": "video", "path": video_path}, 
                {"type": "text", "text": f"{system_prompt}\n\nStrictly describe the physical hand movements now."}
            ]
        }
    ]

    inputs = processor.apply_chat_template(
        messages, 
        add_generation_prompt=True, 
        tokenize=True, 
        return_dict=True, 
        return_tensors="pt"
    ).to(model.device)

    generated_ids = model.generate(**inputs, do_sample=False, max_new_tokens=150)
    
    generated_texts = processor.batch_decode(
        generated_ids[:, inputs["input_ids"].shape[1]:], 
        skip_special_tokens=True
    )
    
    return generated_texts[0].strip()

# --- 2. Build the Gradio UI ---
demo = gr.Interface(
    fn=annotate_video_raw,
    inputs=gr.Video(label="Upload Egocentric Video Clip"),
    outputs=gr.Textbox(label="Segmented Action Output", lines=6),
    title="Egocentric Action Observer (Strict)",
    description="Drop a video in. The AI will output segmented actions (1s-10s) based on the ego's hands handling the glass."
)

if __name__ == "__main__":
    demo.launch()