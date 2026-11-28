from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import APIRouter, Depends, FastAPI

from app.access.api import router as auth_router
from app.access.guard import require_access
from app.access.limiter import LoginLimiter
from app.access.tokens import AccessCodes
from app.adapters.assembly import build_adapters
from app.adapters.demo import DemoMode
from app.adapters.ml import HttpMlAdapter
from app.adapters.post import DbPostStation
from app.adapters.registry import JsonVehicleRegistry
from app.adapters.toir import HttpToirAdapter
from app.agent.api import router as agent_router
from app.agent.quantities import UnitTable
from app.chief.api import router as chief_router
from app.config.agent import AgentConfig
from app.config.errors import ConfigError, exit_with
from app.config.external_services import ExternalServices
from app.config.fleet_groups import FleetGroupsConfig
from app.config.glossary import GlossaryConfig
from app.config.limits import LimitsConfig
from app.config.loader import load_config
from app.config.manuals import ManualsConfig, RagConfig, check_manual_models
from app.config.plain_language import PlainLanguageConfig
from app.config.scenarios import ScenariosConfig
from app.config.ticket_template import TicketTemplate
from app.config.units import UnitsConfig
from app.db.bootstrap import prepare_database
from app.db.history_import import import_history, load_vehicles
from app.journal.api import router as journal_router
from app.journal.cost_api import router as cost_router
from app.journal.sanitize import secrets_from_settings
from app.library.api import router as library_router
from app.library.files import router as files_router
from app.library.service import DocumentLibrary
from app.llm.factory import build_llm_client
from app.logging_setup import add_request_logging, configure_logging
from app.mechanic.api import router as mechanic_router
from app.rag.embeddings import SentenceTransformerEmbedder
from app.rag.glossary import Glossary
from app.rag.reranker import CrossEncoderReranker
from app.rag.search import HybridManualSearch, SearchSettings
from app.rag.starter import DataDirs
from app.rag.store import NumpyBm25Store
from app.rules.backfill import fill_scenarios
from app.rules.engine import ScenarioEngine
from app.spend.api import router as spend_router
from app.spend.ledger import SpendLedger
from app.tickets.api import router as tickets_router

try:
    config = load_config()
    vehicles = load_vehicles(config.settings.vehicles_path)
    services = config.file("external-services.yaml", ExternalServices)
    manuals_errors = check_manual_models(
        config.file("manuals.yaml", ManualsConfig), {v.engine_model for v in vehicles}
    )
    if manuals_errors:
        raise ConfigError(manuals_errors)
    fleet_groups_config = config.file("fleet-groups.yaml", FleetGroupsConfig)
    scenario_engine = ScenarioEngine(
        config.file("scenarios.yaml", ScenariosConfig), fleet_groups_config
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
    app.state.fleet_groups = fleet_groups_config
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
    app.state.journal_secrets = secrets_from_settings(config.settings)
    app.state.limits = config.file("limits.yaml", LimitsConfig)
    app.state.ledger = SpendLedger(session_factory, app.state.limits)
    app.state.agent_config = config.file("agent.yaml", AgentConfig)
    app.state.plain_language = config.file("plain-language.yaml", PlainLanguageConfig)
    app.state.ticket_template = config.file("ticket-template.yaml", TicketTemplate)
    app.state.unit_table = UnitTable(config.file("units.yaml", UnitsConfig))
    app.state.llm, llm_http = build_llm_client(config.settings, config.texts)
    dirs = DataDirs()
    store = NumpyBm25Store(dirs.index)
    rag_config = config.file("rag.yaml", RagConfig)
    embedder = SentenceTransformerEmbedder(rag_config.embedding_model)
    library = DocumentLibrary(
        session_factory, store, embedder, dirs, {v.engine_model for v in vehicles}
    )
    library.purge_interrupted()
    library.start()
    library.start_starter(
        config.file("manuals.yaml", ManualsConfig), config.settings.manuals_source_dir
    )
    library.start_reindex()
    app.state.library = library
    app.state.manual_search = HybridManualSearch(
        store,
        embedder,
        library,
        SearchSettings(
            rag_config.similarity_threshold,
            rag_config.top_k,
            rag_config.max_per_document,
            rag_config.figure_threshold,
        ),
        Glossary(config.file("glossary.yaml", GlossaryConfig)),
        CrossEncoderReranker(rag_config.reranker_model) if rag_config.reranker_model else None,
    )
    yield
    library.stop()
    await llm_http.aclose()
    await ml.aclose()
    await toir.aclose()
    engine.dispose()


app = FastAPI(title="Цифровой механик", lifespan=lifespan)
app.state.access = AccessCodes(
    config.settings.access_code.get_secret_value(),
    config.settings.chief_access_code.get_secret_value(),
)
app.state.login_limiter = LoginLimiter()
# Без cookie открыты только health и вход/выход; всё остальное — за проверкой доступа
api.include_router(auth_router)
protected = APIRouter(dependencies=[Depends(require_access)])
protected.include_router(agent_router)
protected.include_router(journal_router)
protected.include_router(cost_router)
protected.include_router(tickets_router)
protected.include_router(library_router)
protected.include_router(files_router)
protected.include_router(spend_router)
protected.include_router(mechanic_router)
protected.include_router(chief_router)
api.include_router(protected)
app.include_router(api)
add_request_logging(app)
