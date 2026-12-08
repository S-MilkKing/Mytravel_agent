"""所有高德 MCP 入口使用同一启动命令和确定的会话生命周期。"""
import asyncio
import json
import shutil
import sys
import sysconfig
from contextlib import asynccontextmanager
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def amap_command():
    scripts = sysconfig.get_path("scripts")
    runner = shutil.which("uvx", path=scripts) or shutil.which("uvx")
    if not runner:
        raise FileNotFoundError(f"找不到 uvx；请在 {Path(sys.executable).parent} 对应环境安装 uv")
    return [runner, "--with", "pydantic==2.11.10", "--with", "mcp==1.8.1", "amap-mcp-server==0.1.11"]


def run_stdio(coro):
    factory = asyncio.ProactorEventLoop if sys.platform == "win32" else None
    with asyncio.Runner(loop_factory=factory) as runner:
        return runner.run(coro)


@asynccontextmanager
async def amap_session(command, env):
    params = StdioServerParameters(command=command[0], args=command[1:], env=env)
    async with stdio_client(params) as streams, ClientSession(*streams) as session:
        await session.initialize()
        yield session


def decode_tool_result(result):
    if not result.content:
        raise RuntimeError("高德 MCP 没有返回内容")
    text = getattr(result.content[0], "text", None)
    if result.isError or text is None:
        raise RuntimeError("高德 MCP 工具调用失败")
    return json.loads(text)
