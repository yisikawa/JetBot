# JetBot

NVIDIA JetBot (Jetson Nano, L4T R32.5.1) running the official [NVIDIA-AI-IOT/jetbot](https://github.com/NVIDIA-AI-IOT/jetbot) v0.4.3 Docker stack.

## jetbot_control

A lightweight web frontend for driving the robot, in [jetbot_control/](jetbot_control/):

- `server.py` — Tornado WebSocket server (runs inside the `jetbot_jupyter` container, uses `jetbot.Robot` directly; no extra dependencies since Tornado and OpenCV ship with the container). Also serves an MJPEG camera stream (`jetbot.Camera`, 640x480 @ 15fps) at `/stream` if a camera is present.
- `static/index.html` — Browser control UI: live camera feed, on-screen D-pad, arrow key / WASD support, speed slider.

### Running

Copy this directory to the device (e.g. `~/jetbot_control`, mounted into the container at `/workspace/jetbot_control`), then:

```bash
sudo docker exec -d jetbot_jupyter bash -c 'cd /workspace/jetbot_control && python3 -u server.py > server.log 2>&1'
```

Open `http://<jetbot-ip>:8080/` in a browser. The container runs in `--network host` mode, so no port publishing is needed.

### Safety

- Releasing a button/key sends `stop`.
- A watchdog stops the motors if no keep-alive command arrives within 0.8s while moving.
- Closing the WebSocket (tab closed, network drop) stops the motors immediately.

Note: don't drive the robot, or use the camera, from a Jupyter notebook at the same time — `Robot()` contends for the same I2C motor driver, and `nvargus-daemon` only allows one `Camera()`/`CaptureSession` client at a time (a stuck Jupyter kernel holding the camera will make `/stream` fail with `AlreadyAllocated`).
