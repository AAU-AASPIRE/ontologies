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
    assert set(closure.objects(EX.Dispense, PPRL.candidateSkill)) == {EX.Dispensing}
    assert set(closure.objects(EX.Dispense, PPRL.candidateResource)) == {EX.FillingModule}
    assert set(closure.objects(EX.Close, PPRL.candidateResource)) == {EX.StopperingModule}


def test_order_decomposition_and_skill_kinds_are_derived(closure):
    assert (EX.Dispense, PPRL.precedes, EX.Close) in closure             # transitive order
    assert (EX.Line, PPRL.containsResource, EX.NeedleAxis) in closure    # parts at any depth
    assert (EX.Dispensing, RDF.type, PPRL.CompositeSkill) in closure     # uses other skills
    assert (EX.Dispensing, CSS.controls, EX.Dispense) in closure         # CSS view of the binding


def validate(g):
    ok, _, text = pyshacl.validate(g, shacl_graph=graph(RULES), inference="rdfs", advanced=True)
    return ok, text


def test_the_example_satisfies_the_rules():
    ok, text = validate(graph(EXAMPLE))
    assert ok, text


@pytest.mark.parametrize("change, message", [
    ((EX.Dispensing, PPRL.usesSkill, EX.LowerPiston), "not provided by its resource"),     # across modules
    ((EX.Dwell, PPRL.occupies, EX.Piston), "not its resource or one of its parts"),
    ((EX.Close, PPRL.boundTo, EX.Dispensing), "does not realise a capability matching"),
    ((EX.Close, PPRL.directlyPrecedes, EX.Dispense), "cycle"),
    ((EX.Dispense, PPRL.directlyPrecedes, EX.BoP_Close), "not a sibling"),
    ((EX.Transfer, CSS.requiresCapability, EX.ReqDispensing), "exactly one capability"),
    ((EX.Produce, CSS.requiresCapability, EX.ReqMove), "its leaves do"),
])
def test_rule_violations_are_found(change, message):
    g = graph(EXAMPLE)
    g.add(change)
    ok, text = validate(g)
    assert not ok and message in text, text


def test_the_process_graph_example_satisfies_the_rules():
    """The filling slice of the execution model's section 17.7: guards, an open claim, nested claims."""
    ok, text = validate(graph(GRAPH))
    assert ok, text


@pytest.mark.parametrize("change, message", [
    # an outcome no capability that can run Filling has
    ((G.InTolerance, PPRL.whenOutcome, LAB.Spoiled), "has no outcome"),
    # a guard whose leaf is outside its first process
    ((G.OutOfTolerance, PPRL.outcomeOf, G.MoveToModule), "neither its first process"),
    # a guard on two processes that are not an order
    ((G.InTolerance, PPRL.guardTo, G.ClaimUnloading), "does not directly precede"),
    # a guard with both an outcome and a condition
    ((G.InTolerance, PPRL.whenCondition, G.SomeCondition), "either one outcome"),
    # a claim scope inside one of the same resource
    ((G.ClaimModule, PPRL.hasSubProcess, G.ClaimAgain), "already holds"),
    # a leaf bound to a claim scope that does not enclose it
    ((G.Filling, PPRL.executedByClaim, G.ClaimUnloading), "does not enclose it"),
    # a claim scope both claimed and open
    ((G.ClaimModule, PPRL.claimCandidate, G.Shuttle1), "claims one resource, or is open"),
    # a claim scope that requires a capability
    ((G.ClaimModule, CSS.requiresCapability, G.ReqFilling), "requires no capability"),
])
def test_process_graph_violations_are_found(change, message):
    g = graph(GRAPH)
    g.add(change)
    if change[2] == G.ClaimAgain:
        g.add((G.ClaimAgain, RDF.type, PPRL.Claim))
        g.add((G.ClaimAgain, PPRL.claims, G.FillingModule))
        g.add((G.ClaimAgain, PPRL.hasSubProcess, G.Filling))
    ok, text = validate(g)
    assert not ok and message in text, text


def test_alternatives_have_no_order():
    g = graph(GRAPH)
    g.add((G.Either, RDF.type, PPRL.Alternatives))
    g.add((G.Either, PPRL.hasSubProcess, G.MoveToUnloading))
    g.add((G.Either, PPRL.hasSubProcess, G.ClaimUnloading))
    ok, text = validate(g)
    assert not ok and "alternatives have no order" in text, text


def test_a_leaf_without_binding_is_found():
    g = graph(GRAPH)
    g.add((G.Lost, RDF.type, PPRL.LeafProcess))
    g.add((G.Lost, CSS.requiresCapability, G.ReqNothing))
    g.add((G.ReqNothing, RDF.type, PPRL.RequiredCapability))
    ok, text = validate(g)
    assert not ok and "is bound to a resource" in text, text
