import json
import os
import time

import tornado.ioloop
import tornado.web
import tornado.websocket

from jetbot import Robot

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")

WATCHDOG_TIMEOUT = 0.8  # seconds without a keep-alive command -> auto stop
WATCHDOG_INTERVAL_MS = 200

robot = Robot()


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


def make_app():
    return tornado.web.Application([
        (r"/ws", ControlWebSocket),
        (r"/", MainHandler),
    ])


if __name__ == "__main__":
    app = make_app()
    app.listen(8080)
    tornado.ioloop.PeriodicCallback(watchdog, WATCHDOG_INTERVAL_MS).start()
    print("JetBot control server listening on :8080")
    tornado.ioloop.IOLoop.current().start()
