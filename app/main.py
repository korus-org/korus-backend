from fastapi import FastAPI

app = FastAPI(title="korus-backend")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
