"""Espacios de trabajo aislados por usuario.

El primer usuario (el ``admin`` existente) conserva la base principal
``smc_control.sqlite3``: allí viven también las cuentas y sesiones. Cada usuario
adicional recibe su propia base SQLite con configuración, paper, credenciales
cifradas, posiciones, trades, logs y servicios de ejecución independientes.
Comparten únicamente el código y los datos públicos de mercado.
"""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Callable

from .binance_live_service import BinanceLiveTradingService
from .market import fetch_klines, fetch_paper_klines, fetch_paper_recent
from .okx_live_service import OkxLiveTradingService
from .okx_real import OkxRealAccountService
from .push import PushNotifier
from .okx_service import OkxTradingService
from .real_account import RealAccountService
from .service import TradingService
from .storage import Storage
from .testnet_service import TestnetTradingService


class Workspace:
    """Un DesDiBot completo y aislado para una cuenta."""

    def __init__(
        self,
        db_path: str | Path,
        *,
        auto_market: bool = False,
        fetch: Callable[..., Any] = fetch_klines,
        ws_connect: Any = None,
        paper_feed: bool = True,
    ) -> None:
        self.store = Storage(db_path)
        self.push = PushNotifier(self.store)
        if paper_feed and fetch is fetch_klines:
            self.service = TradingService(
                self.store, auto_market=auto_market, fetch=fetch_paper_klines,
                fetch_recent=fetch_paper_recent, ws_connect=ws_connect,
            )
        else:
            self.service = TradingService(
                self.store, auto_market=auto_market, fetch=fetch, ws_connect=ws_connect
            )
        self.real_account = RealAccountService(self.store)
        self.testnet = TestnetTradingService(self.store, auto_market=auto_market)
        self.okx = OkxTradingService(self.store, auto_market=auto_market)
        self.okx_live = OkxLiveTradingService(self.store, auto_market=auto_market)
        self.binance_live = BinanceLiveTradingService(self.store, auto_market=auto_market)
        self.okx_real_account = OkxRealAccountService(self.store)
        if self.store.get_meta("execution_provider") is None:
            self.store.set_meta("execution_provider", "okx")
            if self.store.get_meta("testnet_enabled") == "1":
                self.testnet.stop_bot()
        self._started = False

    async def start(self) -> None:
        if self._started:
            return
        self._started = True
        try:
            await self.service.start()
            await self.testnet.start_background()
            await self.okx.start_background()
            await self.okx_live.start_background()
            await self.binance_live.start_background()
        except BaseException:
            self._started = False
            raise

    async def shutdown(self) -> None:
        if not self._started:
            self.push.close()
            self.store.close()
            return
        self._started = False
        try:
            await self.testnet.shutdown()
            await self.okx.shutdown()
            await self.okx_live.shutdown()
            await self.binance_live.shutdown()
            await self.service.shutdown()
        finally:
            self.push.close()
            self.store.close()


class WorkspaceManager:
    """Registro de workspaces por id de usuario; el id 1 es la base principal."""

    PRIMARY_USER_ID = 1

    def __init__(
        self,
        data_dir: str | Path,
        primary: Workspace,
        *,
        auto_market: bool = False,
        fetch: Callable[..., Any] = fetch_klines,
        ws_connect: Any = None,
    ) -> None:
        self.data_dir = Path(data_dir)
        self.primary = primary
        self.auto_market = auto_market
        self.fetch = fetch
        self.ws_connect = ws_connect
        self._workspaces: dict[int, Workspace] = {self.PRIMARY_USER_ID: primary}
        self._lock = asyncio.Lock()

    def path_for(self, user_id: int) -> Path:
        return self.data_dir / "workspaces" / f"u-{int(user_id):08d}.sqlite3"

    def get_loaded(self, user_id: int) -> Workspace | None:
        return self._workspaces.get(int(user_id))

    async def ensure(self, user_id: int) -> Workspace:
        uid = int(user_id)
        if uid == self.PRIMARY_USER_ID:
            await self.primary.start()
            return self.primary
        if uid < 2:
            raise ValueError("Identificador de usuario inválido para un workspace.")
        existing = self._workspaces.get(uid)
        if existing is not None and existing._started:
            return existing
        async with self._lock:
            workspace = self._workspaces.get(uid)
            if workspace is None:
                workspace = Workspace(
                    self.path_for(uid), auto_market=self.auto_market,
                    fetch=self.fetch, ws_connect=self.ws_connect,
                )
                self._workspaces[uid] = workspace
            await workspace.start()
            return workspace

    async def shutdown_all(self) -> None:
        for workspace in list(self._workspaces.values()):
            await workspace.shutdown()
