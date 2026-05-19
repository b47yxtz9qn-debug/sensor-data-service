from fastapi import FastAPI, APIRouter
from fastapi.responses import JSONResponse
from typing import Callable, List

from core.constants import STATUS_OK, REQUEST_MODE_GET


class Backend:
    """FastAPI 应用基类，提供路由注册、健康检查等通用能力。"""

    def __init__(self, name: str, domain: str = "0.0.0.0", port: int = 0):
        self.name = name
        self.port = port
        self.domain = domain
        self.router = APIRouter()
        self._register_base_routes()

    def _register_base_routes(self):
        
        self.register("health", self.health_check, [REQUEST_MODE_GET])

    def create_app(self, **kwargs) -> FastAPI:
        """创建 FastAPI 实例，自动挂载基础路由。子类可传入 lifespan 等参数。"""
        app = FastAPI(title=self.name, **kwargs)
        app.include_router(self.router)
        return app

    def register(self, name: str, func: Callable, methods: List[str]):
        """注册一个 API 路由：register('task/{id}', handler, ['GET']) → /api/task/{id}"""
        path = f"/api/{name}"
        for method in methods:
            self.router.add_api_route(path, func, methods=[method])

    @staticmethod
    def health_check():
        return JSONResponse({"status": STATUS_OK, "message": "OK"})
