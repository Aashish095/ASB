from app.api.router import api_router
from app.core.application import create_app

app = create_app()

__all__ = ["app", "create_app", "api_router"]
