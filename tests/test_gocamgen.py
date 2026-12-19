import pytest
import datetime
from rdflib import Graph, Literal, URIRef
from rdflib.namespace import DC, OWL, RDF, RDFS, XSD
from ontobio.io import assocparser
from ontobio.io.gpadparser import to_association
from ontobio.ontol_factory import OntologyFactory
from ontobio.rdfgen.gocamgen import collapsed_assoc, gocam_builder, gocamgen

GO_ONTO = OntologyFactory().create("tests/resources/go-binding.json")  # Placeholder ontology to instantiate models
GO_ONTO.merge([OntologyFactory().create("tests/resources/ro-gp2term-20210723.json")])  # Truncated RO
PARSER_CONFIG = assocparser.AssocParserConfig(ontology=GO_ONTO,
                                              gpi_authority_path="tests/resources/mgi2.test_entities.gpi")


def test_evidence_max_date():
    ev1 = gocamgen.GoCamEvidence(code="ECO:0000314", references=["PMID:12345"], date="2008-08-14")
    ev2 = gocamgen.GoCamEvidence(code="ECO:0000314", references=["PMID:12345"], date="2011-04-12")
    ev3 = gocamgen.GoCamEvidence(code="ECO:0000314", references=["PMID:12345"], date="2021-03-01")
    max_date = gocamgen.GoCamEvidence.sort_date([ev1, ev2, ev3])[-1]
    assert max_date == "2021-03-01"


def test_get_with_froms():
    gpi_ents = gocam_builder.GoCamBuilder.parse_gpi(gpi_file="tests/resources/mgi2.test_entities.gpi")
    report = assocparser.Report(group="unknown", dataset="unknown")
    vals = [
        "MGI:MGI:1929608",
        "",
        "RO:0001025",
        "GO:0005515",
        "MGI:MGI:3028747|PMID:14627703",
        "ECO:0000353",
        "MGI:MGI:1915834",  # with/from
        "",
        "2004-04-30",
        "MGI",
        "",
        "creation-date=2004-04-30|modification-date=2004-04-30|contributor-id=http://orcid.org/0000-0002-9796-7693"
    ]
    result = to_association(list(vals), report=report, version="2.0")
    go_assoc = result.associations[0]
    ca_set = collapsed_assoc.CollapsedAssociationSet(GO_ONTO, gpi_ents)
    with_froms = ca_set.get_with_froms(go_assoc)
    assert len(with_froms) == 1 and \
           with_froms[0].header == ["MGI:MGI:1915834"] and \
           with_froms[0].line == ["MGI:MGI:1915834"]

    vals[6] = "MGI:MGI:1915834|FAKE:12345"
    result = to_association(list(vals), report=report, version="2.0")
    go_assoc = result.associations[0]
    ca_set = collapsed_assoc.CollapsedAssociationSet(GO_ONTO, gpi_ents)
    with_froms = ca_set.get_with_froms(go_assoc)
    # FAKE:12345 should be on line since not in GPI nor does it have same taxon as subject MGI:MGI:1929608
    assert len(with_froms) == 2 and \
           with_froms[0].header == ["MGI:MGI:1915834"] and \
           with_froms[0].line == ["MGI:MGI:1915834"] and \
           with_froms[1].header == [] and \
           with_froms[1].line == ["FAKE:12345"]

    # Header with/from values are kept in a fixed order
    header = collapsed_assoc.GoAssocWithFrom(header=["MGI:MGI:1915834", "FAKE:12345"])
    assert collapsed_assoc.CollapsedAssociation(go_assoc, header).with_froms == ["FAKE:12345", "MGI:MGI:1915834"]


def test_ref_picker():
    test_refs = [
        "GO_REF:0000483",
        "doi:485930",
        "WB_REF:WBPaper00003384",
        "PMID:9834189",
    ]
    result = gocamgen.ReferencePreference.pick(test_refs)
    assert result == "PMID:9834189"

    test_refs = [
        "GO_REF:0000483",
        "doi:485930",
        "PMID:9834189",
        "WB_REF:WBPaper00003384",
    ]
    result = gocamgen.ReferencePreference.pick(test_refs)
    assert result == "PMID:9834189"

    test_refs = ["ZFIN:ZDB-PUB-170709-3"]
    result = gocamgen.ReferencePreference.pick(test_refs)
    assert result == "ZFIN:ZDB-PUB-170709-3"


def test_model_title():
    builder = gocam_builder.GoCamBuilder(parser_config=PARSER_CONFIG, modelstate="test")
    title = builder.model_title(gene_id="MGI:MGI:1915834")
    assert title == "1110020C17Rik (MGI:MGI:1915834)"

    # Fallback to gene_id as title if not found in GPI
    title = builder.model_title(gene_id="FAKE:1915834")
    assert title == "FAKE:1915834"


def test_model_dates():
    model_associations = []
    version = "2.0"
    report = assocparser.Report(group="unknown", dataset="unknown")
    vals = [
        "MGI:MGI:1915834",
        "",
        "RO:0002327",
        "GO:0003674",
        "MGI:MGI:2156816|GO_REF:0000015",
        "ECO:0000307",
        "",
        "",
        "2020-10-09",
        "MGI",
        "",
        "creation-date=2020-09-17|modification-date=2020-10-09|contributor-id=http://orcid.org/0000-0003-2689-5511"
    ]
    model_associations = model_associations + to_association(list(vals), report=report, version=version).associations

    # Different term, earlier creation-date
    vals[3], vals[11] = "GO:0016301", "creation-date=2011-12-13"
    model_associations = model_associations + to_association(list(vals), report=report, version=version).associations

    # Different term, no annotation properties
    vals[3], vals[11] = "GO:0001962", ""
    model_associations = model_associations + to_association(list(vals), report=report, version=version).associations

    builder = gocam_builder.GoCamBuilder(parser_config=PARSER_CONFIG, modelstate="test")
    model = builder.translate_to_model(gene="MGI:MGI:1915834", assocs=model_associations)
    assert model.date == "2020-10-09"
    assert model.creation_date == "2011-12-13"
    assert model.import_date == datetime.date.today().isoformat()


def test_model_annotation_editor_sae(tmp_path):
    vals = [
        "MGI:MGI:1915834",
        "",
        "RO:0002327",
        "GO:0003674",
        "MGI:MGI:2156816|GO_REF:0000015",
        "ECO:0000307",
        "",
        "",
        "2020-10-09",
        "MGI",
        "",
        "creation-date=2020-09-17|modification-date=2020-10-09|contributor-id=http://orcid.org/0000-0003-2689-5511"
    ]
    report = assocparser.Report(group="unknown", dataset="unknown")
    assocs = to_association(list(vals), report=report, version="2.0").associations
    builder = gocam_builder.GoCamBuilder(parser_config=PARSER_CONFIG, modelstate="test")
    model = builder.translate_to_model(gene="MGI:MGI:1915834", assocs=assocs)

    # Exactly one model-level annotation-editor-sae, with xsd:boolean value true
    sae_values = list(model.graph.objects(model.writer.writer.base, gocamgen.ANNOTATION_EDITOR_SAE))
    assert sae_values == [Literal(True)]
    assert sae_values[0].datatype == XSD.boolean
    assert (gocamgen.ANNOTATION_EDITOR_SAE, RDF.type, OWL.AnnotationProperty) in model.graph

    # Survives the round trip through the written TTL file
    out_file = str(tmp_path / "model.ttl")
    model.write(out_file)
    reloaded = Graph().parse(out_file, format="turtle")
    reloaded_values = list(reloaded.objects(model.writer.writer.base, gocamgen.ANNOTATION_EDITOR_SAE))
    assert reloaded_values == [Literal(True)]
    assert reloaded_values[0].datatype == XSD.boolean


def _gpad_line(gene, term="GO:0003674", props=""):
    return "\t".join([gene, "", "RO:0002327", term, "PMID:14627703", "ECO:0000314", "", "",
                      "2020-10-09", "MGI", "", props]) + "\n"


def _write_gpad(path, lines):
    path.write_text("!gpad-version: 2.0\n" + "".join(lines))
    return str(path)


def _assocs_for(*genes):
    report = assocparser.Report(group="unknown", dataset="unknown")
    assocs = []
    for gene in genes:
        vals = _gpad_line(gene).rstrip("\n").split("\t")
        assocs = assocs + to_association(vals, report=report, version="2.0").associations
    return assocs


def test_group_assocs_by_model_uses_noctua_model_id(tmp_path):
    gpad = _write_gpad(tmp_path / "random_model_4.gpad", [
        _gpad_line("MGI:MGI:1915834", props="noctua-model-id=gomodel:5824c51a00000007"),
        _gpad_line("MGI:MGI:1929608", props="creation-date=2020-09-17|noctua-model-id=gomodel:5824c51a00000007"),
        _gpad_line("MGI:MGI:1929608", props="noctua-model-id=gomodel:61f2ff2c00000123"),
        _gpad_line("MGI:MGI:1915834", props="creation-date=2020-09-17"),  # No model ID: falls back to default
    ])
    extractor = gocam_builder.AssocExtractor(gpad, parser_config=PARSER_CONFIG)

    groups = extractor.group_assocs_by_model(default_model_id="random_model_4")

    subjects = {model_id: sorted(str(a.subject.id) for a in assocs) for model_id, assocs in groups.items()}
    assert subjects == {
        "5824c51a00000007": ["MGI:MGI:1915834", "MGI:MGI:1929608"],
        "61f2ff2c00000123": ["MGI:MGI:1929608"],
        "random_model_4": ["MGI:MGI:1915834"],
    }


def test_make_model_from_model_id_writes_one_ttl_for_all_genes(tmp_path):
    builder = gocam_builder.GoCamBuilder(parser_config=PARSER_CONFIG, modelstate="test")

    model = builder.make_model_from_model_id("random_model_4", _assocs_for("MGI:MGI:1915834", "MGI:MGI:1929608"),
                                             output_directory=str(tmp_path))

    assert model is not None
    assert sorted(p.name for p in tmp_path.iterdir()) == ["random_model_4.ttl"]
    graph = Graph().parse(str(tmp_path / "random_model_4.ttl"), format="turtle")
    assert list(graph.subjects(RDF.type, OWL.Ontology)) == [URIRef("http://model.geneontology.org/random_model_4")]
    gene_classes = set(graph.objects(None, RDF.type))
    assert URIRef("http://identifiers.org/mgi/MGI:1915834") in gene_classes
    assert URIRef("http://identifiers.org/mgi/MGI:1929608") in gene_classes


def test_make_model_from_model_id_skips_whole_model_when_gene_missing_from_gpi(tmp_path):
    builder = gocam_builder.GoCamBuilder(parser_config=PARSER_CONFIG, modelstate="test")

    model = builder.make_model_from_model_id("random_model_4", _assocs_for("MGI:MGI:1915834", "MGI:MGI:9999999"),
                                             output_directory=str(tmp_path))

    assert model is None
    assert list(tmp_path.iterdir()) == []
    errors = builder.errors.errors["random_model_4"]
    assert len(errors) == 1
    assert "MGI:MGI:9999999" in str(errors[0])
    assert "MGI:MGI:1915834" not in str(errors[0])


@pytest.mark.parametrize("genes,expected_title", [
    (["MGI:MGI:1929608"], "Aatf (MGI:MGI:1929608)"),
    # Isoform is encoded_by MGI:MGI:1929608 in the GPI, so it is titled by its gene
    (["MGI:MGI:1929608", "PR:Q9JKX4-1"], "Aatf (MGI:MGI:1929608)"),
    (["MGI:MGI:1929608", "MGI:MGI:1915834"], "1110020C17Rik (MGI:MGI:1915834); Aatf (MGI:MGI:1929608)"),
])
def test_make_model_from_model_id_title(genes, expected_title):
    builder = gocam_builder.GoCamBuilder(parser_config=PARSER_CONFIG, modelstate="test")

    model = builder.make_model_from_model_id("random_model_4", _assocs_for(*genes), nquads=True)

    assert list(model.graph.objects(model.writer.writer.base, DC.title)) == [Literal(expected_title)]


def test_assoc_extractor_counts_dropped_annotation_lines(tmp_path):
    gpad = _write_gpad(tmp_path / "random_model_4.gpad", [
        _gpad_line("MGI:MGI:1915834"),
        "\n",  # Blank lines are skipped by the parser but are not annotations
        _gpad_line("MGI:MGI:9999999"),  # Not in GPI: dropped by the parser
        _gpad_line("MGI:MGI:1929608"),
    ])

    extractor = gocam_builder.AssocExtractor(gpad, parser_config=PARSER_CONFIG)

    assert len(extractor.assocs) == 2
    assert extractor.dropped_line_count == 1


def test_make_model_writes_one_ttl_per_gene_named_after_gene(tmp_path):
    builder = gocam_builder.GoCamBuilder(parser_config=PARSER_CONFIG, modelstate="test")

    builder.make_model("MGI:MGI:1915834", _assocs_for("MGI:MGI:1915834"), output_directory=str(tmp_path))

    assert sorted(p.name for p in tmp_path.iterdir()) == ["MGI_MGI_1915834.ttl"]
    graph = Graph().parse(str(tmp_path / "MGI_MGI_1915834.ttl"), format="turtle")
    assert list(graph.subjects(RDF.type, OWL.Ontology)) == [URIRef("http://model.geneontology.org/MGI_MGI_1915834")]



PARSER_CONFIG_NO_GPI = assocparser.AssocParserConfig(ontology=GO_ONTO)
MODEL_IRI = URIRef("http://model.geneontology.org/random_model_4")

# Header of an original Noctua model, as in noctua-models, plus content that must not be carried over
ORIGINAL_MODEL_TTL = """
@prefix dc: <http://purl.org/dc/elements/1.1/> .
@prefix dct: <http://purl.org/dc/terms/> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix pav: <http://purl.org/pav/> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .

<http://model.geneontology.org/random_model_4> a owl:Ontology ;
    dc:title "Aatf regulates apoptosis (curator title)" ;
    <http://geneontology.org/lego/modelstate> "production" ;
    <https://w3id.org/biolink/vocab/in_taxon> <http://purl.obolibrary.org/obo/NCBITaxon_10090> ;
    dc:contributor "https://orcid.org/0000-0002-1111-1111", "https://orcid.org/0000-0002-2222-2222" ;
    dc:date "2022-04-20" ;
    dct:created "2019-01-07" ;
    pav:providedBy "http://informatics.jax.org" ;
    rdfs:comment "First line\\nsecond line" ;
    <http://geneontology.org/lego/annotation-editor-sae> false .

<http://model.geneontology.org/random_model_4/0835f3d9> a owl:NamedIndividual .

<http://model.geneontology.org/other_model> a owl:Ontology ;
    dc:title "Other model" .
"""


def test_make_model_from_model_id_carries_over_model_annotations(tmp_path):
    original = Graph().parse(data=ORIGINAL_MODEL_TTL, format="turtle")
    builder = gocam_builder.GoCamBuilder(parser_config=PARSER_CONFIG_NO_GPI, model_annotations=original)

    builder.make_model_from_model_id("random_model_4", _assocs_for("MGI:MGI:1915834", "MGI:MGI:1929608"),
                                     output_directory=str(tmp_path))

    written = Graph().parse(str(tmp_path / "random_model_4.ttl"), format="turtle")
    assert set(written.predicate_objects(MODEL_IRI)) == {
        (RDF.type, OWL.Ontology),
        (DC.title, Literal("Aatf regulates apoptosis (curator title)")),
        (URIRef("http://geneontology.org/lego/modelstate"), Literal("production")),
        (URIRef("https://w3id.org/biolink/vocab/in_taxon"), URIRef("http://purl.obolibrary.org/obo/NCBITaxon_10090")),
        (DC.contributor, Literal("https://orcid.org/0000-0002-1111-1111")),
        (DC.contributor, Literal("https://orcid.org/0000-0002-2222-2222")),
        (DC.date, Literal("2022-04-20")),
        (URIRef("http://purl.org/dc/terms/created"), Literal("2019-01-07")),
        (URIRef("http://purl.org/pav/providedBy"), Literal("http://informatics.jax.org")),
        (RDFS.comment, Literal("First line\nsecond line")),
        (gocamgen.ANNOTATION_EDITOR_SAE, Literal(True)),
    }


def test_make_model_from_model_id_skips_model_missing_from_model_annotations(tmp_path):
    original = Graph().parse(data=ORIGINAL_MODEL_TTL, format="turtle")
    builder = gocam_builder.GoCamBuilder(parser_config=PARSER_CONFIG_NO_GPI, model_annotations=original)

    model = builder.make_model_from_model_id("5824c51a00000007", _assocs_for("MGI:MGI:1915834"),
                                             output_directory=str(tmp_path))

    assert model is None
    assert list(tmp_path.iterdir()) == []
    assert len(builder.errors.errors["5824c51a00000007"]) == 1


def test_make_model_from_model_id_without_gpi(tmp_path):
    builder = gocam_builder.GoCamBuilder(parser_config=PARSER_CONFIG_NO_GPI)

    # MGI:MGI:9999999 is in no GPI, which is fine when there is no GPI to check against
    model = builder.make_model_from_model_id("random_model_4", _assocs_for("MGI:MGI:1915834", "MGI:MGI:9999999"),
                                             output_directory=str(tmp_path))

    assert model is not None
    assert sorted(p.name for p in tmp_path.iterdir()) == ["random_model_4.ttl"]


def test_make_model_from_model_id_does_not_turn_with_from_into_has_input():
    # As exported from Noctua: the IPI binding partner is both the with/from and a has_input extension
    vals = ["MGI:MGI:1915834", "", "RO:0002327", "GO:0005515", "PMID:14627703", "ECO:0000353", "MGI:MGI:1929608", "",
            "2020-10-09", "MGI", "RO:0002233(MGI:MGI:1929608)", ""]
    report = assocparser.Report(group="unknown", dataset="unknown")
    assocs = to_association(vals, report=report, version="2.0").associations
    builder = gocam_builder.GoCamBuilder(parser_config=PARSER_CONFIG, modelstate="test")

    model = builder.make_model_from_model_id("random_model_4", assocs, nquads=True)

    partners = set(model.graph.subjects(RDF.type, URIRef("http://identifiers.org/mgi/MGI:1929608")))
    assert len(partners) == 1
    has_input_edges = [(s, o) for s, o in model.graph.subject_objects(URIRef("http://purl.obolibrary.org/obo/RO_0002233"))
                       if o in partners]
    assert len(has_input_edges) == 1
    # The with/from is still kept as evidence
    assert (None, URIRef("http://geneontology.org/lego/evidence-with"), Literal("MGI:MGI:1929608")) in model.graph


def test_make_model_turns_ipi_binding_with_from_into_has_input():
    # MOD GPADs have no has_input extension for the binding partner, so per-gene models get it from the with/from
    vals = ["MGI:MGI:1915834", "", "RO:0002327", "GO:0005515", "PMID:14627703", "ECO:0000353", "MGI:MGI:1929608", "",
            "2020-10-09", "MGI", "", ""]
    report = assocparser.Report(group="unknown", dataset="unknown")
    assocs = to_association(vals, report=report, version="2.0").associations
    builder = gocam_builder.GoCamBuilder(parser_config=PARSER_CONFIG, modelstate="test")

    model = builder.make_model("MGI:MGI:1915834", assocs, nquads=True)

    partners = set(model.graph.subjects(RDF.type, URIRef("http://identifiers.org/mgi/MGI:1929608")))
    has_input_edges = [(s, o) for s, o in model.graph.subject_objects(URIRef("http://purl.obolibrary.org/obo/RO_0002233"))
                       if o in partners]
    assert len(has_input_edges) == 1


def _sorted_nesting(*terms):
    from ontobio.model.association import Curie
    from ontobio.rdfgen.gocamgen.utils import sort_terms_by_ontology_specificity
    return [str(t) for t in sort_terms_by_ontology_specificity([Curie.from_str(t) for t in terms])]


def test_nesting_order_of_extension_terms_is_unchanged_for_known_ontologies():
    assert _sorted_nesting("UBERON:0000955", "EMAPA:16894", "WBbt:0005062", "CL:0000540",
                           "GO:0005634", "SO:0000704") == [
        "SO:0000704", "GO:0005634", "CL:0000540", "WBbt:0005062", "EMAPA:16894", "UBERON:0000955"]


@pytest.mark.parametrize("anatomy_term", ["ZFA:0000008", "XAO:0000010"])
def test_nesting_order_puts_zebrafish_and_xenopus_anatomy_with_the_species_anatomy(anatomy_term):
    # occurs_in(CL),occurs_in(ZFA) on one annotation used to raise KeyError: 'ZFA'
    # (and 'XAO'), failing the whole model. They nest like WBbt and EMAPA: after a
    # cell type, before UBERON.
    assert _sorted_nesting("UBERON:0000955", anatomy_term, "CL:0000540") == [
        "CL:0000540", anatomy_term, "UBERON:0000955"]
    assert _sorted_nesting(anatomy_term, "GO:0005634") == ["GO:0005634", anatomy_term]


def test_nesting_order_names_the_term_of_an_ontology_it_has_no_place_for():
    with pytest.raises(ValueError, match=r"FOO:0000001.*occurs_in or part_of"):
        _sorted_nesting("CL:0000540", "FOO:0000001")


OBO = "http://purl.obolibrary.org/obo/"
OCCURS_IN = URIRef(OBO + "BFO_0000066")
PART_OF = URIRef(OBO + "BFO_0000050")


def _extension_assocs(extensions, term="GO:0004672"):
    vals = ["MGI:MGI:1915834", "", "RO:0002327", term, "PMID:14627703", "ECO:0000314", "", "",
            "2020-10-09", "MGI", extensions, ""]
    report = assocparser.Report(group="unknown", dataset="unknown")
    assocs = to_association(vals, report=report, version="2.0").associations
    assert assocs, report.to_markdown()
    return assocs


def _typed_edges(model, relation):
    """(subject class, object class) CURIE-ish pairs of the model's edges with this relation."""
    def cls(node):
        types = [str(t).replace(OBO, "").replace("_", ":") for t in model.graph.objects(node, RDF.type)
                 if str(t).startswith(OBO)]
        return types[0] if types else str(node)
    return sorted((cls(s), cls(o)) for s, o in model.graph.subject_objects(relation))


def _individuals_of(model, curie):
    return set(model.graph.subjects(RDF.type, URIRef(OBO + curie.replace(":", "_"))))


@pytest.mark.parametrize("anatomy", ["EMAPA:16894", "ZFA:0000008", "XAO:0000010", "FBbt:00005106"])
def test_model_from_model_id_attaches_every_occurs_in_to_the_annotation_node(anatomy):
    # GPADs exported from a model: extensions are edges of the annotation's own node,
    # so they go back there as they are -- no nesting (CL part_of anatomy), whatever
    # the ontology of the terms.
    assocs = _extension_assocs("BFO:0000066(CL:0000540),BFO:0000066({})".format(anatomy))
    builder = gocam_builder.GoCamBuilder(parser_config=PARSER_CONFIG, modelstate="test")

    model = builder.make_model_from_model_id("random_model_4", assocs, nquads=True)

    assert model is not None, builder.errors.errors
    assert _typed_edges(model, OCCURS_IN) == sorted([("GO:0004672", "CL:0000540"), ("GO:0004672", anatomy)])
    assert _typed_edges(model, PART_OF) == []
    assert len(_individuals_of(model, "GO:0004672")) == 1


def test_model_from_model_id_does_not_split_occurs_in_of_one_ontology():
    # Two occurs_in terms of the same ontology stay on the one annotation node; the
    # per-gene translation makes two copies of the annotation, one per term.
    assocs = _extension_assocs("BFO:0000066(CL:0000540),BFO:0000066(CL:0000127)")
    builder = gocam_builder.GoCamBuilder(parser_config=PARSER_CONFIG, modelstate="test")

    model = builder.make_model_from_model_id("random_model_4", assocs, nquads=True)

    assert model is not None, builder.errors.errors
    [mf] = _individuals_of(model, "GO:0004672")
    assert _typed_edges(model, OCCURS_IN) == [("GO:0004672", "CL:0000127"), ("GO:0004672", "CL:0000540")]
    assert {s for s, _ in model.graph.subject_objects(OCCURS_IN)} == {mf}


def test_model_from_model_id_attaches_every_part_of_to_the_annotation_node():
    assocs = _extension_assocs("BFO:0000050(GO:0006468),BFO:0000050(GO:0007165)")
    builder = gocam_builder.GoCamBuilder(parser_config=PARSER_CONFIG, modelstate="test")

    model = builder.make_model_from_model_id("random_model_4", assocs, nquads=True)

    assert model is not None, builder.errors.errors
    assert _typed_edges(model, PART_OF) == [("GO:0004672", "GO:0006468"), ("GO:0004672", "GO:0007165")]


def test_per_gene_model_still_nests_repeated_occurs_in():
    # The MOD-GPAD (per gene) translation is unchanged: MF occurs_in CL part_of EMAPA
    assocs = _extension_assocs("BFO:0000066(CL:0000540),BFO:0000066(EMAPA:16894)")
    builder = gocam_builder.GoCamBuilder(parser_config=PARSER_CONFIG, modelstate="test")

    model = builder.make_model("MGI:MGI:1915834", assocs, nquads=True)

    assert model is not None, builder.errors.errors
    assert _typed_edges(model, OCCURS_IN) == [("GO:0004672", "CL:0000540")]
    assert _typed_edges(model, PART_OF) == [("CL:0000540", "EMAPA:16894")]


def _assocs_from_lines(*lines):
    report = assocparser.Report(group="unknown", dataset="unknown")
    assocs = []
    for vals in lines:
        assocs = assocs + to_association(list(vals), report=report, version="2.0").associations
    assert len(assocs) == len(lines), report.to_markdown()
    return assocs


def _line(eco="ECO:0000314", ref="PMID:14627703", with_from="", term="GO:0004672", extensions=""):
    return ["MGI:MGI:1915834", "", "RO:0002327", term, ref, eco, with_from, "", "2020-10-09", "MGI", extensions, ""]


def _model_for(assocs, per_gene):
    builder = gocam_builder.GoCamBuilder(parser_config=PARSER_CONFIG, modelstate="test")
    if per_gene:
        return builder.make_model("MGI:MGI:1915834", assocs, nquads=True)
    return builder.make_model_from_model_id("random_model_4", assocs, nquads=True)


def _evidence_per_axiom(model):
    """Number of lego:evidence values of each reified edge (owl:Axiom) of the model."""
    return sorted(len(list(model.graph.objects(axiom, LEGO_EVIDENCE)))
                  for axiom in model.graph.subjects(RDF.type, OWL.Axiom))


LEGO_EVIDENCE = URIRef("http://geneontology.org/lego/evidence")
ENABLED_BY = URIRef("http://purl.obolibrary.org/obo/RO_0002333")


def test_annotation_lines_are_not_collapsed():
    # Same gene, relation, term and extensions; only the evidence differs
    assocs = _assocs_from_lines(_line(eco="ECO:0000314"), _line(eco="ECO:0000315"), _line(ref="PMID:11111111"))
    ca_set = collapsed_assoc.CollapsedAssociationSet(GO_ONTO, None)

    ca_set.add_associations(assocs)

    assert [len(ca.lines) for ca in ca_set] == [1, 1, 1]
    assert [ca.lines[0].evidence_code for ca in ca_set] == ["ECO:0000314", "ECO:0000315", "ECO:0000314"]


@pytest.mark.parametrize("per_gene", [True, False], ids=["per-gene model", "model from model ID"])
def test_same_annotation_with_different_evidence_makes_one_subgraph_per_line(per_gene):
    assocs = _assocs_from_lines(_line(eco="ECO:0000314", extensions="BFO:0000066(GO:0005829)"),
                                _line(eco="ECO:0000315", extensions="BFO:0000066(GO:0005829)"))

    model = _model_for(assocs, per_gene)

    assert len(_individuals_of(model, "GO:0004672")) == 2
    assert len(list(model.graph.subject_objects(ENABLED_BY))) == 2
    # Two annotations of two edges (enabled_by, occurs_in), each edge with its own single evidence
    assert _evidence_per_axiom(model) == [1, 1, 1, 1]
    assert len(set(model.graph.objects(None, LEGO_EVIDENCE))) == 4


@pytest.mark.parametrize("per_gene", [True, False], ids=["per-gene model", "model from model ID"])
def test_identical_annotation_lines_are_not_merged(per_gene):
    model = _model_for(_assocs_from_lines(_line(), _line()), per_gene)

    assert len(_individuals_of(model, "GO:0004672")) == 2
    assert _evidence_per_axiom(model) == [1, 1]


def _evidence_withs(model):
    return sorted(str(o) for o in model.graph.objects(None, URIRef("http://geneontology.org/lego/evidence-with")))


def test_per_gene_model_makes_one_subgraph_per_alternative_with_from():
    # In a MOD GPAD the "|"-separated with/froms are separate pieces of evidence
    assocs = _assocs_from_lines(_line(eco="ECO:0000316", with_from="MGI:MGI:1929608|MGI:MGI:1915835"))

    model = _model_for(assocs, per_gene=True)

    assert len(_individuals_of(model, "GO:0004672")) == 2
    assert _evidence_per_axiom(model) == [1, 1]
    assert _evidence_withs(model) == ["MGI:MGI:1915835", "MGI:MGI:1929608"]


@pytest.mark.parametrize("with_from", [
    "MGI:MGI:1929608|MGI:MGI:1915835",
    "MGI:MGI:1929608,MGI:MGI:1915835",  # not sorted
    "MGI:MGI:1929608,MGI:MGI:1915835|MGI:MGI:1915834",
    "MGI:MGI:1929608",
])
def test_model_from_model_id_keeps_the_with_from_of_a_line_on_one_evidence(with_from):
    # A GPAD exported from a model has one line per evidence, with the evidence's with/from as it is in the model
    assocs = _assocs_from_lines(_line(eco="ECO:0000316", with_from=with_from))

    model = _model_for(assocs, per_gene=False)

    assert len(_individuals_of(model, "GO:0004672")) == 1
    assert _evidence_per_axiom(model) == [1]
    assert _evidence_withs(model) == [with_from]


def test_model_from_model_id_without_with_from_has_no_evidence_with():
    model = _model_for(_assocs_from_lines(_line()), per_gene=False)

    assert _evidence_withs(model) == []


def _edges(model, relation_curie):
    return _typed_edges(model, URIRef(OBO + relation_curie.replace(":", "_")))


@pytest.mark.parametrize("relation", [
    "RO:0002297",  # results in formation of: its label is not in the relation lookup's RO, so it used to be dropped
    "RO:0002313",  # transports or maintains localization of: used to become RO:0004009 (has primary input)
    "RO:0002233",
    "RO:0004009",
])
def test_model_from_model_id_keeps_the_extension_relation_as_given(relation):
    assocs = _extension_assocs("{}(EMAPA:16894)".format(relation))
    builder = gocam_builder.GoCamBuilder(parser_config=PARSER_CONFIG, modelstate="test")

    model = builder.make_model_from_model_id("random_model_4", assocs, nquads=True)

    assert model is not None, builder.errors.errors
    assert _edges(model, relation) == [("GO:0004672", "EMAPA:16894")]
    other = {"RO:0002297", "RO:0002313", "RO:0002233", "RO:0004009"} - {relation}
    assert [_edges(model, r) for r in sorted(other)] == [[], [], []]


def test_per_gene_model_still_translates_the_extension_relation():
    # The MOD-GPAD (per gene) translation is unchanged
    assocs = _extension_assocs("RO:0002313(EMAPA:16894)")
    builder = gocam_builder.GoCamBuilder(parser_config=PARSER_CONFIG, modelstate="test")

    model = builder.make_model("MGI:MGI:1915834", assocs, nquads=True)

    assert model is not None, builder.errors.errors
    assert _edges(model, "RO:0004009") == [("GO:0004672", "EMAPA:16894")]
    assert _edges(model, "RO:0002313") == []
