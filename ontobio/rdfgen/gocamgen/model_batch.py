"""
Batch GPAD -> GO-CAM conversion for regenerating existing Noctua models: one GPAD file per model in
(<model-id>.gpad, e.g. minerva's per-model GPAD export), one TTL per model out.

Unlike a gpad2gocams --group_by_model call per file, the ontologies are loaded once and shared by forked
workers, and each model succeeds or fails by itself.
"""
import logging
import multiprocessing
import os
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional

from rdflib import plugin
from rdflib.store import Store

from ontobio.io.assocparser import AssocParserConfig, OBSOLETE_CLASS_KEPT_MESSAGE
from ontobio.rdfgen.gocamgen import gocamgen
from ontobio.rdfgen.gocamgen.errors import GeneErrorSet, GocamgenException
from ontobio.rdfgen.gocamgen.gocam_builder import AssocExtractor, GoCamBuilder, load_model_annotations

logger = logging.getLogger(__name__)

STATUS_CONVERTED = "converted"            # Complete model written to the target directory
STATUS_INCOMPLETE = "incomplete"          # Translated, but gocamgen could not translate part of an annotation
STATUS_FAILED = "failed"                  # Nothing usable: see the result's detail
STATUS_NO_ANNOTATIONS = "no_annotations"  # GPAD has no annotation lines
STATUSES = [STATUS_CONVERTED, STATUS_INCOMPLETE, STATUS_FAILED, STATUS_NO_ANNOTATIONS]

RESULT_HEADER = ["Model ID", "Status", "Annotations", "Detail"]
DETAIL_MAX_LENGTH = 500
CHUNK_SIZE = 20
# How often a batch goes on with new workers after one died, before it gives up
MAX_POOL_RESTARTS = 3


@dataclass
class ModelResult:
    model_id: str
    status: str
    annotations: int
    detail: str = ""


def preload_lookups():
    """
    Fetch the ShEx shapes and groups.yaml that gocamgen otherwise downloads on first use. Call before forking
    workers, so they are downloaded once and a network problem is one error here, not one per model.
    """
    try:
        if gocamgen.SHEX_HELPER.shapes is None:
            gocamgen.SHEX_HELPER.load_shapes()
        if gocamgen.GROUPS_HELPER.groups is None:
            gocamgen.GROUPS_HELPER.load_groups()
    except Exception as ex:
        # A failed load leaves a half-filled lookup that would be taken as loaded
        if not gocamgen.SHEX_HELPER.shapes or "CellularComponent" not in gocamgen.SHEX_HELPER.shapes:
            gocamgen.SHEX_HELPER.shapes = None
        raise GocamgenException(
            "Could not load the GO-CAM ShEx shapes (go-shapes) or groups.yaml (go-site) from "
            "raw.githubusercontent.com: {}: {}".format(type(ex).__name__, ex))


def _one_line(text) -> str:
    text = " ".join(str(text).split())
    if len(text) > DETAIL_MAX_LENGTH:
        text = text[:DETAIL_MAX_LENGTH - 3] + "..."
    return text


def _write_model(model, directory: str, model_id: str):
    # Temp name first, so a file named <model-id>.ttl is always a complete model
    final_path = os.path.join(directory, "{}.ttl".format(model_id))
    tmp_path = os.path.join(directory, ".{}.ttl.tmp".format(model_id))
    try:
        with open(tmp_path, "wb") as f:
            model.writer.writer.serialize(destination=f, format="ttl")
        os.replace(tmp_path, final_path)
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


def convert_model_gpad(gpad_path: str, model_annotations_dir: str, target_dir: str, builder: GoCamBuilder,
                       incomplete_dir: Optional[str] = None) -> ModelResult:
    """
    Translate the annotations of <model-id>.gpad into one model and write it to target_dir/<model-id>.ttl, with
    the model-level annotations of model_annotations_dir/<model-id>.ttl (the original Noctua model).
    Never raises for a problem with this model: the returned status and detail say what happened.
    """
    model_id = os.path.splitext(os.path.basename(gpad_path))[0]
    annotations = 0

    def result(status, detail=""):
        return ModelResult(model_id, status, annotations, _one_line(detail))

    try:
        extractor = AssocExtractor(gpad_path, parser_config=builder.config, quiet=True)
        annotations = len(extractor.assocs)
        if extractor.dropped_line_count:
            report = extractor.gpad_parser.report
            reasons = ["{}: {}".format(m.get("type"), m.get("message")) for m in report.messages
                       if m.get("level") == report.ERROR]
            return result(STATUS_FAILED, "{} annotation line(s) could not be parsed. {}".format(
                extractor.dropped_line_count, "; ".join(reasons[:3])))
        if not extractor.assocs:
            return result(STATUS_NO_ANNOTATIONS)

        assocs_by_model = extractor.group_assocs_by_model(default_model_id=model_id)
        other_models = sorted(m for m in assocs_by_model if m != model_id)
        if other_models:
            return result(STATUS_FAILED, "GPAD has annotations with the noctua-model-id of other model(s): {}".format(
                ", ".join(other_models)))

        original_path = os.path.join(model_annotations_dir, "{}.ttl".format(model_id))
        if not os.path.isfile(original_path):
            return result(STATUS_FAILED, "No original model file {}".format(original_path))

        # One model at a time: nothing of the previous model is kept
        builder.model_annotations = load_model_annotations([original_path])
        builder.store = plugin.get("Memory", Store)()
        builder.errors = GeneErrorSet()
        model = builder.translate_to_model_from_model_id(model_id, assocs_by_model[model_id])
        if model.errors:
            if incomplete_dir:
                _write_model(model, incomplete_dir, model_id)
            return result(STATUS_INCOMPLETE, "; ".join(str(e) for e in model.errors))
        _write_model(model, target_dir, model_id)
        # Obsolete terms the parser was told to keep (keep_obsolete_classes) are in the model as they were
        kept_obsolete = sorted({m["obj"] for m in extractor.gpad_parser.report.messages
                                if m.get("message") == OBSOLETE_CLASS_KEPT_MESSAGE})
        if kept_obsolete:
            return result(STATUS_CONVERTED, "Obsolete term(s) kept: {}".format(", ".join(kept_obsolete)))
        return result(STATUS_CONVERTED)
    except GocamgenException as ex:
        return result(STATUS_FAILED, str(ex))
    except Exception as ex:
        return result(STATUS_FAILED, "{}: {}".format(type(ex).__name__, ex))


# Set in the parent before workers are forked, so they inherit the loaded ontology instead of reloading it
_STATE = None


def _convert_one(gpad_path: str) -> ModelResult:
    model_annotations_dir, target_dir, builder, incomplete_dir = _STATE
    return convert_model_gpad(gpad_path, model_annotations_dir, target_dir, builder, incomplete_dir)


def count_by_status(results: List[ModelResult]) -> Dict[str, int]:
    counts = {status: 0 for status in STATUSES}
    for r in results:
        counts[r.status] = counts.get(r.status, 0) + 1
    return counts


def convert_model_gpads(gpad_paths: List[str], model_annotations_dir: str, target_dir: str,
                        parser_config: AssocParserConfig, incomplete_dir: Optional[str] = None, jobs: int = 1,
                        progress: Optional[Callable[[int, int, Dict[str, int]], None]] = None,
                        model_comment: Optional[str] = None) -> List[ModelResult]:
    """
    Run convert_model_gpad over gpad_paths, in `jobs` forked worker processes if jobs > 1 (in this process
    otherwise, or where fork is unavailable). Returns one result per GPAD, sorted by model ID.
    progress(done, total, counts by status) is called in this process after each result.
    Call preload_lookups() first when jobs > 1.
    model_comment, if given, is added to every model as a model-level comment, next to its original comments.
    If a worker process dies (e.g. killed for memory), the models not reported yet are converted by new
    workers; after MAX_POOL_RESTARTS such restarts a GocamgenException is raised.
    """
    global _STATE
    gpad_paths = list(gpad_paths)
    total = len(gpad_paths)
    counts = {status: 0 for status in STATUSES}
    results = []

    def collect(iterator):
        for r in iterator:
            results.append(r)
            counts[r.status] += 1
            if progress:
                progress(len(results), total, counts)

    builder = GoCamBuilder(parser_config=parser_config, model_comment=model_comment)
    _STATE = (model_annotations_dir, target_dir, builder, incomplete_dir)
    try:
        if jobs > 1 and total > 1 and "fork" in multiprocessing.get_all_start_methods():
            restarts = 0
            while len(results) < total:
                # map() yields in input order, so what has been collected is a prefix of gpad_paths
                remaining = gpad_paths[len(results):]
                try:
                    with ProcessPoolExecutor(max_workers=min(jobs, len(remaining)),
                                             mp_context=multiprocessing.get_context("fork")) as pool:
                        # A worker that dies raises BrokenProcessPool here instead of hanging
                        collect(pool.map(_convert_one, remaining, chunksize=CHUNK_SIZE))
                except BrokenProcessPool:
                    restarts += 1
                    if restarts > MAX_POOL_RESTARTS:
                        raise GocamgenException(
                            "A worker process died {} times (killed, e.g. for lack of memory?), last while "
                            "converting {} or one of the files after it; {} of {} models were done. "
                            "Try fewer jobs.".format(restarts, os.path.basename(gpad_paths[len(results)]),
                                                     len(results), total))
                    logger.warning("A worker process died; going on with new workers from %s (%d of %d done)",
                                   os.path.basename(gpad_paths[len(results)]), len(results), total)
        else:
            collect(map(_convert_one, gpad_paths))
    finally:
        _STATE = None
    return sorted(results, key=lambda r: r.model_id)


def write_results(results: List[ModelResult], path: str):
    """Tab-separated, one row per model, sorted by model ID."""
    with open(path, "w") as f:
        f.write("\t".join(RESULT_HEADER) + "\n")
        for r in sorted(results, key=lambda r: r.model_id):
            f.write("\t".join([r.model_id, r.status, str(r.annotations), r.detail]) + "\n")
