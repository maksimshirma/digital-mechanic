from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import APIRouter, FastAPI

from app.adapters.assembly import build_adapters
from app.adapters.demo import DemoMode
from app.adapters.ml import HttpMlAdapter
from app.adapters.post import DbPostStation
from app.adapters.registry import JsonVehicleRegistry
from app.adapters.toir import HttpToirAdapter
from app.agent.api import router as agent_router
from app.config.agent import AgentConfig
from app.config.errors import ConfigError, exit_with
from app.config.external_services import ExternalServices
from app.config.fleet_groups import FleetGroupsConfig
from app.config.loader import load_config
from app.config.scenarios import ScenariosConfig
from app.db.bootstrap import prepare_database
from app.db.history_import import import_history, load_vehicles
from app.llm.factory import build_llm_client
from app.logging_setup import add_request_logging, configure_logging
from app.rules.backfill import fill_scenarios
from app.rules.engine import ScenarioEngine

try:
    config = load_config()
    vehicles = load_vehicles(config.settings.vehicles_path)
    services = config.file("external-services.yaml", ExternalServices)
    scenario_engine = ScenarioEngine(
        config.file("scenarios.yaml", ScenariosConfig),
        config.file("fleet-groups.yaml", FleetGroupsConfig),
    )
except ConfigError as error:
    exit_with(error)

configure_logging(config.settings.log_level, config.settings.log_format)

api = APIRouter(prefix="/api")


@api.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    engine, session_factory = prepare_database(
        config.settings.database_url, config.settings.subscription_limit_usd
    )
    import_history(session_factory, vehicles)
    fill_scenarios(session_factory, scenario_engine, vehicles)
    app.state.scenario_engine = scenario_engine
    app.state.session_factory = session_factory
    registry = JsonVehicleRegistry(vehicles)
    ml = HttpMlAdapter(httpx.AsyncClient(base_url=str(config.settings.mock_ml_url)), services.ml)
    toir = HttpToirAdapter(
        httpx.AsyncClient(base_url=str(config.settings.mock_toir_url)), services.toir
    )
    app.state.adapters = build_adapters(
        ml=ml, toir=toir, registry=registry, post=DbPostStation(session_factory, registry)
    )
    app.state.demo = DemoMode(session_factory, config.settings.demo_mode, registry)
    app.state.texts = config.texts
    app.state.agent_config = config.file("agent.yaml", AgentConfig)
    app.state.llm, llm_http = build_llm_client(config.settings, config.texts)
    yield
    await llm_http.aclose()
    await ml.aclose()
    await toir.aclose()
    engine.dispose()


app = FastAPI(title="Цифровой механик", lifespan=lifespan)
api.include_router(agent_router)
app.include_router(api)
add_request_logging(app)
