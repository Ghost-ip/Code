import os
# THE NUCLEAR KILL-SWITCH: Forces Python to ignore GPUs and use CPU.
os.environ["CUDA_VISIBLE_DEVICES"] = "-1" 

import torch
import torchvision.io
import cv2
import numpy as np
import gradio as gr
from transformers import AutoProcessor, AutoModelForImageTextToText
import re

# --- 1. THE ADVANCED TROJAN HORSE ---
# This global variable holds the current video chunk so HF reads it automatically.
_CURRENT_CHUNK_TENSOR = None

def custom_read_video(filename, start_pts=0, end_pts=None, pts_unit="sec", **kwargs):
    global _CURRENT_CHUNK_TENSOR
    # When Hugging Face tries to read the video, we hand it the exact chunk instead!
    if _CURRENT_CHUNK_TENSOR is not None:
        return _CURRENT_CHUNK_TENSOR, torch.empty((0,)), {"video_fps": 30.0}
        
    # Failsafe
    return torch.zeros((8, 448, 448, 3), dtype=torch.uint8), torch.empty((0,)), {"video_fps": 30.0}

torchvision.io.read_video = custom_read_video

# --- 2. SILENT BACKEND ALGORITHMS ---
def calculate_action_chunks(filepath, min_sec=2.5, max_sec=6.0):
    cap = cv2.VideoCapture(filepath)
    fps = cap.get(cv2.CAP_PROP_FPS)
    if fps <= 0: fps = 30.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    duration = total_frames / fps
    
    step = max(1, int(fps / 2))
    gray_prev = None
    cuts = [0.0]
    last_cut_sec = 0.0
    
    for i in range(0, total_frames, step):
        cap.set(cv2.CAP_PROP_POS_FRAMES, i)
        ret, frame = cap.read()
        if not ret: break
        
        current_sec = i / fps
        small = cv2.resize(frame, (64, 64))
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        
        if gray_prev is not None:
            diff = cv2.mean(cv2.absdiff(gray, gray_prev))[0]
            if current_sec - last_cut_sec >= max_sec:
                cuts.append(current_sec)
                last_cut_sec = current_sec
            elif diff > 15.0 and (current_sec - last_cut_sec >= min_sec):
                cuts.append(current_sec)
                last_cut_sec = current_sec
                
        gray_prev = gray
        
    cap.release()
    if cuts[-1] < duration - 1.0: cuts.append(duration)
    return [(cuts[i], cuts[i+1]) for i in range(len(cuts)-1)], duration

def extract_chunk_frames(filepath, start_sec, end_sec, num_frames=8):
    cap = cv2.VideoCapture(filepath)
    fps = cap.get(cv2.CAP_PROP_FPS)
    if fps <= 0: fps = 30.0
    
    start_frame = int(start_sec * fps)
    end_frame = int(end_sec * fps)
    step = max(1, (end_frame - start_frame) // num_frames)
    
    frames = []
    for i in range(num_frames):
        target = start_frame + (i * step)
        if target >= end_frame: target = end_frame - 1
        cap.set(cv2.CAP_PROP_POS_FRAMES, target)
        ret, frame = cap.read()
        if not ret: break
        frame = cv2.resize(frame, (448, 448))
        frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        frames.append(frame_rgb)
        
    cap.release()
    return np.array(frames)

# ----------------------------------------------------------------------

print("Loading SmolVLM2 500M into memory (Forcing CPU Mode)...")
processor = AutoProcessor.from_pretrained("HuggingFaceTB/SmolVLM2-500M-Video-Instruct")
model = AutoModelForImageTextToText.from_pretrained(
    "HuggingFaceTB/SmolVLM2-500M-Video-Instruct",
    torch_dtype=torch.float32 
).to("cpu")
print("Model loaded successfully. Starting UI...")

def build_professional_timeline(segments_data, duration):
    if not segments_data: return ""

    html = """<div style='width: 100%; display: flex; height: 14px; background: #222; border-radius: 6px; overflow: hidden; gap: 2px; margin-top: -10px; margin-bottom: 15px;'>"""
    for seg in segments_data:
        width_pct = ((seg['end'] - seg['start']) / duration) * 100
        js_code = (
            f"const v = document.querySelector('video'); if(v){{"
            f"  v.currentTime = {seg['start']}; v.play();"
            f"  if(window._currentVideoLoopListener) v.removeEventListener('timeupdate', window._currentVideoLoopListener);"
            f"  window._currentVideoLoopListener = () => {{"
            f"    if(v.currentTime >= {seg['end']} || v.currentTime < {seg['start']}) {{"
            f"      v.currentTime = {seg['start']};"
            f"    }}"
            f"  }};"
            f"  v.addEventListener('timeupdate', window._currentVideoLoopListener);"
            f"}}"
        )
        html += f"<div onclick=\"{js_code}\" title=\"{seg['start']:.1f}s - {seg['end']:.1f}s: {seg['desc']}\" style='width: {width_pct}%; background: #f97316; cursor: pointer; opacity: 0.85; transition: 0.2s;' onmouseover='this.style.opacity=1' onmouseout='this.style.opacity=0.85'></div>"
    html += "</div><p style='color: gray; font-size: 12px; margin-top: -10px;'><i>👆 Click any segment to continuously loop that action</i></p>"
    return html

def sanitize_to_atlas(raw_text):
    lines = []
    for line in raw_text.split('\n'):
        match = re.search(r'(\[\d+:\d+\s*-\s*\d+:\d+\])(.*)', line)
        if match:
            time_bracket, action = match.group(1), match.group(2).lower()
            for b in ['inspect', 'check', 'examine', 'reach', ' it ', ' the ', ' a ', ' an ', 'piece of', 'carefully', 'hands', 'ego', 'person', 'slowly', 'quickly', 'and']:
                action = action.replace(b, ' ')
            action = re.sub(r'\b(holding|moving|placing|flipping|rotating|shifting|sliding)\b', lambda m: m.group(1).replace('ing', '').replace('ping', 'p').replace('ting', 'te'), action)
            action = action.replace('picking up', 'pick up')
            action = re.sub(r'\s+', ' ', action).strip()
            if len(action) > 2: lines.append(f"{time_bracket} {action}")
    return '\n'.join(lines)

def annotate_video_silent(video_path):
    if not video_path:
        return "", "Error: Please upload a video.", ""
        
    chunks, duration = calculate_action_chunks(video_path)
    
    system_prompt = """You are an egocentric observer. Watch this tiny clip. 
Describe the ONE physical action the hands perform with the glass/sheet. 
Keep it to one single sentence. DO NOT invent timestamps."""

    raw_desc_lines, segments_data = [], []
    global _CURRENT_CHUNK_TENSOR

    for start_sec, end_sec in chunks:
        frames_array = extract_chunk_frames(video_path, start_sec, end_sec)
        if len(frames_array) == 0: continue
        
        # Inject the chunk directly into the Trojan Horse!
        _CURRENT_CHUNK_TENSOR = torch.tensor(frames_array)
        
        # The AI thinks it's processing the full video path naturally
        messages = [{"role": "user", "content": [{"type": "video", "path": video_path}, {"type": "text", "text": f"{system_prompt}\n\nWhat are the hands doing?"}]}]
        
        # This completely avoids the [1] and [8] error because we use the native pipeline
        inputs = processor.apply_chat_template(
            messages, add_generation_prompt=True, tokenize=True, return_dict=True, return_tensors="pt"
        ).to(model.device)

        generated_ids = model.generate(**inputs, do_sample=False, max_new_tokens=50)
        generated_texts = processor.batch_decode(generated_ids[:, inputs["input_ids"].shape[1]:], skip_special_tokens=True)
        
        ai_desc = generated_texts[0].strip().replace('\n', ' ')
        
        start_m, start_s = int(start_sec // 60), int(start_sec % 60)
        end_m, end_s = int(end_sec // 60), int(end_sec % 60)
        time_bracket = f"[{start_m}:{start_s:02d} - {end_m}:{end_s:02d}]"
        
        raw_desc_lines.append(f"{time_bracket} {ai_desc}")
        segments_data.append({"start": start_sec, "end": end_sec, "desc": ai_desc})
    
    raw_desc_output = '\n'.join(raw_desc_lines)
    sanitized_output = sanitize_to_atlas(raw_desc_output)
    timeline_ui = build_professional_timeline(segments_data, duration)
    
    return timeline_ui, raw_desc_output, sanitized_output

# --- 3. THE CLEAN FRONTEND UI ---
# Completely removed custom themes to give you the standard Gradio Orange Button back
with gr.Blocks() as demo:
    gr.Markdown("### Egocentric Action Observer")
    
    with gr.Column():
        video_input = gr.Video(label="Upload Egocentric Video Clip")
        timeline_output = gr.HTML()
        
        submit_btn = gr.Button("Process Video", variant="primary")
        
        desc_output = gr.Textbox(label="1. In-Depth Descriptive Analysis (Raw AI)", lines=6)
        atlas_output = gr.Textbox(label="2. Final Sanitized Timestamps (Atlas Level 3)", lines=6)
    
    submit_btn.click(
        fn=annotate_video_silent, 
        inputs=video_input, 
        outputs=[timeline_output, desc_output, atlas_output]
    )

if __name__ == "__main__":
    demo.launch()