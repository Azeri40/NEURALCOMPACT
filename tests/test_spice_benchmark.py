"""SPICE benchmark: both models must get identical circuits, and the RO frequency reader works.
Runs without ngspice (the full benchmark itself needs the tools and is run by hand)."""

import numpy as np

from neuralcompact.spice.benchmark import (
    VDD,
    asap7_to_ngspice,
    circuits,
    ring_frequency,
    stress_netlist_parts,
    stress_scenarios,
)


def test_circuits_differ_only_in_transistor_lines():
    nn = circuits(lambda k, d, g, s: f"N{k} {d} {g} {s} nfet")
    bs = circuits(lambda k, d, g, s: f"N{k} {d} {g} {s} {s} nfet L=21n NFIN=3")
    assert nn.keys() == bs.keys()
    for name in nn:
        (b1, a1, v1), (b2, a2, v2) = nn[name], bs[name]
        assert (a1, v1) == (a2, v2)
        assert [x for x in b1 if not x.startswith("N")] == [x for x in b2 if not x.startswith("N")]
    assert sum(x.startswith("N") for x in nn["ring_osc_21"][0]) == 21


def test_ring_frequency_on_square_wave():
    t = np.linspace(0, 10e-9, 20001)
    v = VDD * (np.sin(2 * np.pi * 2e9 * t) > 0)
    assert abs(ring_frequency(t, v) - 2e9) / 2e9 < 1e-3
    assert ring_frequency(t, np.zeros_like(t)) is None


def test_asap7_card_conversion():
    pm = ".model nmos_rvt nmos level = 72\n+ igcmod = 1 hfin = 3.2e-08\n.model pmos_rvt pmos level = 72\n"
    card = asap7_to_ngspice(pm, "nmos_rvt", {"igcmod": 0})
    assert card.startswith(".model nfet bsimcmg_va type=1") and "igcmod = 0" in card
    assert "pmos" not in card


def test_stress_scenarios_are_seeded_and_in_range():
    a, b = stress_scenarios(50, seed=0), stress_scenarios(50, seed=0)
    assert a == b and len(a) == 50
    assert all(0.5 <= s["vdd"] <= 0.9 and s["reltol"] in (1e-3, 1e-4) for s in a)
    assert all(0 <= v <= s["vdd"] for s in a for v in s["ic"])


def test_stress_netlist_sets_tolerance_start_state_and_step():
    dev = lambda k, d, g, s: f"N{k} {d} {g} {s} nfet"
    sc = {"id": 0, "circuit": "ring_osc_11", "vdd": 0.6, "tstep": "2p", "reltol": 1e-4,
          "ic": [0.1, 0.5]}
    body, analysis, _ = stress_netlist_parts(sc, dev)
    assert analysis == "tran 2p 10n" and ".option reltol=0.0001" in body
    assert [x for x in body if x.startswith(".ic")] == [".ic v(s1)=0.1 v(s2)=0.5"]
    assert "vdd vdd 0 0.6" in body
