"""How well are a Fermi velocity and an effective mass recovered from synthetic ARPES maps?

    python experiments/scripts/arpes_synthetic.py [--maps 500]

Two maps with known answers: an n-doped Dirac cone (Dirac point at -0.4 eV, v_F = 10^6 m/s,
Lorentzian momentum width 0.01 1/A) and a parabolic band (m* = 0.5 m_e, Gaussian energy width
0.01 eV). Writes experiments/results/arpes_synthetic.json with the error of each fit without
noise and the rms error over many maps with Gaussian noise, given in units of the highest
intensity of the map.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from llmatter2d.ingest.arpes import HBAR2_OVER_2ME, HBAR_EV_S, ARPESMap, features_from_map

RESULTS = Path(__file__).parents[1] / "results"
VELOCITY, MASS = 1.0e6, 0.5  # m/s, m_e
WINDOW = 0.2                 # eV below E_F used in the fit of the velocity
NOISE = (0.01, 0.02, 0.05)


def dirac_map(e_dirac: float = -0.4, width: float = 0.01) -> ARPESMap:
    k, E = np.linspace(-0.2, 0.2, 401), np.linspace(-0.8, 0.05, 426)
    k0 = np.abs(E - e_dirac) / (HBAR_EV_S * VELOCITY * 1e10)
    intensity = sum(1 / (((k[None, :] - s * k0[:, None]) / width) ** 2 + 1) for s in (1, -1))
    return ARPESMap(k, E, intensity * (E <= 0)[:, None])


def parabolic_map(bottom: float = -0.3, width: float = 0.01) -> ARPESMap:
    k, E = np.linspace(-0.15, 0.15, 151), np.linspace(-0.5, 0.0, 251)
    band = bottom + HBAR2_OVER_2ME * k**2 / MASS
    return ARPESMap(k, E, np.exp(-(((E[:, None] - band[None, :]) / width) ** 2)))


def velocity_error(m: ARPESMap) -> float:
    fit = features_from_map(m, k_range=(0.0, 0.2), kind="linear", window=WINDOW)
    return fit.fermi_velocity_m_s / VELOCITY - 1


def mass_error(m: ARPESMap) -> float:
    return features_from_map(m, kind="parabolic").effective_mass_me / MASS - 1


def with_noise(m: ARPESMap, level: float, seed: int) -> ARPESMap:
    noise = np.random.default_rng(seed).normal(size=m.intensity.shape)
    return ARPESMap(m.k, m.energy, m.intensity + level * m.intensity.max() * noise)


def errors(maps: int) -> dict:
    out: dict = {"window_eV": WINDOW, "maps": maps}
    for name, clean, error in (("fermi_velocity", dirac_map(), velocity_error),
                               ("effective_mass", parabolic_map(), mass_error)):
        rms = {f"{level:.0%}": np.sqrt(np.mean([error(with_noise(clean, level, seed)) ** 2
                                                for seed in range(maps)]))
               for level in NOISE}
        out[name] = {"error_without_noise": float(f"{error(clean):.3g}"),
                     "rms_error_with_noise": {k: float(f"{v:.2g}") for k, v in rms.items()}}
    return out


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--maps", type=int, default=500, help="maps per noise level")
    p.add_argument("--out", type=Path, default=RESULTS / "arpes_synthetic.json")
    a = p.parse_args(argv)
    text = json.dumps(errors(a.maps), indent=1)
    a.out.write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
