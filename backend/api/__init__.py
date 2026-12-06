"""
API路由模块
"""

from .elevators import router as elevators_router
from .alarms import router as alarms_router
from .monitoring import router as monitoring_router
from .config import router as config_router

__all__ = ['elevators_router', 'alarms_router', 'monitoring_router', 'config_router']
