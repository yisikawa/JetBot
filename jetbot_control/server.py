import json
import os
import time

import cv2
import tornado.gen
import tornado.ioloop
import tornado.iostream
import tornado.web
import tornado.websocket

from jetbot import Robot

try:
    from jetbot import Camera
except ImportError:
    Camera = None

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")

WATCHDOG_TIMEOUT = 0.8  # seconds without a keep-alive command -> auto stop
WATCHDOG_INTERVAL_MS = 200

STREAM_WIDTH = 640
STREAM_HEIGHT = 480
STREAM_FPS = 15
JPEG_QUALITY = 70

robot = Robot()

frame_state = {"bytes": None, "version": 0}
camera = None

if Camera is not None:
    try:
        camera = Camera.instance(width=STREAM_WIDTH, height=STREAM_HEIGHT, fps=STREAM_FPS)

        def _on_camera_frame(change):
            ok, jpg = cv2.imencode(".jpg", change["new"], [int(cv2.IMWRITE_JPEG_QUALITY), JPEG_QUALITY])
            if ok:
                frame_state["bytes"] = jpg.tobytes()
                frame_state["version"] += 1

        camera.observe(_on_camera_frame, names="value")
        print("camera stream ready")
    except Exception as e:
        camera = None
        print("camera unavailable:", e)


class ControlWebSocket(tornado.websocket.WebSocketHandler):
    clients = set()

    def check_origin(self, origin):
        return True

    def open(self):
        ControlWebSocket.clients.add(self)
        self.last_cmd_time = time.time()
        self.moving = False
        print("client connected:", self.request.remote_ip)

    def on_message(self, message):
        try:
            data = json.loads(message)
        except (ValueError, TypeError):
            return

        cmd = data.get("cmd")
        try:
            speed = float(data.get("speed", 0.4))
        except (TypeError, ValueError):
            speed = 0.4
        speed = max(0.0, min(1.0, speed))

        self.last_cmd_time = time.time()

        if cmd == "forward":
            robot.forward(speed)
            self.moving = True
        elif cmd == "backward":
            robot.backward(speed)
            self.moving = True
        elif cmd == "left":
            robot.left(speed)
            self.moving = True
        elif cmd == "right":
            robot.right(speed)
            self.moving = True
        elif cmd == "stop":
            robot.stop()
            self.moving = False

    def on_close(self):
        ControlWebSocket.clients.discard(self)
        robot.stop()
        print("client disconnected -> stop")


def watchdog():
    now = time.time()
    for c in list(ControlWebSocket.clients):
        if c.moving and now - c.last_cmd_time > WATCHDOG_TIMEOUT:
            robot.stop()
            c.moving = False
            print("watchdog: no keep-alive -> stop")


class MainHandler(tornado.web.RequestHandler):
    def get(self):
        with open(os.path.join(STATIC_DIR, "index.html"), "r", encoding="utf-8") as f:
            self.set_header("Content-Type", "text/html; charset=utf-8")
            self.write(f.read())


class StreamHandler(tornado.web.RequestHandler):
    async def get(self):
        if camera is None:
            self.set_status(503)
            self.write("camera unavailable")
            return

        self.set_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        self.set_header("Cache-Control", "no-cache, private")
        self.set_header("Pragma", "no-cache")

        last_version = -1
        try:
            while True:
                if frame_state["version"] != last_version and frame_state["bytes"]:
                    last_version = frame_state["version"]
                    jpg = frame_state["bytes"]
                    self.write(b"--frame\r\n")
                    self.write(b"Content-Type: image/jpeg\r\n")
                    self.write(("Content-Length: %d\r\n\r\n" % len(jpg)).encode())
                    self.write(jpg)
                    self.write(b"\r\n")
                    await self.flush()
                await tornado.gen.sleep(1.0 / STREAM_FPS)
        except tornado.iostream.StreamClosedError:
            pass


def make_app():
    return tornado.web.Application([
        (r"/ws", ControlWebSocket),
        (r"/stream", StreamHandler),
        (r"/", MainHandler),
    ])


if __name__ == "__main__":
    app = make_app()
    app.listen(8080)
    tornado.ioloop.PeriodicCallback(watchdog, WATCHDOG_INTERVAL_MS).start()
    print("JetBot control server listening on :8080")
    tornado.ioloop.IOLoop.current().start()
