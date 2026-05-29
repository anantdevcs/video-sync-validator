---
name: video-sync-validator
description: "Tests if a video file is correctly synchronized, ensuring that the screen doesn't go blank during audio playback, that animations stop before the audio ends, and that a dwell time is present."
---

# Video Synchronization Validator Skill

This skill allows agents and developers to test if a rendered video file (e.g. from Remotion or other tools) is correctly synchronized with its audio stream, using frame-by-frame analysis of visual motion, blank screen detection, and audio amplitude tracking.

## Core Synchronization Rules

The synchronization check analyzes the last few seconds of the video using the following criteria:

1.  **Dwell Time Check**: If the video and audio end together exactly (within 0.5s), the synchronization is functionally OK, but we recommend adding a 2-second dwell time so the final scene is readable.
2.  **Blank Screen Fail**: If the last scene has audio playing but the screen is blank (e.g., solid color / black), this is a **FAIL**.
3.  **Active Animation Fail**: If the scene is still animating (motion is detected) when or after the audio ends, this is a **FAIL**.
4.  **Audio Cutoff Fail**: If the rendered video duration is shorter than the expected audio duration from `timestamps.json` by more than 0.5s, indicating early truncation of narration, this is a **FAIL**.
5.  **Intermediate Blank Fail**: If the screen remains blank (solid background color) for a continuous duration of 1.0 second or more during active video playback between scenes, this is a **FAIL**.

## Usage

You can run the verification script on any video file:

```bash
python3 /home/anant/.gemini/skills/video-sync-validator/scripts/detect_sync.py <video_file_path>
```

## Expectations vs. Failures

When a test runs, it compares the current behavior to final expectations:

- **Blank Screen Failures**:
  - *Current Behavior*: The screen goes blank prematurely while the audio track is still actively playing.
  - *Final Expectation*: The completed visual scene must remain fully visible and static for a 2-second dwell time after the audio ends.
- **Active Animation Failures**:
  - *Current Behavior*: Visual animations are still active and rendering when the audio track ends.
  - *Final Expectation*: All drawing and narrative transitions must finish rendering at least 1.5 seconds before the audio ends, allowing a 2-second static dwell time on the completed scene.

## Internal Components

- **`scripts/detect_sync.py`**: A lightweight Python script that extracts and analyzes raw video frames and audio samples from the end of the video using `ffmpeg` and `ffprobe`.
