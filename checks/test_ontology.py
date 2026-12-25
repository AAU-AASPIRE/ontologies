"""Consistency aid for the design guide (not part of the software's tests, and not a validation
of the models): every ontology file parses, the set is consistent under OWL RL, and the worked
filling-line example (PPRL/examples/filling-line.ttl) behaves as the design intends. The kinds of
resource, product and process and their shapes: test_types.py.

    python -m pytest ontology/checks
"""
from pathlib import Path

import pytest

rdflib = pytest.importorskip("rdflib")
owlrl = pytest.importorskip("owlrl")
pyshacl = pytest.importorskip("pyshacl")
from rdflib import Namespace, RDF  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
PPRL = Namespace("https://w3id.org/2025/pprl#")
CSS = Namespace("http://www.w3id.org/hsu-aut/css#")
EX = Namespace("https://smartproductionlab.aau.dk/example/filling-line#")
ERR = Namespace("http://www.daml.org/2002/03/agents/agent-ont#")
EXAMPLE = ROOT / "PPRL" / "examples" / "filling-line.ttl"
GRAPH = ROOT / "PPRL" / "examples" / "filling-slice-graph.ttl"
G = Namespace("https://smartproductionlab.aau.dk/example/filling-slice-graph#")
LAB = Namespace("https://smartproductionlab.aau.dk/semantics/")
RULES = ROOT / "PPRL" / "PPRL-rules.shacl.ttl"
# SHACL shapes (*.shacl.ttl) are rules, not ontology: they are left out of the OWL RL closure.
ONTOLOGIES = [p for p in sorted(ROOT.rglob("*.ttl")) if p.parent.name != "examples" and not p.name.endswith(".shacl.ttl")]


def graph(*paths):
    g = rdflib.Graph()
    for p in paths:
        g.parse(p, format="turtle")
    return g


def errors(g):
    return sorted(str(o) for o in g.objects(None, ERR.error))


@pytest.mark.parametrize("path", sorted(ROOT.rglob("*.ttl")), ids=lambda p: p.relative_to(ROOT).as_posix())
def test_every_file_parses(path):
    assert len(graph(path)) > 0


def test_the_whole_set_is_consistent():
    """AAS, CSS, APSO, ARSO, AProSO and PPRL together, with the example: no OWL RL inconsistency."""
    g = graph(*ONTOLOGIES, EXAMPLE, GRAPH)
    owlrl.DeductiveClosure(owlrl.OWLRL_Semantics).expand(g)
    assert errors(g) == []


def test_every_import_resolves_to_a_file():
    defined = set()
    imported = set()
    for p in ONTOLOGIES:
        g = graph(p)
        defined |= {str(s) for s in g.subjects(RDF.type, rdflib.OWL.Ontology)}
        imported |= {str(o) for o in g.objects(None, rdflib.OWL.imports)}
    assert imported - defined == set()


@pytest.fixture(scope="module")
def closure():
    g = graph(ROOT / "CSS" / "CSS-Ontology.ttl", ROOT / "PPRL" / "PPRL.ttl", EXAMPLE)
    owlrl.DeductiveClosure(owlrl.OWLRL_Semantics).expand(g)
    assert errors(g) == []
    return g


def test_candidates_of_a_step_are_derived(closure):
    assert set(closure.objects(EX.Fill, PPRL.candidateSkill)) == {EX.Filling}
    assert set(closure.objects(EX.Fill, PPRL.candidateResource)) == {EX.FillingModule}
    assert set(closure.objects(EX.Close, PPRL.candidateResource)) == {EX.StopperingModule}


def test_order_decomposition_and_skill_kinds_are_derived(closure):
    assert (EX.Fill, PPRL.precedes, EX.Close) in closure             # transitive order
    assert (EX.Line, PPRL.containsResource, EX.NeedleAxis) in closure    # parts at any depth
    assert (EX.Filling, RDF.type, PPRL.CompositeSkill) in closure     # uses other skills
    assert (EX.Filling, CSS.controls, EX.Fill) in closure         # CSS view of the binding


def validate(g):
    ok, _, text = pyshacl.validate(g, shacl_graph=graph(RULES), inference="rdfs", advanced=True)
    return ok, text


def test_the_example_satisfies_the_rules():
    ok, text = validate(graph(EXAMPLE))
    assert ok, text


@pytest.mark.parametrize("change, message", [
    ((EX.Filling, PPRL.usesSkill, EX.LowerPiston), "not provided by its resource"),     # across modules
    ((EX.Dispensing, PPRL.occupies, EX.Piston), "not its resource or one of its parts"),
    ((EX.Close, PPRL.boundTo, EX.Filling), "does not realise a capability matching"),
    ((EX.Close, PPRL.directlyPrecedes, EX.Fill), "cycle"),
    ((EX.Transfer, CSS.requiresCapability, EX.ReqFilling), "exactly one capability"),
    ((EX.Produce, CSS.requiresCapability, EX.ReqMove), "its leaves do"),
])
def test_rule_violations_are_found(change, message):
    g = graph(EXAMPLE)
    g.add(change)
    ok, text = validate(g)
    assert not ok and message in text, text


def test_the_process_graph_example_satisfies_the_rules():
    """The filling slice of the execution model's section 17.7: guards (of first's own capability), Occupying and Releasing as leaves, an open
    Occupying whose role the moves run on."""
    ok, text = validate(graph(GRAPH))
    assert ok, text


@pytest.mark.parametrize("change, message", [
    # an outcome no capability that can run Filling has
    ((G.InTolerance, PPRL.whenOutcome, LAB.Spoiled), "has no outcome"),
    # a guard on two processes that are not an order
    ((G.InTolerance, PPRL.guardTo, G.OccupyUnloading), "does not directly precede"),
    # a guard with both an outcome and a condition
    ((G.InTolerance, PPRL.whenCondition, G.SomeCondition), "either one outcome or one condition"),
    # a leaf with no role
    ((G.OccupyShuttle, PPRL.executedByRole, None), "exactly one role"),
    # a leaf with two roles
    ((G.Filling, PPRL.executedByRole, G.ShuttleRole), "exactly one role"),
    # a leaf whose role is no ResourceRole
    ((G.Filling, PPRL.executedByRole, G.FillAVial), "exactly one role"),
    # a role with neither a Type nor instances it is restricted to
    ((G.EmptyRole, RDF.type, PPRL.ResourceRole), "Type or the instances"),
    # a role distinct from itself
    ((G.ShuttleRole, PPRL.distinctFrom, G.ShuttleRole), "distinct from itself"),
    # joined on neither Any nor All
    ((G.ReleaseShuttle, PPRL.joinsOn, rdflib.Literal("Some")), "joins on Any or All"),
])
def test_process_graph_violations_are_found(change, message):
    g = graph(GRAPH)
    if change[2] is None:
        g.remove((change[0], change[1], None))
    else:
        g.add(change)
    ok, text = validate(g)
    assert not ok and message in text, text


def test_a_process_states_one_join_any_or_all():
    g = graph(GRAPH)
    g.add((G.ReleaseShuttle, PPRL.joinsOn, rdflib.Literal("Any")))
    g.add((G.Filling, PPRL.joinsOn, rdflib.Literal("All")))
    ok, text = validate(g)
    assert ok, text
    g.add((G.Filling, PPRL.joinsOn, rdflib.Literal("Any")))
    ok, text = validate(g)
    assert not ok and "joins on Any or All" in text, text


def timed(g, relation, first=G.OccupyModule, second=G.Filling):
    order = G[f"{relation}Order"]
    for p, o in ((RDF.type, PPRL.TimedOrder), (PPRL.orderFrom, first), (PPRL.orderTo, second), (PPRL.orderRelation, rdflib.Literal(relation))):
        g.add((order, p, o))
    return g


def test_two_processes_in_an_order_may_overlap():
    ok, text = validate(timed(timed(graph(GRAPH), "StartToStart"), "EndToEnd"))
    assert ok, text
    ok, text = validate(timed(graph(GRAPH), "StartToEnd"))
    assert not ok and "StartToStart or EndToEnd" in text, text
    ok, text = validate(timed(graph(GRAPH), "EndToEnd", G.OccupyModule, G.Unloading))
    assert not ok and "does not directly precede" in text, text


def test_the_projection_reads_a_timed_precedes():
    """60-process-graph.rq on a TimedPrecedes and a plain one: the first is a TimedOrder, the second no more than an order."""
    g = rdflib.Graph().parse(format="turtle", data="""
      @prefix pa: <https://w3id.org/2025/pprl/aas#> . @prefix pprl: <https://w3id.org/2025/pprl#> . @prefix e: <urn:p/> .
      e:A pprl:describes e:a . e:B pprl:describes e:b .
      e:Timed pa:supplementalSemanticId pprl:directlyPrecedes ; pa:first e:A ; pa:second e:B ; pa:element e:Relation .
      e:Relation pa:semanticId <https://smartproductionlab.aau.dk/ProcessStructure/Precedes/Relation/1/0> ; pa:value "EndToEnd" .
      e:Plain pa:supplementalSemanticId pprl:directlyPrecedes ; pa:first e:A ; pa:second e:B .""")
    made = g.query((ROOT / "PPRL" / "projection" / "60-process-graph.rq").read_text(encoding="utf-8")).graph
    e = Namespace("urn:p/")
    (order,) = made.subjects(RDF.type, PPRL.TimedOrder)
    assert (made.value(order, PPRL.orderFrom), made.value(order, PPRL.orderTo)) == (e.a, e.b)
    assert made.value(order, PPRL.orderRelation) == rdflib.Literal("EndToEnd")
    assert not set(made.subjects(RDF.type, PPRL.Guard))


def test_the_projection_reads_a_processs_join():
    """60-process-graph.rq on two Process elements as modreg writes them (projection.ttl), one with a Join."""
    g = rdflib.Graph().parse(format="turtle", data="""
      @prefix pa: <https://w3id.org/2025/pprl/aas#> . @prefix pprl: <https://w3id.org/2025/pprl#> . @prefix e: <urn:p/> .
      e:Unload pa:semanticId <https://smartproductionlab.aau.dk/ProcessStructure/Process/1/0> ; pprl:describes e:unload ; pa:element e:Join .
      e:Join pa:semanticId <https://smartproductionlab.aau.dk/ProcessStructure/Process/Join/1/0> ; pa:value "All" .
      e:Reject pa:semanticId <https://smartproductionlab.aau.dk/ProcessStructure/Process/1/0> ; pprl:describes e:reject .""")
    made = g.query((ROOT / "PPRL" / "projection" / "60-process-graph.rq").read_text(encoding="utf-8")).graph
    e = Namespace("urn:p/")
    assert set(made.subject_objects(PPRL.joinsOn)) == {(e.unload, rdflib.Literal("All"))}
    assert set(made.subjects(RDF.type, PPRL.LeafProcess)) == {e.unload, e.reject}


def test_a_leaf_without_a_role_is_found():
    g = graph(GRAPH)
    g.add((G.Lost, RDF.type, PPRL.LeafProcess))
    g.add((G.Lost, CSS.requiresCapability, G.ReqNothing))
    g.add((G.ReqNothing, RDF.type, PPRL.RequiredCapability))
    ok, text = validate(g)
    assert not ok and "exactly one role" in text, text
