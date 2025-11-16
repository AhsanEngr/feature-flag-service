from fastapi import FastAPI
from app.routes.admin import router as admin_router
from app.routes.eval import router as eval_router

app = FastAPI()

@app.get("/health")
def health():
    return {"status": "ok"}

app.include_router(admin_router, prefix="/v1")
app.include_router(eval_router, prefix="/v1")

