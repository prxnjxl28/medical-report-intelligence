from fastapi import FastAPI

app = FastAPI(title="Medical Report Intelligence API")

@app.get("/")
def read_root():
    return {"status": "healthy"}