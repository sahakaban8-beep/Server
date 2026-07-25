import asyncio
import logging
import tempfile
from pathlib import Path

from config import settings

logger = logging.getLogger("bridge.agent")


class AgentHandler:
    def __init__(self):
        self.opencode_cmd = settings.OPENCODE_CMD
        self.timeout = settings.OPENCODE_TIMEOUT
        self.max_retries = settings.OPENCODE_MAX_RETRIES
        self.workspace = settings.WORKSPACE
        self.primary_model = settings.PRIMARY_MODEL
        self.fallback_model = settings.FALLBACK_MODEL

    async def _run_opencode(
        self, prompt: str, model: str, cwd: Path | None = None
    ) -> str:
        prompt_file = Path(tempfile.mktemp(suffix=".txt"))
        try:
            prompt_file.write_text(prompt, encoding="utf-8")
            cmd = f'{self.opencode_cmd} run "{prompt_file}" --model "{model}"'

            logger.info("Running opencode (model=%s, timeout=%ds)", model, self.timeout)

            proc = await asyncio.create_subprocess_shell(
                cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=cwd or self.workspace,
            )

            try:
                stdout, stderr = await asyncio.wait_for(
                    proc.communicate(), timeout=self.timeout
                )
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()
                logger.warning("Opencode timed out after %ds (model=%s)", self.timeout, model)
                return "Timed out waiting for OpenCode response."

            output = stdout.decode("utf-8", errors="replace").strip()
            err = stderr.decode("utf-8", errors="replace").strip()

            if err:
                logger.warning("Opencode stderr (model=%s): %s", model, err[:500])

            if "400" in output or "400" in err:
                logger.error("HTTP 400 error with model=%s. Check API key and model name.", model)
                return f"API Error (400) with model '{model}'. Check configuration."

            lines = output.split("\n")
            filtered = [l for l in lines if "build ·" not in l and l.strip()]
            result = "\n".join(filtered).strip()

            if err and "error" in err.lower():
                result += f"\n\nSTDERR:\n{err[:2000]}"
            return result or "(empty response)"
        finally:
            try:
                prompt_file.unlink(missing_ok=True)
            except Exception:
                pass

    async def run_opencode(self, prompt: str, cwd: Path | None = None) -> str:
        last_error = ""
        models_to_try = [self.primary_model]
        if self.fallback_model:
            models_to_try.append(self.fallback_model)

        for attempt, model in enumerate(models_to_try):
            for retry in range(self.max_retries + 1):
                try:
                    result = await self._run_opencode(prompt, model, cwd)
                    if result and "API Error (400)" not in result and "Timed out" not in result:
                        return result
                    if "API Error (400)" in result:
                        last_error = result
                        break
                    last_error = result
                except Exception as e:
                    last_error = str(e)
                    logger.exception("Attempt %d/%d failed (model=%s)", retry + 1, self.max_retries + 1, model)

                if retry < self.max_retries:
                    wait = 2 ** retry
                    logger.info("Retrying in %ds (attempt %d/%d, model=%s)", wait, retry + 2, self.max_retries + 1, model)
                    await asyncio.sleep(wait)

        logger.error("All models exhausted. Last error: %s", last_error)
        return f"All AI models failed. Last error: {last_error}"

    async def execute(self, command: str) -> str:
        return await self.run_opencode(command)

    async def execute_in_project(self, project_name: str, command: str) -> str:
        project_path = settings.PROJECTS.get(project_name)
        if not project_path:
            return f"Project '{project_name}' not found."
        if not project_path.exists():
            return f"Project path '{project_path}' does not exist."
        full_prompt = f"In the project {project_name} at {project_path}, {command}"
        return await self.run_opencode(full_prompt, cwd=project_path)

    async def list_projects(self) -> str:
        lines = ["Available projects:"]
        for name, path in settings.PROJECTS.items():
            exists = "exists" if path.exists() else "not found"
            lines.append(f"  {name} -> {path} ({exists})")
        return "\n".join(lines)

    async def health(self) -> str:
        try:
            proc = await asyncio.create_subprocess_shell(
                f"{self.opencode_cmd} --version",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=10)
            version = stdout.decode("utf-8", errors="replace").strip()
            if version:
                return f"opencode {version}"
            return "opencode: unknown version"
        except Exception as e:
            return f"opencode: {e}"

    async def run_shell(self, cmd: str) -> str:
        proc = await asyncio.create_subprocess_shell(
            cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=self.workspace,
        )
        try:
            stdout, stderr = await asyncio.wait_for(
                proc.communicate(), timeout=30
            )
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            return "Command timed out."
        output = stdout.decode("utf-8", errors="replace").strip()
        err = stderr.decode("utf-8", errors="replace").strip()
        if err:
            output += f"\n\nSTDERR:\n{err[:2000]}"
        return output or "(empty output)"
