"""Tests for ontobio.rdfgen.gocamgen.model_batch: one GPAD file per model in, one TTL per model out."""
import os

import pytest
from rdflib import Graph, Literal, URIRef
from rdflib.namespace import DC, RDFS

from ontobio.io import assocparser
from ontobio.ontol_factory import OntologyFactory
from ontobio.rdfgen.gocamgen import gocam_builder, gocamgen, model_batch
from ontobio.rdfgen.gocamgen.errors import GocamgenException

GO_ONTO = OntologyFactory().create("tests/resources/go-binding.json")
GO_ONTO.merge([OntologyFactory().create("tests/resources/ro-gp2term-20210723.json")])
PARSER_CONFIG = assocparser.AssocParserConfig(ontology=GO_ONTO)

ORIGINAL_TTL = """
@prefix dc: <http://purl.org/dc/elements/1.1/> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .

<http://model.geneontology.org/{model_id}> a owl:Ontology ;
    dc:title "Curator title of {model_id}" ;
    <http://geneontology.org/lego/modelstate> "production" ;
    <https://w3id.org/biolink/vocab/in_taxon> <http://purl.obolibrary.org/obo/NCBITaxon_10090> .
"""


def _gpad_line(gene, model_id, term="GO:0003674"):
    return "\t".join([gene, "", "RO:0002327", term, "PMID:14627703", "ECO:0000314", "", "", "2020-10-09", "MGI", "",
                      "noctua-model-id=gomodel:{}".format(model_id)]) + "\n"


class Dirs:
    def __init__(self, tmp_path):
        self.gpads = tmp_path / "gpad_sae"
        self.originals = tmp_path / "models"
        self.target = tmp_path / "models_sae"
        self.incomplete = tmp_path / "models_sae_incomplete"
        for d in (self.gpads, self.originals, self.target, self.incomplete):
            d.mkdir()

    def add(self, model_id, lines=None, original=True):
        """Write <model_id>.gpad (default: one good annotation line) and, unless original=False, its original TTL."""
        if lines is None:
            lines = [_gpad_line("MGI:MGI:1915834", model_id)]
        gpad = self.gpads / "{}.gpad".format(model_id)
        gpad.write_text("!gpad-version: 2.0\n" + "".join(lines))
        if original:
            (self.originals / "{}.ttl".format(model_id)).write_text(ORIGINAL_TTL.format(model_id=model_id))
        return str(gpad)

    def convert(self, gpad_paths, jobs=1, **kwargs):
        return model_batch.convert_model_gpads(gpad_paths, str(self.originals), str(self.target), PARSER_CONFIG,
                                               incomplete_dir=str(self.incomplete), jobs=jobs, **kwargs)

    def written(self, folder=None):
        return sorted(p.name for p in (folder or self.target).iterdir())


@pytest.fixture
def dirs(tmp_path):
    return Dirs(tmp_path)


def test_converted_model_keeps_original_model_annotations(dirs):
    gpad = dirs.add("5824c51a00000007", lines=[_gpad_line("MGI:MGI:1915834", "5824c51a00000007"),
                                              _gpad_line("MGI:MGI:1929608", "5824c51a00000007")])

    results = dirs.convert([gpad])

    assert [(r.model_id, r.status, r.annotations, r.detail) for r in results] == \
        [("5824c51a00000007", model_batch.STATUS_CONVERTED, 2, "")]
    assert dirs.written() == ["5824c51a00000007.ttl"]
    assert dirs.written(dirs.incomplete) == []
    written = Graph().parse(str(dirs.target / "5824c51a00000007.ttl"), format="turtle")
    model_iri = URIRef("http://model.geneontology.org/5824c51a00000007")
    assert list(written.objects(model_iri, DC.title)) == [Literal("Curator title of 5824c51a00000007")]
    assert list(written.objects(model_iri, gocamgen.ANNOTATION_EDITOR_SAE)) == [Literal(True)]


MODEL_COMMENT = "Model derived from GPAD output as part of standard annotation/GO-CAM splitting. 2026-12-21."


def _model_comments(dirs, model_id):
    written = Graph().parse(str(dirs.target / "{}.ttl".format(model_id)), format="turtle")
    return sorted(str(c) for c in written.objects(URIRef("http://model.geneontology.org/" + model_id), RDFS.comment))


def test_model_comment_is_added_to_the_original_comments(dirs):
    gpad = dirs.add("5824c51a00000007")
    original = dirs.originals / "5824c51a00000007.ttl"
    original.write_text(original.read_text() + """
<http://model.geneontology.org/5824c51a00000007>
    <http://www.w3.org/2000/01/rdf-schema#comment> "Automated change 2025-01-09: GO:0001055 replaced by GO:0003899" .
""")

    results = dirs.convert([gpad], model_comment=MODEL_COMMENT)

    assert [r.status for r in results] == [model_batch.STATUS_CONVERTED]
    assert _model_comments(dirs, "5824c51a00000007") == [
        "Automated change 2025-01-09: GO:0001055 replaced by GO:0003899", MODEL_COMMENT]


def test_model_comment_reaches_every_model_with_jobs(dirs):
    gpads = [dirs.add("aaaa000000000001"), dirs.add("bbbb000000000002")]

    dirs.convert(gpads, jobs=2, model_comment=MODEL_COMMENT)

    assert _model_comments(dirs, "aaaa000000000001") == [MODEL_COMMENT]
    assert _model_comments(dirs, "bbbb000000000002") == [MODEL_COMMENT]


def test_no_model_comment_by_default(dirs):
    dirs.convert([dirs.add("5824c51a00000007")])

    assert _model_comments(dirs, "5824c51a00000007") == []


def test_incomplete_model_gets_the_model_comment_too(dirs, monkeypatch):
    gpad = dirs.add("5824c51a00000007")
    real = gocam_builder.GoCamBuilder.translate_to_model_from_model_id

    def translate(self, model_id, assocs):
        model = real(self, model_id, assocs)
        model.errors.append(GocamgenException("lost an extension"))
        return model

    monkeypatch.setattr(gocam_builder.GoCamBuilder, "translate_to_model_from_model_id", translate)

    dirs.convert([gpad], model_comment=MODEL_COMMENT)

    written = Graph().parse(str(dirs.incomplete / "5824c51a00000007.ttl"), format="turtle")
    assert [str(c) for c in written.objects(URIRef("http://model.geneontology.org/5824c51a00000007"),
                                            RDFS.comment)] == [MODEL_COMMENT]


def test_header_only_gpad_is_no_annotations(dirs):
    gpad = dirs.add("5824c51a00000007", lines=[])

    results = dirs.convert([gpad])

    assert [(r.status, r.annotations) for r in results] == [(model_batch.STATUS_NO_ANNOTATIONS, 0)]
    assert dirs.written() == []


def test_rejected_gpad_line_fails_the_model(dirs):
    bad_line = "MGI:MGI:1929608\t\tRO:0002327\n"  # Too few columns: the parser drops it
    gpad = dirs.add("5824c51a00000007", lines=[_gpad_line("MGI:MGI:1915834", "5824c51a00000007"), bad_line])

    results = dirs.convert([gpad])

    assert [r.status for r in results] == [model_batch.STATUS_FAILED]
    assert "1 annotation line" in results[0].detail
    assert dirs.written() == []


def test_missing_original_ttl_fails_the_model(dirs):
    gpad = dirs.add("5824c51a00000007", original=False)

    results = dirs.convert([gpad])

    assert [r.status for r in results] == [model_batch.STATUS_FAILED]
    assert "5824c51a00000007.ttl" in results[0].detail
    assert dirs.written() == []


def test_original_ttl_without_this_model_fails_the_model(dirs):
    gpad = dirs.add("5824c51a00000007", original=False)
    (dirs.originals / "5824c51a00000007.ttl").write_text(ORIGINAL_TTL.format(model_id="some_other_model"))

    results = dirs.convert([gpad])

    assert [r.status for r in results] == [model_batch.STATUS_FAILED]
    assert "no model-level annotations" in results[0].detail
    assert dirs.written() == []


def test_foreign_noctua_model_id_fails_the_model(dirs):
    gpad = dirs.add("5824c51a00000007", lines=[_gpad_line("MGI:MGI:1915834", "5824c51a00000007"),
                                              _gpad_line("MGI:MGI:1929608", "61f2ff2c00000123")])
    (dirs.originals / "61f2ff2c00000123.ttl").write_text(ORIGINAL_TTL.format(model_id="61f2ff2c00000123"))

    results = dirs.convert([gpad])

    assert [(r.model_id, r.status) for r in results] == [("5824c51a00000007", model_batch.STATUS_FAILED)]
    assert "61f2ff2c00000123" in results[0].detail
    assert dirs.written() == []


def test_unexpected_exception_fails_one_model_only(dirs, monkeypatch):
    bad = dirs.add("aaaa000000000001")
    good = dirs.add("bbbb000000000002")
    real = gocam_builder.GoCamBuilder.translate_to_model_from_model_id

    def translate(self, model_id, assocs):
        if model_id == "aaaa000000000001":
            raise RuntimeError("boom\twith a tab\nand a newline")
        return real(self, model_id, assocs)

    monkeypatch.setattr(gocam_builder.GoCamBuilder, "translate_to_model_from_model_id", translate)

    results = dirs.convert([bad, good])

    assert [(r.model_id, r.status) for r in results] == [
        ("aaaa000000000001", model_batch.STATUS_FAILED), ("bbbb000000000002", model_batch.STATUS_CONVERTED)]
    assert results[0].detail == "RuntimeError: boom with a tab and a newline"
    assert dirs.written() == ["bbbb000000000002.ttl"]


def test_model_with_translation_errors_is_incomplete(dirs, monkeypatch):
    gpad = dirs.add("5824c51a00000007")
    real = gocam_builder.GoCamBuilder.translate_to_model_from_model_id

    def translate(self, model_id, assocs):
        model = real(self, model_id, assocs)
        model.errors.append(GocamgenException("Relation 'foo' not found in relations lookup."))
        return model

    monkeypatch.setattr(gocam_builder.GoCamBuilder, "translate_to_model_from_model_id", translate)

    results = dirs.convert([gpad])

    assert [r.status for r in results] == [model_batch.STATUS_INCOMPLETE]
    assert "Relation 'foo' not found" in results[0].detail
    assert dirs.written() == []
    assert dirs.written(dirs.incomplete) == ["5824c51a00000007.ttl"]


def test_incomplete_model_not_written_without_incomplete_dir(dirs, monkeypatch):
    gpad = dirs.add("5824c51a00000007")
    real = gocam_builder.GoCamBuilder.translate_to_model_from_model_id

    def translate(self, model_id, assocs):
        model = real(self, model_id, assocs)
        model.errors.append(GocamgenException("lost an extension"))
        return model

    monkeypatch.setattr(gocam_builder.GoCamBuilder, "translate_to_model_from_model_id", translate)

    results = model_batch.convert_model_gpads([gpad], str(dirs.originals), str(dirs.target), PARSER_CONFIG)

    assert [r.status for r in results] == [model_batch.STATUS_INCOMPLETE]
    assert dirs.written() == []


def test_jobs_gives_same_results_sorted_by_model_id(dirs):
    gpads = [dirs.add("cccc000000000003"),
             dirs.add("aaaa000000000001", original=False),
             dirs.add("bbbb000000000002"),
             dirs.add("dddd000000000004", lines=[])]

    serial = [(r.model_id, r.status) for r in dirs.convert(gpads)]
    for f in dirs.target.iterdir():
        f.unlink()
    progress_calls = []
    parallel = [(r.model_id, r.status) for r in dirs.convert(
        gpads, jobs=2, progress=lambda done, total, counts: progress_calls.append((done, total)))]

    assert serial == parallel == [
        ("aaaa000000000001", model_batch.STATUS_FAILED),
        ("bbbb000000000002", model_batch.STATUS_CONVERTED),
        ("cccc000000000003", model_batch.STATUS_CONVERTED),
        ("dddd000000000004", model_batch.STATUS_NO_ANNOTATIONS),
    ]
    assert dirs.written() == ["bbbb000000000002.ttl", "cccc000000000003.ttl"]
    assert progress_calls == [(1, 4), (2, 4), (3, 4), (4, 4)]


def test_store_does_not_keep_earlier_models(dirs):
    builder = gocam_builder.GoCamBuilder(parser_config=PARSER_CONFIG)
    for model_id in ("aaaa000000000001", "bbbb000000000002", "cccc000000000003"):
        result = model_batch.convert_model_gpad(dirs.add(model_id), str(dirs.originals), str(dirs.target), builder)
        assert result.status == model_batch.STATUS_CONVERTED
        assert len(list(builder.store.contexts())) == 1


def test_no_temp_files_left_in_target(dirs):
    dirs.convert([dirs.add("aaaa000000000001"), dirs.add("bbbb000000000002", original=False)])

    assert [p.name for p in dirs.target.iterdir()] == ["aaaa000000000001.ttl"]


def test_write_results_and_count_by_status(tmp_path):
    results = [model_batch.ModelResult("b", model_batch.STATUS_FAILED, 3, "why"),
               model_batch.ModelResult("a", model_batch.STATUS_CONVERTED, 2, "")]
    report = tmp_path / "results.tsv"

    model_batch.write_results(results, str(report))

    assert report.read_text() == ("Model ID\tStatus\tAnnotations\tDetail\n"
                                  "a\tconverted\t2\t\n"
                                  "b\tfailed\t3\twhy\n")
    assert model_batch.count_by_status(results) == {"converted": 1, "incomplete": 0, "failed": 1, "no_annotations": 0}


def _dying_convert(die_for, marker=None):
    """convert_model_gpad that kills its (worker) process for one GPAD: once if marker is given, else always."""
    real = model_batch.convert_model_gpad

    def convert(gpad_path, *args, **kwargs):
        if gpad_path == die_for and not (marker and marker.exists()):
            if marker:
                marker.write_text("died")
            os._exit(1)
        return real(gpad_path, *args, **kwargs)
    return convert


def test_dead_worker_does_not_lose_the_batch(dirs, monkeypatch, tmp_path):
    """A worker killed once (e.g. out of memory): the models not reported yet are converted by new workers."""
    gpads = [dirs.add("aaaa000000000001"), dirs.add("bbbb000000000002"),
             dirs.add("cccc000000000003"), dirs.add("dddd000000000004")]
    monkeypatch.setattr(model_batch, "CHUNK_SIZE", 1)
    monkeypatch.setattr(model_batch, "convert_model_gpad", _dying_convert(gpads[1], tmp_path / "died"))

    results = dirs.convert(gpads, jobs=2)

    assert [(r.model_id, r.status) for r in results] == [
        ("aaaa000000000001", model_batch.STATUS_CONVERTED), ("bbbb000000000002", model_batch.STATUS_CONVERTED),
        ("cccc000000000003", model_batch.STATUS_CONVERTED), ("dddd000000000004", model_batch.STATUS_CONVERTED)]
    assert dirs.written() == ["aaaa000000000001.ttl", "bbbb000000000002.ttl",
                              "cccc000000000003.ttl", "dddd000000000004.ttl"]


def test_workers_that_keep_dying_stop_the_batch_with_a_message(dirs, monkeypatch):
    gpads = [dirs.add("aaaa000000000001"), dirs.add("bbbb000000000002"), dirs.add("cccc000000000003")]
    monkeypatch.setattr(model_batch, "CHUNK_SIZE", 1)
    monkeypatch.setattr(model_batch, "convert_model_gpad", _dying_convert(gpads[1]))

    with pytest.raises(GocamgenException, match="worker process"):
        dirs.convert(gpads, jobs=2)


def test_preload_lookups_reports_cause(monkeypatch):
    def fail():
        raise ConnectionError("no route to host")

    monkeypatch.setattr(gocamgen.SHEX_HELPER, "shapes", None)
    monkeypatch.setattr(gocamgen.SHEX_HELPER, "load_shapes", fail)

    with pytest.raises(GocamgenException, match="no route to host"):
        model_batch.preload_lookups()


def test_preload_lookups_skips_what_is_loaded(monkeypatch):
    def fail():
        raise AssertionError("should not be fetched again")

    monkeypatch.setattr(gocamgen.SHEX_HELPER, "shapes", {"MolecularFunction": {}})
    monkeypatch.setattr(gocamgen.SHEX_HELPER, "load_shapes", fail)
    monkeypatch.setattr(gocamgen.GROUPS_HELPER, "groups", {"MGI": "http://informatics.jax.org"})
    monkeypatch.setattr(gocamgen.GROUPS_HELPER, "load_groups", fail)

    model_batch.preload_lookups()


@pytest.mark.parametrize("contributor_id,expected", [
    ("orcid:0000-0001-5831-7439", "https://orcid.org/0000-0001-5831-7439"),
    ("ORCID:0000-0001-5831-7439", "https://orcid.org/0000-0001-5831-7439"),
    ("goc:zfin_curators", "GOC:zfin_curators"),
    ("GOC:zfin_curators", "GOC:zfin_curators"),
    ("https://orcid.org/0000-0002-9074-3507", "https://orcid.org/0000-0002-9074-3507"),
    ("http://orcid.org/0000-0002-9074-3507", "http://orcid.org/0000-0002-9074-3507"),
    ("SynGO:SynGO-pim", "SynGO:SynGO-pim"),
])
def test_contributor_literal(contributor_id, expected):
    assert gocamgen.contributor_literal(contributor_id) == expected


def test_contributor_curies_of_the_gpad_are_written_as_noctua_writes_them(dirs):
    # minerva's GPAD export turns "https://orcid.org/<id>" into "orcid:<id>" and "GOC:<name>" into "goc:<name>"
    line = _gpad_line("MGI:MGI:1915834", "5824c51a00000007").rstrip("\n") + \
        "|contributor-id=orcid:0000-0001-5831-7439|contributor-id=goc:zfin_curators\n"
    gpad = dirs.add("5824c51a00000007", lines=[line])

    results = dirs.convert([gpad])

    assert [r.status for r in results] == [model_batch.STATUS_CONVERTED]
    written = Graph().parse(str(dirs.target / "5824c51a00000007.ttl"), format="turtle")
    by_subject = {}
    for s, o in written.subject_objects(DC.contributor):
        by_subject.setdefault(s, set()).add(str(o))
    assert len(by_subject) > 1  # individuals, evidence and axioms
    assert set(map(frozenset, by_subject.values())) == \
        {frozenset(["https://orcid.org/0000-0001-5831-7439", "GOC:zfin_curators"])}


OBSOLETE_TERM = "GO:0016458"  # obsolete, no replacement, in tests/resources/obsolete.json


def _config_with_obsolete_term(**config):
    onto = OntologyFactory().create("tests/resources/go-binding.json")
    onto.merge([OntologyFactory().create("tests/resources/ro-gp2term-20210723.json"),
                OntologyFactory().create("tests/resources/obsolete.json")])
    return assocparser.AssocParserConfig(ontology=onto, **config)


def _convert_with(dirs, gpad, config):
    return model_batch.convert_model_gpads([gpad], str(dirs.originals), str(dirs.target), config,
                                           incomplete_dir=str(dirs.incomplete))


def test_obsolete_term_fails_the_model_by_default(dirs):
    gpad = dirs.add("5824c51a00000007", lines=[_gpad_line("MGI:MGI:1915834", "5824c51a00000007", term=OBSOLETE_TERM)])

    [result] = _convert_with(dirs, gpad, _config_with_obsolete_term())

    assert result.status == model_batch.STATUS_FAILED
    assert "GORULE:0000020" in result.detail


def test_obsolete_term_is_kept_in_the_model_when_the_parser_keeps_obsolete_classes(dirs):
    gpad = dirs.add("5824c51a00000007", lines=[_gpad_line("MGI:MGI:1915834", "5824c51a00000007", term=OBSOLETE_TERM),
                                              _gpad_line("MGI:MGI:1929608", "5824c51a00000007", term=OBSOLETE_TERM),
                                              _gpad_line("MGI:MGI:1929608", "5824c51a00000007")])

    [result] = _convert_with(dirs, gpad, _config_with_obsolete_term(keep_obsolete_classes=True))

    assert (result.status, result.annotations) == (model_batch.STATUS_CONVERTED, 3)
    assert result.detail == "Obsolete term(s) kept: GO:0016458"
    written = Graph().parse(str(dirs.target / "5824c51a00000007.ttl"), format="turtle")
    obsolete_class = URIRef("http://purl.obolibrary.org/obo/GO_0016458")
    individuals = set(written.subjects(None, obsolete_class))
    assert len(individuals) == 2
    enabled_by = URIRef("http://purl.obolibrary.org/obo/RO_0002333")
    assert all(list(written.objects(i, enabled_by)) for i in individuals)


def test_converted_model_without_obsolete_terms_has_no_detail(dirs):
    gpad = dirs.add("5824c51a00000007")

    [result] = _convert_with(dirs, gpad, _config_with_obsolete_term(keep_obsolete_classes=True))

    assert (result.status, result.detail) == (model_batch.STATUS_CONVERTED, "")
