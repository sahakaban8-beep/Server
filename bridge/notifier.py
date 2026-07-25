import asyncio
from datetime import datetime

from config import settings


class Notifier:
    def __init__(self, bot, agent):
        self.bot = bot
        self.agent = agent
        self.admin_id = settings.ADMIN_ID
        self._task: asyncio.Task | None = None

    async def send(self, text: str):
        if not self.admin_id:
            return
        try:
            await self.bot.send_message(self.admin_id, text)
        except Exception as e:
            print(f"Notify error: {e}")

    async def start_background_monitor(self):
        self._task = asyncio.create_task(self._monitor_loop())

    async def stop(self):
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    async def _monitor_loop(self):
        interval = max(settings.NOTIFY_INTERVAL_SEC, 60)
        while True:
            try:
                parts = [f"[ {datetime.now():%Y-%m-%d %H:%M} ]"]

                bridge = await self._check_bridge_service()
                parts.append(bridge)

                cpu = await self._check_cpu()
                parts.append(cpu)

                mem = await self._check_memory()
                parts.append(mem)

                disk = await self._check_disk()
                parts.append(disk)

                projects = await self._check_projects()
                parts.append(projects)

                zt = await self._check_zerotier()
                parts.append(zt)

                oc = await self._check_opencode_cli()
                parts.append(oc)

                top_procs = await self._check_processes()
                parts.append(top_procs)

                await self.send("\n".join(parts))
            except Exception as e:
                print(f"Monitor error: {e}")
            await asyncio.sleep(interval)

    async def _run(self, cmd: str) -> str | None:
        try:
            return await self.agent.run_shell(cmd)
        except Exception as e:
            return f"[error] {e}"

    async def _check_bridge_service(self) -> str:
        result = await self._run(
            "systemctl is-active bridge.service 2>/dev/null || echo inactive"
        )
        if result and "inactive" in result.lower():
            return "[BRIDGE] DOWN!"
        return "[BRIDGE] OK"

    async def _check_cpu(self) -> str:
        result = await self._run(
            r"top -bn1 2>/dev/null | grep 'Cpu(s)' | awk '{print $2+$4}'"
        )
        if result:
            try:
                usage = float(result.strip())
                return f"[CPU] {usage:.1f}%"
            except ValueError:
                pass
        fallback = await self._run(r"cat /proc/loadavg | awk '{print $1, $2, $3}'")
        if fallback:
            return f"[CPU] load: {fallback.strip()}"
        return "[CPU] N/A"

    async def _check_memory(self) -> str:
        result = await self._run(
            r"free -h | awk 'NR==2{print $3 \"/\" $2 \" (\" $3/$2*100 \"%)\"}'"
        )
        if result:
            return f"[RAM] {result.strip()}"
        return "[RAM] N/A"

    async def _check_disk(self) -> str:
        result = await self._run(
            r"df -h / | awk 'NR==2{print $3 \"/\" $2 \" (\" $5 \")\"}'"
        )
        if result:
            return f"[DISK] {result.strip()}"
        return "[DISK] N/A"

    async def _check_zerotier(self) -> str:
        result = await self._run("zerotier-cli status 2>/dev/null")
        if result and "ONLINE" in result:
            return f"[ZT] {result.strip()}"
        svc = await self._run(
            "systemctl is-active zerotier-one 2>/dev/null || echo inactive"
        )
        if svc and "inactive" in svc.lower():
            return "[ZT] DOWN!"
        return "[ZT] unknown"

    async def _check_opencode_cli(self) -> str:
        result = await self._run("command -v opencode 2>/dev/null && opencode --version 2>/dev/null || echo not_found")
        if result and "not_found" not in result:
            version = result.strip().split("\n")[-1][:60]
            return f"[OC] {version}"
        return "[OC] NOT FOUND"

    async def _check_projects(self) -> str:
        lines = []
        for name, path in settings.PROJECTS.items():
            exists = await self._run(f"test -d '{path}' && echo yes || echo no")
            if exists and "yes" in exists:
                proc = await self._run(
                    f"ps aux | grep -v grep | grep -i '{name}' | awk '{{print $2}}' | head -3"
                )
                if proc and proc.strip():
                    lines.append(f"  {name} - RUNNING (PIDs: {proc.strip()})")
                else:
                    lines.append(f"  {name} - IDLE")
            else:
                lines.append(f"  {name} - MISSING")
        if not lines:
            return "[PROJ] none"
        return "[PROJ]\n" + "\n".join(lines)

    async def _check_processes(self) -> str:
        result = await self._run(
            r"ps aux --sort=-%mem 2>/dev/null | head -6 | awk 'NR>1{printf \"  PID:%-6s %-30s %s%%\n\", $2, $11, $4}'"
        )
        if result and result.strip():
            return "[TOP]\n" + result.strip()
        return "[TOP] N/A"
