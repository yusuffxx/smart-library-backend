import asyncio
from contextlib import asynccontextmanager
from typing import List, Dict, Any, Tuple, Optional
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.database import init_db
from app.state_machine import LibraryStateManager, DeskState
from app.timer_engine import AsyncDeskTimerEngine
from app.debounce import VisionDebounceFilter
from app.notification_service import NotificationBroadcastService
from app.websocket_manager import WebSocketConnectionManager
from app.analytics_engine import OccupancyAnalyticsEngine
from app.vision_bridge import VisionPipelineBridge, VisionFramePayload
from app.frontend_adapter import FrontendLiveEngine
from app.schemas import (
    VisionEventPayload,
    DeskStatusResponse,
    AlertNotificationPayload,
    LibraryStatsResponse,
)

state_manager = LibraryStateManager(total_desks=5)
notification_service = NotificationBroadcastService(max_history=50)
ws_manager = WebSocketConnectionManager()
live_ws_manager = WebSocketConnectionManager()
analytics_engine = OccupancyAnalyticsEngine()
vision_bridge = VisionPipelineBridge()
frontend_engine = FrontendLiveEngine(limit_sec=1800, grace_absent=12.0, grace_present=4.0)

notification_service.register_ws_broadcaster(ws_manager.broadcast_json)

timer_engine = AsyncDeskTimerEngine(
    state_manager=state_manager,
    notification_service=notification_service,
    warning_seconds=1200,
    release_seconds=1800,
)
debounce_filter = VisionDebounceFilter(state_manager, timer_engine, grace_window_seconds=15.0)


class PolygonConfigRequest(BaseModel):
    polygons: Dict[int, List[Tuple[float, float]]]


class FrontendDesksConfigRequest(BaseModel):
    desks: List[Dict[str, Any]]
    limit: Optional[int] = None
    image_size: Optional[List[int]] = None


async def _live_broadcast_loop():
    while True:
        try:
            if live_ws_manager.active_connections:
                payload = frontend_engine.get_live_payload()
                await live_ws_manager.broadcast_json(payload)
        except Exception:
            pass
        await asyncio.sleep(1.0)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    broadcast_task = asyncio.create_task(_live_broadcast_loop())
    yield
    broadcast_task.cancel()
    for desk_id in range(1, 6):
        timer_engine.cancel_timer(desk_id)


app = FastAPI(
    title="Smart Library Desk Occupancy API",
    description="Akıllı Kütüphane Doluluk ve Otomatik Durum Yönetim Sistemi",
    version="1.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.websocket("/ws/live")
async def websocket_live_endpoint(websocket: WebSocket):
    await live_ws_manager.connect(websocket)
    try:
        await websocket.send_json(frontend_engine.get_live_payload())
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        live_ws_manager.disconnect(websocket)


@app.websocket("/ws/alerts")
async def websocket_alerts_endpoint(websocket: WebSocket):
    await ws_manager.connect(websocket)
    try:
        initial_desks = [d.model_dump(mode="json") for d in await get_all_desks()]
        await websocket.send_json({"event": "INITIAL_STATE", "data": initial_desks})
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)


@app.post("/api/vision/detections", tags=["Vision"])
async def receive_vision_frame(frame: VisionFramePayload):
    frontend_engine.process_detections(frame.model_dump())
    if live_ws_manager.active_connections:
        await live_ws_manager.broadcast_json(frontend_engine.get_live_payload())

    mapped_desks = vision_bridge.map_frame_to_desks(frame)
    updated_desks = []

    for desk_id, info in mapped_desks.items():
        if desk_id in state_manager.desks:
            old_state = state_manager.desks[desk_id].state.value
            debounce_filter.process_vision_signal(desk_id, info["person_detected"])
            desk = state_manager.desks[desk_id]

            if desk.state.value != old_state:
                updated_desks.append(desk_id)
                await ws_manager.broadcast_json({
                    "event": "DESK_UPDATE",
                    "data": {
                        "desk_id": desk_id,
                        "state": desk.state.value,
                        "detected_items": info["items"],
                        "last_state_change": desk.last_state_change.isoformat(),
                    },
                })

    return {
        "status": "processed",
        "frame_index": frame.frame_index,
        "updated_desks": updated_desks,
        "desk_mapping": mapped_desks,
    }


@app.post("/api/vision/event", tags=["Vision"])
async def receive_vision_event(payload: VisionEventPayload):
    old_state = state_manager.desks[payload.desk_id].state.value
    debounce_filter.process_vision_signal(payload.desk_id, payload.person_detected)
    desk = state_manager.desks[payload.desk_id]

    if desk.state.value != old_state:
        await ws_manager.broadcast_json({
            "event": "DESK_UPDATE",
            "data": {
                "desk_id": payload.desk_id,
                "state": desk.state.value,
                "last_state_change": desk.last_state_change.isoformat(),
            },
        })

    return {
        "status": "received",
        "desk_id": payload.desk_id,
        "current_state": desk.state.value,
    }


@app.get("/api/desks/config", tags=["Frontend"])
async def get_desks_config():
    return frontend_engine.get_config()


@app.post("/api/desks/config", tags=["Frontend"])
async def save_desks_config(payload: FrontendDesksConfigRequest):
    frontend_engine.update_config(
        desks=payload.desks,
        limit=payload.limit,
        image_size=payload.image_size,
    )
    return {"ok": True, "count": len(payload.desks)}


@app.get("/api/live", tags=["Frontend"])
async def get_live_state():
    return frontend_engine.get_live_payload()


@app.post("/api/desks/{desk_id}/reset", tags=["Frontend"])
async def reset_desk_by_staff(desk_id: int):
    success = frontend_engine.reset_desk(desk_id)
    if not success:
        raise HTTPException(status_code=404, detail="Masa bulunamadı.")
    if live_ws_manager.active_connections:
        await live_ws_manager.broadcast_json(frontend_engine.get_live_payload())
    return {"ok": True, "desk_id": desk_id}


@app.get("/api/stats/history", tags=["Frontend"])
async def get_stats_history(minutes: int = 60):
    return frontend_engine.get_history(minutes=minutes)


@app.post("/api/desks/polygons", tags=["Vision"])
async def update_desk_polygons(config: PolygonConfigRequest):
    vision_bridge.update_desk_polygons(config.polygons)
    return {"status": "polygons_updated", "active_polygons": vision_bridge.desk_polygons}


@app.get("/api/desks", response_model=List[DeskStatusResponse], tags=["Dashboard"])
async def get_all_desks():
    result = []
    for desk_id, desk in state_manager.desks.items():
        result.append(
            DeskStatusResponse(
                desk_id=desk_id,
                state=desk.state,
                last_state_change=desk.last_state_change,
                away_since=desk.away_since,
                remaining_seconds=timer_engine.get_remaining_seconds(desk_id),
            )
        )
    return result


@app.get("/api/alerts", response_model=List[AlertNotificationPayload], tags=["Notifications"])
async def get_active_alerts(only_unacknowledged: bool = False):
    return notification_service.get_recent_alerts(only_unacknowledged=only_unacknowledged)


@app.post("/api/alerts/{alert_id}/acknowledge", tags=["Notifications"])
async def acknowledge_alert(alert_id: str):
    success = notification_service.acknowledge_alert(alert_id)
    if not success:
        raise HTTPException(status_code=404, detail="Bildirim bulunamadı.")
    return {"status": "acknowledged", "alert_id": alert_id}


@app.get("/api/stats", response_model=LibraryStatsResponse, tags=["Dashboard"])
async def get_library_stats():
    desks_list = await get_all_desks()
    occupied = sum(1 for d in desks_list if d.state == DeskState.OCCUPIED)
    vacant = sum(1 for d in desks_list if d.state in (DeskState.VACANT, DeskState.VACANT_30MIN))
    away = sum(1 for d in desks_list if d.state == DeskState.AWAY_20MIN)
    alerted = sum(1 for d in desks_list if d.state == DeskState.ALERTED_DESK)

    return LibraryStatsResponse(
        total_desks=5,
        occupied_count=occupied,
        vacant_count=vacant,
        away_count=away,
        alerted_count=alerted,
        desks=desks_list,
    )


@app.get("/api/analytics", response_model=Dict[str, Any], tags=["Analytics"])
async def get_occupancy_analytics():
    return analytics_engine.get_analytics_summary()