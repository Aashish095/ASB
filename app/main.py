import uvicorn

from app.core.application import create_app
from app.core.logging import logger

app = create_app()

if __name__ == "__main__":
    logger.info("Starting Scheme Builder API on 0.0.0.0:8000")
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        log_level="info",
    )