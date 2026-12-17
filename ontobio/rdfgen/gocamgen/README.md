## Translating GPAD to GO-CAM models with `gocamgen`
```
bin/validate.py -v gpad2gocams --gpad_path gpad2.0.zfin --gpi_path zfin.gpi2 --target target/zfin_models/ --ontology go.json --ontology ro.json --ttl
```
The args:
* `-v gpad2gocams` (the specific command within `validate.py`; this does what it sounds like it will do)
* `--gpad_path` and `--gpi_path` (paths to source GPAD and GPI files)
* `--target` (destination folder for model files)
* `--ontology go.json` and `--ontology ro.json` (these are the two ontology files we need, for now)
* `--ttl` (output to TTL format; omit this flag to output all models to a single [N-Quads](https://en.wikipedia.org/wiki/N-Triples#N-Quads) `.nq` file)

For `--ontology`, any format accepted by ontobio's ontology parsers is acceptable here. I used JSON 
([obographs](http://https//github.com/geneontology/obographs) standard) files since this will be the 
format they are in when the cmd is run within the GO pipeline. It also gets around ontobio calling 
out to owltools to process the ontology files.

To get `go.json` and `ro.json`, download [go.owl](http://purl.obolibrary.org/obo/go.owl) and 
[ro.owl](http://purl.obolibrary.org/obo/ro.owl) and convert them to JSON using the 
[robot](http://robot.obolibrary.org/) tool. For example:
```
robot convert -i go.owl -o go.json
```
After all of this, you should get a bunch of `.ttl` files to load into a [Noctua](https://github.com/geneontology/noctua) stack.

## Regenerating existing models from per-model GPADs with `gpads2gocams`
`gpad2gocams --group_by_model --model_annotations` converts one GPAD per call and loads the
ontologies every time (about 30 seconds). To convert a folder of per-model GPADs, as exported by
minerva (`<model-id>.gpad`, every line carrying `noctua-model-id=gomodel:<model-id>`), use the
batch command, which loads the ontologies once and converts the files in worker processes:
```
bin/validate.py gpads2gocams --gpad_dir gpad_sae/ --model_annotations_dir noctua-models/models/ \
    --target models_sae/ --incomplete_dir models_sae_incomplete/ --report results.tsv \
    --ontology go.json --ontology ro.json --jobs 8
```
The args:
* `--gpad_dir` (folder of `<model-id>.gpad` files; one model per file)
* `--model_annotations_dir` (folder holding each model's existing `<model-id>.ttl`; its model-level
annotations such as title, state, taxon, contributors and dates are carried over to the new model)
* `--target` (destination folder; receives `<model-id>.ttl` only for models that translated completely)
* `--incomplete_dir` (optional; receives the TTL of models where some annotations could not be translated)
* `--report` (TSV with one row per GPAD file; default `<target>/gocamgen_results.tsv`)
* `--jobs` (worker processes; default 1)
* `--model_comment` (optional; text added to every new model as a model-level `rdfs:comment`, next to
the comments carried over from its existing TTL, e.g. to record which process regenerated it and when)

Each model gets one row in the report (`Model ID`, `Status`, `Annotations`, `Detail`) with a status of
`converted`, `incomplete` (annotations left untranslated; not written to `--target`), `failed`
(a GPAD line the parser rejected, a GPAD naming another model, no existing TTL, or an error; `Detail`
says which) or `no_annotations` (a header-only GPAD). One model failing does not stop the others. The
command exits non-zero only when it cannot start (no `.gpad` files, ShEx shapes or `groups.yaml` not
downloadable) or when no model at all was converted.
