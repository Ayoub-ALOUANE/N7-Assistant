from fastapi import FastAPI

from app.api.auth import router as auth_router
from app.api.routes import router

app = FastAPI(title="N7-Assistant API", version="0.1.0")
app.include_router(auth_router)
app.include_router(router)
