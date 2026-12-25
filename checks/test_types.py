"""The kinds of resource, product and process (Vocabulary/types.ttl) and what a member of each has to have
(Vocabulary/types.shacl.ttl): one tree, rooted in CSS; the asset types ARSO recognises are kinds; every required
meaning is a meaning of the lab vocabulary; and members with and without what their kind requires are told apart.

    python -m pytest checks
"""
from pathlib import Path

import json
import os

import pytest

rdflib = pytest.importorskip("rdflib")
pyshacl = pytest.importorskip("pyshacl")
from rdflib import BNode, Literal, Namespace, RDF, RDFS, OWL, URIRef  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
TYPES = ROOT / "Vocabulary" / "types.ttl"
SHAPES = ROOT / "Vocabulary" / "types.shacl.ttl"
VOCABULARY = ROOT / "Vocabulary" / "capabilities.ttl"
ARSO_FILE = ROOT / "ARSO" / "ARSO_AAS.ttl"
LAB = Namespace("https://smartproductionlab.aau.dk/semantics/")
ARSO = Namespace("https://w3id.org/2025/arso#")
CSS = Namespace("http://www.w3id.org/hsu-aut/css#")
SH = Namespace("http://www.w3.org/ns/shacl#")
BASE = "https://smartproductionlab.aau.dk/"
ROOTS = {CSS.Resource, CSS.Product, CSS.Process}


def graph(*paths):
    g = rdflib.Graph()
    for p in paths:
        g.parse(p, format="turtle")
    return g


@pytest.fixture(scope="module")
def types():
    return graph(TYPES)


def kinds(g):
    return {c for c in g.subjects(RDF.type, OWL.Class) if isinstance(c, URIRef)}


def test_the_kinds_form_one_tree_rooted_in_css(types):
    found = kinds(types)
    assert {URIRef(BASE + k) for k in ("Resource", "Product", "Part", "Process")} <= found
    # A part is no product: it has no recipe of its own.
    assert URIRef(BASE + "Product") not in set(types.transitive_objects(URIRef(BASE + "Part/Container/Vial"), RDFS.subClassOf))
    for c in found:
        parents = list(types.objects(c, RDFS.subClassOf))
        assert len(parents) == 1, f"{c} has {len(parents)} parents"
        assert parents[0] in found or parents[0] in ROOTS, f"{c}: {parents[0]} is no kind"
    # No cycle: every kind reaches a root of CSS.
    for c in found:
        seen, at = set(), c
        while at not in ROOTS:
            assert at not in seen, f"cycle at {at}"
            seen.add(at)
            at = types.value(at, RDFS.subClassOf)


def test_the_kinds_are_the_asset_types_the_aass_have():
    """Their IRIs are below the lab's base, not in its vocabulary's namespace; the asset types by which ARSO
    recognises a module's, a component's and a system's AAS are kinds."""
    g = graph(TYPES, ARSO_FILE)
    found = kinds(graph(TYPES))
    assert all(str(c).startswith(BASE) and not str(c).startswith(str(LAB)) for c in found)
    recognised = {URIRef(str(o)) for o in g.objects(None, URIRef(str(ARSO) + "assetType"))}
    assert recognised and recognised <= found
    shuttle = URIRef(BASE + "Resource/Component/Shuttle")
    assert g.value(shuttle, RDFS.subClassOf) == URIRef(BASE + "Resource")


def test_protocol_is_no_kind(types):
    assert not [c for c in kinds(types) if any(p in str(c) for p in ("Mqtt", "Opcua", "OPCUA", "MQTT"))]


def required(shapes):
    """(target class, path, required class) of every requirement in the shapes."""
    for shape in shapes.subjects(RDF.type, SH.NodeShape):
        target = shapes.value(shape, SH.targetClass)
        for prop in shapes.objects(shape, SH.property):
            yield target, shapes.value(prop, SH.path), shapes.value(shapes.value(prop, SH.qualifiedValueShape), SH["class"])


def test_shapes_target_kinds_and_require_the_vocabularys_meanings(types):
    shapes, vocabulary = graph(SHAPES), graph(VOCABULARY)
    found = list(required(shapes))
    assert len(found) >= 10
    for target, path, meaning in found:
        assert target in kinds(types), f"{target} is no kind"
        assert path in (LAB.hasProperty, LAB.hasPoint)
        assert (meaning, RDF.type, OWL.Class) in vocabulary, f"{meaning} is not in the vocabulary"
        if path == LAB.hasProperty:
            # A property a member has to have is state: it has one value or a set.
            assert (meaning, LAB.cardinality, None) in vocabulary, f"{meaning} has no lab:cardinality"
        else:
            assert (meaning, RDFS.subClassOf, CSS.Property) not in vocabulary, f"{meaning} is a property, not a point"


def test_how_a_property_is_compared_is_one_of_the_known_ways():
    """lab:comparedAs (0.35): one way per property; every value a product can require has a value type to compare."""
    vocabulary = graph(VOCABULARY)
    found = list(vocabulary.subject_objects(LAB.comparedAs))
    assert len(found) == len({s for s, _ in found}) >= 9
    for prop, how in found:
        assert str(how) in {"Setting", "Guarantee", "Characteristic", "Result", "Material"}, prop
        assert (prop, LAB.valueType, None) in vocabulary, prop


EX = Namespace("https://smartproductionlab.aau.dk/example/types#")
VIAL = URIRef(BASE + "Product/VialProduct")
PLANAR_SHUTTLE = URIRef(BASE + "Resource/Component/Shuttle/PlanarShuttle")
MODULE = URIRef(BASE + "Resource/Module/StopperingModule")
LIQUID_PRODUCT = ("InnerDiameter", "InnerBottomHeight", "RimHeight", "ContentVolume", "HeldBy")
SHUTTLE = ("OccupiedBy", "Location", "AbsoluteX", "AbsoluteY", "AbsoluteYaw")
TABLE = URIRef(BASE + "Resource/System/PlanarTable")


def member(g, name, kind, properties=(), points=()):
    it = EX[name]
    g.add((it, RDF.type, kind))
    for p in properties:
        g.add((it, LAB.hasProperty, EX[f"{name}_{p}"]))
        g.add((EX[f"{name}_{p}"], RDF.type, LAB[p]))
    for p in points:
        g.add((it, LAB.hasPoint, EX[f"{name}_{p}"]))
        g.add((EX[f"{name}_{p}"], RDF.type, LAB[p]))
    return g


def members(drop=None):
    g = rdflib.Graph()
    member(g, "Vial1", VIAL, [p for p in LIQUID_PRODUCT if p != drop])
    member(g, "Shuttle1", PLANAR_SHUTTLE, [p for p in SHUTTLE if p != drop], [p for p in ("Mount",) if p != drop])
    member(g, "Module1", MODULE, [p for p in ("OccupiedBy",) if p != drop])
    member(g, "Table1", TABLE, points=[p for p in ("TableBase",) if p != drop])
    return g


def validate(data):
    ok, _, text = pyshacl.validate(data, shacl_graph=graph(SHAPES), ont_graph=graph(TYPES), inference="rdfs")
    return ok, text


def test_members_with_what_their_kind_requires_conform():
    ok, text = validate(members())
    assert ok, text


@pytest.mark.parametrize("missing, message", [
    ("InnerBottomHeight", "a liquid product has no lab:InnerBottomHeight"),     # the vial product: of LiquidProduct
    ("HeldBy", "a product has no lab:HeldBy"),                                  # and of Product
    ("Mount", "a shuttle has no lab:Mount"),                                     # the planar shuttle: of Shuttle
    ("AbsoluteY", "a shuttle has no lab:AbsoluteY"),
    ("OccupiedBy", "a module has no lab:OccupiedBy"),                           # the module: of Module
    ("TableBase", "a planar table has no lab:TableBase"),
])
def test_a_member_missing_what_a_kind_above_it_requires_is_found(missing, message):
    ok, text = validate(members(drop=missing))
    assert not ok and message in text, text


# ── aas-model's Type AASs against the kinds ─────────────────────────────────────────────────────────────────────
# aas-model builds a Type AAS per kind with a type and exports it (examples/aas/types/). Beside this repository (or
# $AAS_MODEL naming it), each one is checked against its kind here too, so that a change of the ontology that the types
# no longer fit fails in the ontology's checks.

AAS_MODEL = Path(os.environ.get("AAS_MODEL") or ROOT.parent / "aas-model")
TYPE_FILES = sorted((AAS_MODEL / "examples" / "aas" / "types").glob("*.json"))


def type_documents():
    found = {}
    for path in TYPE_FILES:
        document = json.loads(path.read_text(encoding="utf-8"))
        found[document["assetAdministrationShells"][0]["id"]] = document
    return found


def mandatory_meanings(document):
    """The supplemental semantic ids of mandatory elements: in Variables/Knowledge, and among the coordinates."""
    knowledge, points = set(), set()

    def one(element):
        return any(q.get("type") == "SMT/Cardinality" and q.get("value") in ("One", "OneToMany")
                   for q in element.get("qualifiers", ()))

    def walk(element, path, required):
        required = required and one(element)
        meanings = {s["keys"][0]["value"] for s in element.get("supplementalSemanticIds", ())}
        if required and path.startswith("Variables/Knowledge/") and path.count("/") == 2:
            knowledge.update(meanings)
        if required and path.startswith("Variables/Measurements/Coordinates/") and path.count("/") == 3:
            points.update(meanings)
        if element.get("modelType") == "SubmodelElementCollection":
            for child in element.get("value", []):
                walk(child, f"{path}/{child['idShort']}", required)

    for submodel in document["submodels"]:
        for element in submodel.get("submodelElements", []):
            walk(element, f"{submodel['idShort']}/{element['idShort']}", one(submodel))
    return {LAB.hasProperty: knowledge, LAB.hasPoint: points}


def test_a_module_is_called_module_and_nothing_else(types):
    """One word for one thing (types 0.4): "station" stands only where the vocabulary says not to use it."""
    said = {str(p.relative_to(ROOT)): n for p in sorted(ROOT.rglob("*.ttl")) if (n := p.read_text(encoding="utf-8").lower().count("station"))}
    assert said == {"Vocabulary/types.ttl": 2}


@pytest.mark.skipif(not TYPE_FILES, reason=f"no Type AASs at {AAS_MODEL} (clone AAU-AASPIRE/aas-model beside this)")
def test_aas_models_type_aass_fit_the_kinds_and_their_shapes(types):
    documents, shapes = type_documents(), graph(SHAPES)
    requirements = list(required(shapes))
    assert len(documents) >= 15
    for identifier, document in documents.items():
        shell = document["assetAdministrationShells"][0]
        kind = URIRef(shell["assetInformation"]["assetType"])
        assert kind in kinds(types), f"{shell['idShort']}: {kind} is no kind"
        parent = shell.get("derivedFrom")
        if parent:
            above = documents[parent["keys"][-1]["value"]]["assetAdministrationShells"][0]
            assert types.value(kind, RDFS.subClassOf) == URIRef(above["assetInformation"]["assetType"]), shell["idShort"]
        classes = set(types.transitive_objects(kind, RDFS.subClassOf))
        have = mandatory_meanings(document)
        for target, path, meaning in requirements:
            if target in classes:
                assert str(meaning) in have[path], f"{shell['idShort']}: {meaning} is not mandatory"
