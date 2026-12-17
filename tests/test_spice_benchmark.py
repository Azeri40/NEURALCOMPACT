"""SPICE benchmark: both models must get identical circuits, and the RO frequency reader works.
Runs without ngspice (the full benchmark itself needs the tools and is run by hand)."""

import numpy as np

from neuralcompact.spice.benchmark import VDD, asap7_to_ngspice, circuits, ring_frequency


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
