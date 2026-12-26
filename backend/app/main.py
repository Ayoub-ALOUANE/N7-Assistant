from fastapi import FastAPI

from app.api.routes import router

app = FastAPI(title="N7-Assistant API", version="0.1.0")
app.include_router(router)

from app.api.voice import router as voice_router
app.include_router(voice_router)
