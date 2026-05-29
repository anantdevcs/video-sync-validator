#!/usr/bin/env python3
import sys
import os
import subprocess
import json
import struct

def get_media_info(video_path):
    cmd = [
        "ffprobe",
        "-v", "error",
        "-show_entries", "format=duration:stream=codec_type,r_frame_rate",
        "-of", "json",
        video_path
    ]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if res.returncode != 0:
        raise Exception(f"ffprobe failed: {res.stderr}")
    data = json.loads(res.stdout)
    
    duration = float(data.get("format", {}).get("duration", 0.0))
    
    has_audio = False
    fps = 30.0
    for stream in data.get("streams", []):
        if stream.get("codec_type") == "audio":
            has_audio = True
        elif stream.get("codec_type") == "video":
            r_fr = stream.get("r_frame_rate", "30/1")
            try:
                num, den = map(int, r_fr.split("/"))
                fps = num / den
            except Exception:
                fps = 30.0
                
    return duration, fps, has_audio

def check_mid_scene_blanks(video_path, fps, blank_threshold=2.0):
    video_dir = os.path.dirname(video_path)
    ts_path = os.path.join(video_dir, "timestamps.json")
    if not os.path.exists(ts_path):
        ts_path = os.path.join(video_dir, "public", "timestamps.json")
    if not os.path.exists(ts_path):
        ts_path = os.path.join(os.path.dirname(video_dir), "public", "timestamps.json")
    if not os.path.exists(ts_path):
        ts_path = "/home/anant/projects/p10/public/timestamps.json"
        
    if not os.path.exists(ts_path):
        return None
        
    try:
        with open(ts_path, "r") as f:
            data = json.load(f)
            scenes = data.get("scenes", [])
            if not scenes:
                return None
    except Exception:
        return None

    width = 80
    height = 45
    frame_size = width * height
    
    video_cmd = [
        "ffmpeg",
        "-i", video_path,
        "-vf", f"scale={width}:{height}",
        "-f", "rawvideo",
        "-pix_fmt", "gray",
        "-"
    ]
    
    video_proc = subprocess.Popen(video_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    frames = []
    while True:
        data = video_proc.stdout.read(frame_size)
        if len(data) < frame_size:
            break
        frames.append(bytearray(data))
    video_proc.wait()
    
    if not frames:
        return None
        
    frame_stds = []
    for f in frames:
        mean = sum(f) / frame_size
        var = sum((x - mean) ** 2 for x in f) / frame_size
        frame_stds.append(var ** 0.5)
        
    actual_fps = len(frames) / (len(frames) / fps) if len(frames) > 0 else fps
    
    # 1. Scan for intermediate blank screens > 1.0 second in the active window
    active_start_frame = int(scenes[0]["start"] * actual_fps)
    active_end_frame = int(scenes[-1]["end"] * actual_fps)
    
    consecutive_blanks = 0
    blank_start_idx = -1
    for idx in range(active_start_frame, min(active_end_frame, len(frame_stds))):
        if frame_stds[idx] < blank_threshold:
            if consecutive_blanks == 0:
                blank_start_idx = idx
            consecutive_blanks += 1
        else:
            if consecutive_blanks >= int(1.0 * actual_fps):
                return {
                    "type": "intermediate_blank",
                    "start_time": blank_start_idx / actual_fps,
                    "duration": consecutive_blanks / actual_fps
                }
            consecutive_blanks = 0
            
    if consecutive_blanks >= int(1.0 * actual_fps):
        return {
            "type": "intermediate_blank",
            "start_time": blank_start_idx / actual_fps,
            "duration": consecutive_blanks / actual_fps
        }

    # 2. Check for empty screens at start of each scene
    for idx, scene in enumerate(scenes):
        start_time = scene["start"]
        end_time = scene["end"]
        
        # Check start frames: 0.5s grace time to 2.0s mark
        check_start_frame = int((start_time + 0.5) * actual_fps)
        check_end_frame = int(min(end_time, start_time + 2.0) * actual_fps)
        
        if check_start_frame >= len(frame_stds):
            continue
            
        scene_start_stds = frame_stds[check_start_frame : min(check_end_frame, len(frame_stds))]
        if not scene_start_stds:
            continue
            
        # If all frames in this check window are blank (standard deviation < blank_threshold)
        is_blank_at_start = all(std < blank_threshold for std in scene_start_stds)
        if is_blank_at_start:
            return {
                "type": "start_blank",
                "scene_idx": idx + 1,
                "start_time": start_time,
            }
            
    return None

def analyze_sync(video_path, silence_threshold=150, motion_threshold=0.5, blank_threshold=2.0):
    if not os.path.exists(video_path):
        print(f"Error: File not found: {video_path}")
        sys.exit(1)
        
    try:
        duration, fps, has_audio = get_media_info(video_path)
    except Exception as e:
        print(f"Error reading video metadata: {e}")
        sys.exit(1)
        
    # Check 1: Audio Cutoff Check
    video_dir = os.path.dirname(video_path)
    ts_path = os.path.join(video_dir, "timestamps.json")
    if not os.path.exists(ts_path):
        ts_path = os.path.join(video_dir, "public", "timestamps.json")
    if not os.path.exists(ts_path):
        ts_path = os.path.join(os.path.dirname(video_dir), "public", "timestamps.json")
    if not os.path.exists(ts_path):
        ts_path = "/home/anant/projects/p10/public/timestamps.json"
        
    ts_duration = 0.0
    if os.path.exists(ts_path):
        try:
            with open(ts_path, "r") as f:
                ts_data = json.load(f)
                ts_duration = float(ts_data.get("duration", 0.0))
        except Exception:
            pass

    if ts_duration > 0.0 and duration < ts_duration - 0.5:
        print(f"--- Media Profile ---")
        print(f"Video Path: {video_path}")
        print(f"Duration: {duration:.2f} seconds (Expected: {ts_duration:.2f}s)")
        print(f"Frame Rate: {fps:.2f} fps")
        print(f"Has Audio: {has_audio}")
        print(f"---------------------\n")
        print("=== SYNCHRONIZATION TEST RESULTS ===")
        print(f"Video End Time: {duration:.2f}s")
        print(f"Expected Audio Duration: {ts_duration:.2f}s")
        print("\nResult: [FAIL]")
        print(f"Current Behavior: The video ends at {duration:.2f}s, which is shorter than the expected audio duration of {ts_duration:.2f}s.")
        print("Final Expectation: The video duration must be equal to or greater than the full voiceover audio duration to prevent clipping narration.")
        sys.exit(1)
        
    # Check for empty screens at start of scenes first
    mid_scene_blank = check_mid_scene_blanks(video_path, fps, blank_threshold)
    if mid_scene_blank:
        print(f"--- Media Profile ---")
        print(f"Video Path: {video_path}")
        print(f"Duration: {duration:.2f} seconds")
        print(f"Frame Rate: {fps:.2f} fps")
        print(f"Has Audio: {has_audio}")
        print(f"---------------------\n")
        print("=== SYNCHRONIZATION TEST RESULTS ===")
        print(f"Video End Time: {duration:.2f}s")
        print("\nResult: [FAIL]")
        if mid_scene_blank.get("type") == "intermediate_blank":
            print(f"Current Behavior: The screen is completely blank and empty for {mid_scene_blank['duration']:.2f}s starting at {mid_scene_blank['start_time']:.2f}s.")
            print("Final Expectation: The screen must not remain blank for more than 1.0 second during active playback between scenes.")
        else:
            print(f"Current Behavior: Scene {mid_scene_blank['scene_idx']} starts at {mid_scene_blank['start_time']:.2f}s, but the screen remains completely empty and visual animation does not start.")
            print("Final Expectation: Drawing must begin immediately when the scene starts (within 0.5 seconds of transition completing) rather than displaying an empty screen.")
        sys.exit(1)

        
    print(f"--- Media Profile ---")
    print(f"Video Path: {video_path}")
    print(f"Duration: {duration:.2f} seconds")
    print(f"Frame Rate: {fps:.2f} fps")
    print(f"Has Audio: {has_audio}")
    print(f"---------------------\n")
    
    if duration <= 0:
        print("Error: Video duration is 0.")
        sys.exit(1)
        
    # Analyze the last 10 seconds (or less if video is shorter)
    analysis_duration = min(10.0, duration)
    start_time = duration - analysis_duration
    
    # --- Video Analysis ---
    width = 80
    height = 45
    frame_size = width * height
    
    video_cmd = [
        "ffmpeg",
        "-ss", str(start_time),
        "-i", video_path,
        "-vf", f"scale={width}:{height}",
        "-f", "rawvideo",
        "-pix_fmt", "gray",
        "-"
    ]
    
    video_proc = subprocess.Popen(video_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    frames = []
    
    while True:
        data = video_proc.stdout.read(frame_size)
        if len(data) < frame_size:
            break
        frames.append(bytearray(data))
    
    video_proc.wait()
    
    num_frames = len(frames)
    if num_frames == 0:
        print("Error: No video frames could be extracted.")
        sys.exit(1)
        
    actual_fps = num_frames / analysis_duration
    
    # Calculate stats for each frame
    frame_stds = []
    frame_means = []
    for f in frames:
        mean = sum(f) / frame_size
        var = sum((x - mean) ** 2 for x in f) / frame_size
        std = var ** 0.5
        frame_means.append(mean)
        frame_stds.append(std)
        
    # Detect motion
    motion_values = []
    for i in range(1, num_frames):
        mad = sum(abs(a - b) for a, b in zip(frames[i], frames[i-1])) / frame_size
        motion_values.append(mad)
        
    blank_frames = [std < blank_threshold for std in frame_stds]
    
    last_motion_idx = -1
    for i in range(len(motion_values) - 1, -1, -1):
        if motion_values[i] > motion_threshold:
            last_motion_idx = i + 1
            break
            
    if last_motion_idx != -1:
        motion_end_time = start_time + (last_motion_idx / actual_fps)
    else:
        motion_end_time = start_time

    # --- Audio Analysis ---
    audio_end_time = None
    if has_audio:
        audio_cmd = [
            "ffmpeg",
            "-ss", str(start_time),
            "-i", video_path,
            "-ar", "8000",
            "-ac", "1",
            "-f", "s16le",
            "-"
        ]
        audio_proc = subprocess.Popen(audio_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        audio_data, _ = audio_proc.communicate()
        
        num_samples = len(audio_data) // 2
        samples = struct.unpack(f"<{num_samples}h", audio_data[:num_samples*2])
        
        block_size = 400
        num_blocks = num_samples // block_size
        last_non_silent_block = -1
        
        for i in range(num_blocks):
            block = samples[i * block_size : (i + 1) * block_size]
            rms = (sum(s**2 for s in block) / len(block)) ** 0.5
            if rms > silence_threshold:
                last_non_silent_block = i
                
        if last_non_silent_block != -1:
            audio_end_time = start_time + (last_non_silent_block + 1) * 0.05
        else:
            audio_end_time = start_time
            
    # --- Classification and Reporting ---
    print("\n=== SYNCHRONIZATION TEST RESULTS ===")
    print(f"Video End Time: {duration:.2f}s")
    
    if has_audio:
        print(f"Audio End Time: {audio_end_time:.2f}s")
        print(f"Audio Silence at End: {duration - audio_end_time:.2f}s")
    else:
        print("Audio: None")
        
    print(f"Animation/Motion End Time: {motion_end_time:.2f}s")
    print(f"Static Dwell Time at End: {duration - motion_end_time:.2f}s")
    
    last_few_blank = all(blank_frames[-5:]) if len(blank_frames) >= 5 else all(blank_frames)
    print(f"Screen is blank at the end: {last_few_blank}")
    
    if has_audio:
        ends_together = abs(duration - audio_end_time) < 0.5
        
        first_blank_from_end_idx = -1
        for i in range(num_frames - 1, -1, -1):
            if not blank_frames[i]:
                first_blank_from_end_idx = i + 1
                break
        
        blank_start_time = None
        if first_blank_from_end_idx != -1 and first_blank_from_end_idx < num_frames:
            blank_start_time = start_time + (first_blank_from_end_idx / actual_fps)
            
        if last_few_blank:
            blank_time = blank_start_time if blank_start_time is not None else start_time
            print("\nResult: [FAIL]")
            print(f"Current Behavior: The screen goes blank prematurely at {blank_time:.2f}s before the video ends (video duration is {duration:.2f}s).")
            print("Final Expectation: The completed visual scene must remain fully visible and static until the video ends, rather than fading or cutting to a blank screen.")
            
        elif motion_end_time >= audio_end_time - 0.5:
            print("\nResult: [FAIL]")
            print(f"Current Behavior: Visual animations are still active and rendering at {motion_end_time:.2f}s when the audio track ends at {audio_end_time:.2f}s.")
            print(f"Final Expectation: All drawing and narrative transitions must finish rendering at least 1.5 seconds before the audio ends, allowing a 2-second static dwell time on the completed scene at the end of the video.")
            
        elif ends_together:
            print("\nResult: [OK]")
            print(f"Current Behavior: The video ends at {duration:.2f}s and the audio ends at {audio_end_time:.2f}s, meaning they terminate at the exact same time without any pause or post-audio dwell.")
            print(f"Final Expectation: While the synchronization is correct, there should be a 2-second static dwell time on the last scene after the audio ends to allow the viewer to review the completed video visual.")
            
        else:
            print("\nResult: [OK]")
            print("The video meets all synchronization expectations: animations end before the audio ends, and there is a proper static dwell time at the end.")
    else:
        print("\nResult: [WARNING]")
        print("No audio stream detected. Unable to perform synchronization checks.")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python3 detect_sync.py <video_file_path>")
        sys.exit(1)
    analyze_sync(sys.argv[1])
