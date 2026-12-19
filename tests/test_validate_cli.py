from pathlib import Path

from rdflib import Graph, Literal, URIRef
from rdflib.namespace import DC

import pytest
from click.testing import CliRunner
from bin.validate import produce, gpad2gocams, gpads2gocams
import os
import requests

from ontobio import OntologyFactory
from ontobio.io import assocparser
from ontobio.io.gafparser import GafParser
from ontobio.io.gpadparser import GpadParser


@pytest.fixture
def runner():
    return CliRunner()


@pytest.fixture()
def go_json():
    url = 'http://snapshot.geneontology.org/ontology/go-basic.json'
    file_path = os.path.join(os.getcwd(), 'go-basic.json')
    response = requests.get(url)
    if response.status_code == 200:
        with open(file_path, 'wb') as f:
            f.write(response.content)
    else:
        pytest.fail(f'Failed to download file: {url} with status code: {response.status_code}')

    return file_path


@pytest.mark.slow
def test_slow_function():
    import time
    time.sleep(10)  # Simulate a slow test
    assert True


def test_fast_function():
    assert True


# (dataset, group) tuples, adjust as needed for full testing
datasets_to_test = [
    # ("zfin", "zfin"),
    # ("mgi", "mgi"),
    ("goa_cow", "goa"),
    # ("cgd", "cgd"),
    # ("tair", "tair"),
]


# Test function that uses the fixtures

@pytest.mark.slow
def test_gaf_setup(runner, go_json):
    for dataset, group in datasets_to_test:
        print(f"Testing {dataset} from {group}")
        # Ensure that the required files are created
        base_path = Path(__file__).parent / "resources"
        metadata = base_path / "metadata"
        assert os.path.exists(metadata), f"Metadata directory does not exist: {metadata}"
        assert os.path.exists(go_json), f"go-basic.json file does not exist: {go_json}"

        result = runner.invoke(produce, [
            '-m', metadata,
            '--gpad',
            '-t', '.',
            '-o', 'go-basic.json',
            '--base-download-url', 'http://skyhook.berkeleybop.org/snapshot/',
            '--only-dataset', dataset,
            '--gpad-gpi-output-version', '2.0',
            group
        ])

        print(f"Exit Code: {result.exit_code}")
        print(f"Standard Output: {result.stdout}")

        test_path = Path(__file__).parent / "groups" / group / f"{dataset}.gaf.gz"

        # Try finding the file in the root directory (for Makefile execution)
        root_path = Path(__file__).parent.parent / "groups" / group / f"{dataset}.gaf.gz"
        # Check which path exists and return the correct one
        if test_path.exists():
            zipped_gaf = test_path
            base_gaf_path = Path(__file__).parent / "groups" / group
        elif root_path.exists():
            zipped_gaf = root_path
            base_gaf_path = Path(__file__).parent.parent / "groups" / group
        else:
            raise FileNotFoundError(f"Could not find {dataset}.gaf.gz in either {test_path} or {root_path}")

        assert os.path.exists(zipped_gaf)

        assert os.path.exists(base_path)

        print("zipped gaf path", zipped_gaf)
        assert os.path.exists(zipped_gaf)

        unzipped_gaf = base_gaf_path / f"{dataset}.gaf"

        assert os.path.exists(unzipped_gaf)

        ontology = "go"
        ontology_graph = OntologyFactory().create(ontology, ignore_cache=True)

        gaf_parser = GafParser(config=assocparser.AssocParserConfig(ontology=ontology_graph))

        # Open the GAF file and pass the file object to the parser
        with unzipped_gaf.open('r') as gaf_file:
            results = gaf_parser.parse(gaf_file)

        assert len(results) > 0
        print(metadata)

        base_config_path = Path(__file__).parent / "resources"

        metadata = base_config_path / "metadata"
        datasets = metadata / "datasets"
        assert os.path.exists(datasets)
        assert os.path.exists(metadata)

        gpad_parser = GpadParser(config=assocparser.AssocParserConfig(ontology=ontology_graph))

        unzipped_gaf = base_gaf_path / f"{dataset}.gaf"
        gpad_path = base_gaf_path / f"{dataset}.gpad"

        # Open the GPAD file and parse
        with gpad_path.open('r') as gpad_file:
            gpad_results = gpad_parser.parse(gpad_file)

        # Open the GAF file and parse
        with unzipped_gaf.open('r') as gaf_file:
            results = gaf_parser.parse(gaf_file)

        assert gaf_parser.version == "2.2"
        assert len(results) > 0
        for result in results:
            if hasattr(result, 'subject'):
                assert not result.subject.id.namespace == "PR"

        assert gpad_parser.version == '2.0'
        assert len(gpad_results) > 0


def _write_model_gpad(path, genes, props="creation-date=2020-09-17"):
    lines = ["!gpad-version: 2.0\n"]
    for gene in genes:
        lines.append("\t".join([gene, "", "RO:0002327", "GO:0003674", "PMID:14627703", "ECO:0000314", "", "",
                                "2020-10-09", "MGI", "", props]) + "\n")
    path.write_text("".join(lines))
    return str(path)


def _gpad2gocams_args(gpad, target, gpi=True):
    gpi_args = ["-i", "tests/resources/mgi2.test_entities.gpi"] if gpi else []
    return ["-g", gpad, "-t", str(target), "-o", "tests/resources/go-binding.json",
            "-o", "tests/resources/ro-gp2term-20210723.json"] + gpi_args


def test_gpad2gocams_group_by_model_writes_one_ttl_named_after_gpad(runner, tmp_path):
    gpad = _write_model_gpad(tmp_path / "random_model_4.gpad", ["MGI:MGI:1915834", "MGI:MGI:1929608"])
    target = tmp_path / "out"
    target.mkdir()

    result = runner.invoke(gpad2gocams, _gpad2gocams_args(gpad, target) + ["--ttl", "--group_by_model"])

    assert result.exit_code == 0, result.output
    assert sorted(p.name for p in target.glob("*.ttl")) == ["random_model_4.ttl"]


def test_gpad2gocams_group_by_model_writes_nothing_when_gpad_line_dropped(runner, tmp_path):
    # The GPAD parser drops the line for the gene missing from the GPI, so the model would be incomplete
    gpad = _write_model_gpad(tmp_path / "random_model_4.gpad", ["MGI:MGI:1915834", "MGI:MGI:9999999"])
    target = tmp_path / "out"
    target.mkdir()

    result = runner.invoke(gpad2gocams, _gpad2gocams_args(gpad, target) + ["--ttl", "--group_by_model"])

    assert result.exit_code == 1
    assert list(target.glob("*.ttl")) == []
    assert "MGI:MGI:9999999" in (target / "random_model_4.gocamgen.report").read_text()



ORIGINAL_MODEL_TTL = """
@prefix dc: <http://purl.org/dc/elements/1.1/> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .

<http://model.geneontology.org/5824c51a00000007> a owl:Ontology ;
    dc:title "Aatf regulates apoptosis (curator title)" ;
    <http://geneontology.org/lego/modelstate> "production" ;
    <https://w3id.org/biolink/vocab/in_taxon> <http://purl.obolibrary.org/obo/NCBITaxon_10090> .
"""


def test_gpad2gocams_group_by_model_carries_over_model_annotations_without_gpi(runner, tmp_path):
    gpad = _write_model_gpad(tmp_path / "5824c51a00000007.gpad", ["MGI:MGI:1915834", "MGI:MGI:1929608"],
                             props="noctua-model-id=gomodel:5824c51a00000007")
    original = tmp_path / "original.ttl"
    original.write_text(ORIGINAL_MODEL_TTL)
    target = tmp_path / "out"
    target.mkdir()

    result = runner.invoke(gpad2gocams, _gpad2gocams_args(gpad, target, gpi=False) +
                           ["--ttl", "--group_by_model", "--model_annotations", str(original)])

    assert result.exit_code == 0, result.output
    written = Graph().parse(str(target / "5824c51a00000007.ttl"), format="turtle")
    model_iri = URIRef("http://model.geneontology.org/5824c51a00000007")
    assert list(written.objects(model_iri, DC.title)) == [Literal("Aatf regulates apoptosis (curator title)")]
    assert list(written.objects(model_iri, URIRef("http://geneontology.org/lego/modelstate"))) == [Literal("production")]
    assert list(written.objects(model_iri, URIRef("https://w3id.org/biolink/vocab/in_taxon"))) == \
        [URIRef("http://purl.obolibrary.org/obo/NCBITaxon_10090")]


def test_gpad2gocams_model_annotations_fails_when_model_missing(runner, tmp_path):
    gpad = _write_model_gpad(tmp_path / "random_model_4.gpad", ["MGI:MGI:1915834"])
    original = tmp_path / "original.ttl"
    original.write_text(ORIGINAL_MODEL_TTL)  # Has only 5824c51a00000007
    target = tmp_path / "out"
    target.mkdir()

    result = runner.invoke(gpad2gocams, _gpad2gocams_args(gpad, target, gpi=False) +
                           ["--ttl", "--group_by_model", "--model_annotations", str(original)])

    assert result.exit_code == 1
    assert list(target.glob("*.ttl")) == []


@pytest.mark.parametrize("extra_args", [
    ["--model_annotations", "ORIGINAL"],  # Needs --group_by_model
    ["--group_by_model", "--model_annotations", "ORIGINAL", "--modelstate", "production"],  # State comes from original
])
def test_gpad2gocams_model_annotations_usage_errors(runner, tmp_path, extra_args):
    gpad = _write_model_gpad(tmp_path / "5824c51a00000007.gpad", ["MGI:MGI:1915834"])
    original = tmp_path / "original.ttl"
    original.write_text(ORIGINAL_MODEL_TTL)
    target = tmp_path / "out"
    target.mkdir()
    extra_args = [str(original) if a == "ORIGINAL" else a for a in extra_args]

    result = runner.invoke(gpad2gocams, _gpad2gocams_args(gpad, target) + ["--ttl"] + extra_args)

    assert result.exit_code == 2
    assert list(target.glob("*.ttl")) == []


def test_gpad2gocams_requires_gpi_without_group_by_model(runner, tmp_path):
    gpad = _write_model_gpad(tmp_path / "random_model_4.gpad", ["MGI:MGI:1915834"])
    target = tmp_path / "out"
    target.mkdir()

    result = runner.invoke(gpad2gocams, _gpad2gocams_args(gpad, target, gpi=False) + ["--ttl"])

    assert result.exit_code == 2
    assert list(target.glob("*.ttl")) == []


def _gpads2gocams_dirs(tmp_path, models):
    """models: {model_id: [gene, ...] or None for a GPAD with a line the parser rejects}. Returns the CLI args."""
    gpad_dir = tmp_path / "gpad_sae"
    originals = tmp_path / "models"
    gpad_dir.mkdir()
    originals.mkdir()
    for model_id, genes in models.items():
        gpad = gpad_dir / "{}.gpad".format(model_id)
        if genes is None:
            gpad.write_text("!gpad-version: 2.0\nMGI:MGI:1915834\t\tRO:0002327\n")
        else:
            _write_model_gpad(gpad, genes, props="noctua-model-id=gomodel:{}".format(model_id))
        (originals / "{}.ttl".format(model_id)).write_text(
            ORIGINAL_MODEL_TTL.replace("5824c51a00000007", model_id))
    return ["--gpad_dir", str(gpad_dir), "--model_annotations_dir", str(originals),
            "--target", str(tmp_path / "models_sae"),
            "-o", "tests/resources/go-binding.json", "-o", "tests/resources/ro-gp2term-20210723.json"]


def test_gpads2gocams_converts_each_model_and_reports_all(runner, tmp_path):
    args = _gpads2gocams_dirs(tmp_path, {"aaaa000000000001": ["MGI:MGI:1915834", "MGI:MGI:1929608"],
                                         "bbbb000000000002": None})
    report = tmp_path / "results.tsv"

    result = runner.invoke(gpads2gocams, args + ["--report", str(report), "--jobs", "2",
                                                 "--incomplete_dir", str(tmp_path / "incomplete")])

    assert result.exit_code == 0, result.output
    assert sorted(p.name for p in (tmp_path / "models_sae").iterdir()) == ["aaaa000000000001.ttl"]
    rows = [line.split("\t") for line in report.read_text().splitlines()]
    assert rows[0] == ["Model ID", "Status", "Annotations", "Detail"]
    assert [(r[0], r[1]) for r in rows[1:]] == [("aaaa000000000001", "converted"), ("bbbb000000000002", "failed")]
    assert "1 converted" in result.output and "1 failed" in result.output
    assert (tmp_path / "incomplete").is_dir()


def test_gpads2gocams_report_defaults_into_target(runner, tmp_path):
    args = _gpads2gocams_dirs(tmp_path, {"aaaa000000000001": ["MGI:MGI:1915834"]})

    result = runner.invoke(gpads2gocams, args)

    assert result.exit_code == 0, result.output
    assert (tmp_path / "models_sae" / "gocamgen_results.tsv").is_file()


def test_gpads2gocams_model_comment_is_written_to_each_model(runner, tmp_path):
    from rdflib import Graph, URIRef
    from rdflib.namespace import RDFS
    args = _gpads2gocams_dirs(tmp_path, {"aaaa000000000001": ["MGI:MGI:1915834"]})
    comment = "Model derived from GPAD output as part of standard annotation/GO-CAM splitting. 2026-12-21."

    result = runner.invoke(gpads2gocams, args + ["--model_comment", comment])

    assert result.exit_code == 0, result.output
    written = Graph().parse(str(tmp_path / "models_sae" / "aaaa000000000001.ttl"), format="turtle")
    comments = [str(c) for c in written.objects(URIRef("http://model.geneontology.org/aaaa000000000001"),
                                                RDFS.comment)]
    assert comment in comments


def test_gpads2gocams_fails_without_gpads(runner, tmp_path):
    args = _gpads2gocams_dirs(tmp_path, {})

    result = runner.invoke(gpads2gocams, args)

    assert result.exit_code == 1
    assert "No .gpad files" in result.output


def test_gpads2gocams_fails_when_nothing_converted_but_writes_report(runner, tmp_path):
    args = _gpads2gocams_dirs(tmp_path, {"bbbb000000000002": None})
    report = tmp_path / "results.tsv"

    result = runner.invoke(gpads2gocams, args + ["--report", str(report)])

    assert result.exit_code == 1
    assert "bbbb000000000002\tfailed" in report.read_text()
    assert list((tmp_path / "models_sae").glob("*.ttl")) == []


def test_gpads2gocams_converts_a_model_with_an_obsolete_term(runner, tmp_path):
    # GO:0016458 is obsolete without a replacement: the term of the original model is kept
    args = _gpads2gocams_dirs(tmp_path, {"aaaa000000000001": ["MGI:MGI:1915834"]})
    gpad = tmp_path / "gpad_sae" / "aaaa000000000001.gpad"
    gpad.write_text(gpad.read_text().replace("GO:0003674", "GO:0016458"))
    report = tmp_path / "results.tsv"

    result = runner.invoke(gpads2gocams, args + ["-o", "tests/resources/obsolete.json", "--report", str(report)])

    assert result.exit_code == 0, result.output
    rows = [line.split("\t") for line in report.read_text().splitlines()]
    assert rows[1] == ["aaaa000000000001", "converted", "1", "Obsolete term(s) kept: GO:0016458"]
    from rdflib import Graph, URIRef
    written = Graph().parse(str(tmp_path / "models_sae" / "aaaa000000000001.ttl"), format="turtle")
    assert len(list(written.subjects(None, URIRef("http://purl.obolibrary.org/obo/GO_0016458")))) == 1
