"""FastAPI entrypoint for WearFlow."""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend.agent import WorkflowAgent
from backend.scheduler import TemporalScheduler
from backend.state_manager import StateManager


load_dotenv()
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class ChatRequest(BaseModel):
    text: str


class SpeedRequest(BaseModel):
    speed: float


@asynccontextmanager
async def lifespan(app: FastAPI):
    manager = StateManager()
    agent = WorkflowAgent(manager)
    scheduler = TemporalScheduler(
        manager,
        interval=float(os.getenv("WEARFLOW_SCHEDULER_INTERVAL", "0.5")),
    )
    app.state.manager = manager
    app.state.agent = agent
    app.state.scheduler = scheduler
    scheduler.start()
    logger.info("WearFlow backend ready")
    yield
    await scheduler.stop()
    manager.db.close()


app = FastAPI(title="WearFlow", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def _agent() -> WorkflowAgent:
    return app.state.agent


@app.get("/api/state")
async def get_state() -> dict[str, Any]:
    return _agent().snapshot()


@app.post("/api/chat")
async def chat(request: ChatRequest) -> dict[str, Any]:
    agent = _agent()
    reply = agent.handle_text(request.text)
    return {"reply": reply, **agent.snapshot()}


@app.post("/api/scenario/{domain}")
async def create_scenario(domain: str) -> dict[str, Any]:
    agent = _agent()
    reply = agent.create_scenario(domain)
    return {"reply": reply, **agent.snapshot()}


@app.post("/api/control/{action}")
async def control(action: str) -> dict[str, Any]:
    manager = _agent().manager
    reply = ""
    if action == "start":
        reply = "开始执行。" if manager.start_workflow() else "当前没有可开始的 Workflow。"
    elif action == "pause":
        reply = "已暂停。" if manager.pause_workflow() else "当前没有正在运行的 Workflow。"
    elif action == "resume":
        reply = "已继续。" if manager.resume_workflow() else "当前没有已暂停的 Workflow。"
    elif action == "skip":
        reply = "已跳过。" if manager.skip_current_task() else "当前没有可跳过的任务。"
    elif action == "complete":
        reply = "已标记完成。" if manager.complete_current_task() else "当前没有可完成的任务。"
    elif action == "cancel":
        reply = "已取消当前 Workflow。" if manager.cancel_workflow() else "当前没有可取消的 Workflow。"
    else:
        reply = f"未知控制动作：{action}"
    manager.add_agent_message(reply)
    return {"reply": reply, **_agent().snapshot()}


@app.post("/api/speed")
async def set_speed(request: SpeedRequest) -> dict[str, Any]:
    manager = _agent().manager
    manager.set_speed(request.speed)
    return _agent().snapshot()


@app.get("/api/events")
async def get_events() -> dict[str, Any]:
    manager = _agent().manager
    return {"events": manager.db.get_events(200)}


@app.get("/api/messages")
async def get_messages() -> dict[str, Any]:
    manager = _agent().manager
    return {"messages": manager.db.get_messages(100)}


frontend_dir = Path(__file__).resolve().parents[1] / "frontend"
app.mount("/", StaticFiles(directory=str(frontend_dir), html=True), name="frontend")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "backend.main:app",
        host=os.getenv("WEARFLOW_HOST", "127.0.0.1"),
        port=int(os.getenv("WEARFLOW_PORT", "8000")),
        reload=False,
    )
