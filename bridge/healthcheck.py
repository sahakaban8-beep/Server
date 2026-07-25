import asyncio
import json
import logging
from datetime import datetime, timezone

from config import settings

logger = logging.getLogger("bridge.healthcheck")

RESPONSE_HTML = """\
<!DOCTYPE html>
<html>
<head><title>Bridge Health</title></head>
<body>
<h1>Bridge Status</h1>
<pre>{}</pre>
</body>
</html>"""


class HealthServer:
    def __init__(self, agent, host: str = "127.0.0.1", port: int = 8080):
        self.agent = agent
        self.host = host
        self.port = port
        self._server = None

    async def start(self):
        self._server = await asyncio.start_server(
            self._handle, self.host, self.port
        )
        logger.info("Healthcheck server listening on %s:%d", self.host, self.port)

    async def stop(self):
        if self._server:
            self._server.close()
            await self._server.wait_closed()
            logger.info("Healthcheck server stopped.")

    async def _handle(self, reader, writer):
        try:
            data = await asyncio.wait_for(reader.read(4096), timeout=5)
            request = data.decode("utf-8", errors="replace")
            path = request.split(" ")[1] if len(request.split(" ")) > 1 else "/"

            if path == "/health":
                body = await self._health_json()
                status = "200 OK"
                content_type = "application/json"
            else:
                body = await self._health_text()
                status = "200 OK"
                content_type = "text/html; charset=utf-8"

            response = (
                f"HTTP/1.1 {status}\r\n"
                f"Content-Type: {content_type}\r\n"
                f"Content-Length: {len(body.encode())}\r\n"
                f"Connection: close\r\n\r\n"
                f"{body}"
            )
            writer.write(response.encode())
        except Exception as e:
            logger.error("Healthcheck error: %s", e)
        finally:
            try:
                writer.close()
            except Exception:
                pass

    async def _health_json(self) -> str:
        oc_version = await self.agent.health()
        data = {
            "status": "ok",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "opencode": oc_version,
            "projects": {name: str(path) for name, path in settings.PROJECTS.items()},
        }
        return json.dumps(data, indent=2)

    async def _health_text(self) -> str:
        now = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S")
        oc = await self.agent.health()
        lines = [
            f"Timestamp:  {now}",
            f"Status:     OK",
            f"OpenCode:   {oc}",
        ]
        for name, path in settings.PROJECTS.items():
            flag = "exists" if path.exists() else "missing"
            lines.append(f"Project {name}: {flag}")
        return RESPONSE_HTML.format("\n".join(lines))
