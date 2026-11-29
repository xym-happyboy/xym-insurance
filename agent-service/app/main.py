import asyncio
import selectors
import sys
import warnings
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

# Windows 下 psycopg 的异步连接池不支持 ProactorEventLoop，必须使用 SelectorEventLoop
if sys.platform == "win32":
    policy = getattr(asyncio, "WindowsSelectorEventLoopPolicy", None)
    if policy is not None:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            asyncio.set_event_loop_policy(policy())

from app.core.config import settings
from app.core.exceptions import ApplicationError
from app.core.logging import configure_logging, get_logger
from app.agents.orchestrator import init_insurance_orchestrator
from app.infra.checkpointer import close_checkpointer, init_checkpointer
from app.modules.chat.router import router as chat_router
from app.modules.chat_thread.router import router as chat_thread_router
from app.modules.insurance_plan.router import router as insurance_plan_router
from app.modules.product.router import router as product_router

# 初始化日志系统
configure_logging(settings.logging.level)
logger = get_logger(__name__)


def selector_loop_factory(use_subprocess: bool = False):
    """Windows 专用的 SelectorEventLoop，供 uvicorn 启动时使用。"""

    return asyncio.SelectorEventLoop(selectors.SelectSelector())


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info(f"【{settings.app.name}】应用启动中...")

    from app.infra.database import check_database, close_database
    from app.rag import close_rag  # 导入模块会初始化 RAG 组件

    checkpointer = None
    try:
        # 1.检查业务数据库连接
        await check_database()
        # 2.初始化 Checkpointer
        checkpointer = await init_checkpointer()
        # 3.创建 Agent 并挂到 app.state，供依赖注入读取
        app.state.agent = init_insurance_orchestrator(checkpointer)
        logger.info("Agent 已挂载到 app.state.agent ✅")
        yield
    finally:
        logger.info("应用关闭中...")
        try:
            close_rag()
        except Exception:
            logger.exception("关闭 RAG 组件失败")
        if checkpointer is not None:
            try:
                await close_checkpointer()
            except Exception:
                logger.exception("关闭 Checkpointer 失败")
        try:
            await close_database()
        except Exception:
            logger.exception("关闭数据库连接池失败")


app = FastAPI(
    title=settings.app.name,
    debug=settings.app.debug,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.app.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 创建 app 后注册路由（必须放在模块顶层）
app.include_router(product_router)
app.include_router(insurance_plan_router)
app.include_router(chat_thread_router)
app.include_router(chat_router)


@app.get("/health", summary="健康检测接口")
async def health_check() -> dict[str, str]:
    return {"status": "ok"}


@app.exception_handler(ApplicationError)
async def handle_application_error(
    request: Request,
    exc: ApplicationError,
) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "code": exc.code,
            "message": exc.message,
        },
    )


if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host=settings.app.host,
        port=settings.app.port,
        reload=False,
        loop="app.main:selector_loop_factory" if sys.platform == "win32" else "auto",
    )
