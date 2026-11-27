import argparse
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from app.adapters.registry import JsonVehicleRegistry
from app.adapters.vehicles import VehicleCard
from app.agent.search import ManualSearch
from app.config.agent import AgentConfig
from app.config.loader import Config, load_config
from app.config.manuals import ManualsConfig, RagConfig
from app.config.paths import PROJECT_ROOT, from_root
from app.db.history_import import load_vehicles
from app.rag.embeddings import SentenceTransformerEmbedder
from app.rag.evaluate.answer_metrics import answer_metrics
from app.rag.evaluate.cache import DiskCache
from app.rag.evaluate.dataset import (
    DEFAULT_DATASET,
    Dataset,
    Split,
    load_dataset,
    manual_engines,
    validate_dataset,
)
from app.rag.evaluate.evaluator import AnswerEvaluator, LlmAnswerEvaluator, check_llm_settings
from app.rag.evaluate.report import SplitReport, render_report
from app.rag.evaluate.retrieval import retrieval_metrics, run_retrieval
from app.rag.search import HybridManualSearch, SearchSettings
from app.rag.starter import DataDirs, build_starter_index, starter_document_id
from app.rag.store import NumpyBm25Store

DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "data" / "eval"
SPLITS = ("tune", "control", "all")


class ManifestDocuments:
    """Документы стартового индекса по двигателю: берутся из манифеста, без базы данных."""

    def __init__(self, manuals: ManualsConfig) -> None:
        self._manuals = manuals

    def searchable_documents(self, engine_model: str) -> dict[str, str]:
        return {
            starter_document_id(entry.file): entry.title
            for entry in self._manuals.manuals
            if engine_model in entry.engine_models
        }


@dataclass(frozen=True)
class EvalParams:
    """Параметры поиска прогона: по умолчанию из config/rag.yaml, переопределяются флагами."""

    threshold: float
    k: int


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m app.rag.evaluate",
        description="Прогон тестового набора поиска по руководствам",
    )
    parser.add_argument("--split", choices=SPLITS, default="all", help="часть набора")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET, help="файл набора")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR, help="папка отчётов")
    parser.add_argument("--threshold", type=float, help="порог косинуса вместо config/rag.yaml")
    parser.add_argument("--top-k", type=int, help="число фрагментов вместо config/rag.yaml")
    parser.add_argument(
        "--no-cache", action="store_true", help="не читать кэш ответов и вердиктов, пересчитать"
    )
    parser.add_argument(
        "--retrieval-only", action="store_true", help="только поиск, без ответов агента и судьи"
    )
    return parser.parse_args(argv)


def split_names(split: str) -> list[str]:
    return [s.value for s in Split] if split == "all" else [split]


def evaluate_retrieval(
    dataset: Dataset,
    split: str,
    search: ManualSearch,
    documents: Mapping[str, tuple[str, ...]],
    k: int,
    evaluator: AnswerEvaluator | None = None,
) -> list[SplitReport]:
    """Метрики поиска по каждой части; с `evaluator` — ещё и метрики ответов агента."""
    reports = []
    for name in split_names(split):
        questions = dataset.by_split(name)
        retrieval = retrieval_metrics(run_retrieval(questions, search), documents, k)
        answers = None
        if evaluator is not None:
            answers = answer_metrics(evaluator.evaluate(questions), documents)
        reports.append(SplitReport(name, len(questions), retrieval, answers))
    return reports


def build_search(
    manuals: ManualsConfig,
    rag: RagConfig,
    params: EvalParams,
    source_dir: Path,
    output_dir: Path,
) -> ManualSearch:
    """Поиск по стартовым руководствам; свой индекс в `<output-dir>/index`, недостающее строится."""
    dirs = DataDirs(output_dir)
    store = NumpyBm25Store(dirs.index)
    embedder = SentenceTransformerEmbedder(rag.embedding_model)
    build_starter_index(manuals, source_dir, store, embedder, dirs)
    return HybridManualSearch(
        store, embedder, ManifestDocuments(manuals), SearchSettings(params.threshold, params.k)
    )


def build_evaluator(
    config: Config,
    manuals: ManualsConfig,
    search: ManualSearch,
    params: EvalParams,
    source_dir: Path,
    output_dir: Path,
    *,
    read_cache: bool,
) -> AnswerEvaluator:
    check_llm_settings(config.settings)
    entries = load_vehicles(config.settings.vehicles_path)
    cards: dict[str, VehicleCard] = {}
    for card in JsonVehicleRegistry(entries).vehicles():
        cards.setdefault(card.engine_model, card)
    return LlmAnswerEvaluator(
        settings=config.settings,
        texts=config.texts,
        agent_config=config.file("agent.yaml", AgentConfig),
        manuals=manuals,
        source_dir=source_dir,
        cards=cards,
        search=search,
        search_params={"threshold": params.threshold, "k": params.k},
        cache=DiskCache(output_dir / "cache", read=read_cache),
    )


def run(
    args: argparse.Namespace,
    search_factory: Callable[[ManualsConfig, RagConfig, EvalParams, Path, Path], ManualSearch]
    | None = None,
    evaluator_factory: Callable[..., AnswerEvaluator] = build_evaluator,
) -> str:
    config = load_config()
    manuals = config.file("manuals.yaml", ManualsConfig)
    rag = config.file("rag.yaml", RagConfig)
    params = EvalParams(
        threshold=rag.similarity_threshold if args.threshold is None else args.threshold,
        k=rag.top_k if args.top_k is None else args.top_k,
    )
    dataset = load_dataset(args.dataset)
    documents = manual_engines(manuals)
    problems = validate_dataset(dataset, documents)
    if problems:
        raise SystemExit("набор не прошёл проверку:\n" + "\n".join(problems))
    source_dir = from_root(config.settings.manuals_source_dir)
    output_dir = from_root(args.output_dir)
    factory = search_factory or build_search
    search = factory(manuals, rag, params, source_dir, output_dir)
    evaluator = None
    if not args.retrieval_only:
        evaluator = evaluator_factory(
            config, manuals, search, params, source_dir, output_dir, read_cache=not args.no_cache
        )
    reports = evaluate_retrieval(dataset, args.split, search, documents, params.k, evaluator)
    when = datetime.now()
    text = render_report(
        reports,
        {
            "порог косинуса": str(params.threshold),
            "k": str(params.k),
            "часть": args.split,
            "ответы агента": "нет (--retrieval-only)" if evaluator is None else "да",
        },
        when,
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / f"report-{when:%Y%m%d-%H%M%S}.md").write_text(text, encoding="utf-8")
    return text


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.WARNING)
    print(run(parse_args(argv)))
