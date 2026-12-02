from fastapi import FastAPI, Request
from bot_app import bot, dp, init_db

app = FastAPI()

@app.post("/api/index")
async def webhook(request: Request):
    update_dict = await request.json()
    init_db()
    await dp.feed_raw_update(bot, update_dict)
    return "OK"

@app.get("/api/index")
async def health():
    return "Cosmic Casino Bot is alive"
