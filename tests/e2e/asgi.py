"""The real ASGI application (HTTP and WebSocket) on uvicorn, for browser tests."""
import threading
import time

import uvicorn
from django.contrib.staticfiles.handlers import ASGIStaticFilesHandler


class Server:
    def __init__(self, port=0):
        from config.asgi import application

        config = uvicorn.Config(ASGIStaticFilesHandler(application), host="127.0.0.1", port=port,
                                log_level="warning", lifespan="off", ws="websockets-sansio")
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    def start(self):
        self.thread.start()
        deadline = time.monotonic() + 10
        while not self.server.started:
            if time.monotonic() > deadline or not self.thread.is_alive():
                raise RuntimeError("uvicorn did not start")
            time.sleep(0.05)
        self.port = self.server.servers[0].sockets[0].getsockname()[1]
        self.url = f"http://127.0.0.1:{self.port}"
        return self

    def stop(self):
        self.server.should_exit = True
        self.thread.join(10)
