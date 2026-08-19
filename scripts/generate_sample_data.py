from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd


def main() -> None:
    output = Path(__file__).resolve().parent.parent / "sample_data"
    output.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(20260727)
    n = 80
    group = np.array(["control"] * 40 + ["intervention"] * 40)
    age = np.clip(np.rint(rng.normal(68, 9, n)), 40, 89).astype(int)
    nutrition = np.clip(rng.normal(58, 9, n) + (group == "intervention") * 5.5, 25, 92)
    complication_probability = 1 / (1 + np.exp(-(-0.6 + 0.025 * (age - 65) - 0.45 * (group == "intervention"))))
    complication = rng.binomial(1, complication_probability)
    outcome_days = np.clip(rng.normal(13, 3.5, n) - 1.2 * (group == "intervention") + 2.5 * complication, 4, 30)
    followup_days = np.rint(rng.uniform(30, 365, n)).astype(int)
    event = rng.binomial(1, 0.28 + 0.08 * complication)
    frame = pd.DataFrame(
        {
            "pseudo_id": [f"SYN-{index:03d}" for index in range(1, n + 1)],
            "group": group,
            "nutrition_score": np.round(nutrition, 1),
            "complication": complication,
            "age": age,
            "outcome_days": np.round(outcome_days, 1),
            "followup_days": followup_days,
            "event": event,
        }
    )
    frame.loc[[7, 52], "nutrition_score"] = np.nan
    frame.loc[[18], "age"] = np.nan
    frame.to_csv(output / "synthetic_two_group.csv", index=False, encoding="utf-8-sig")

    denominators = rng.integers(70, 420, 12)
    probabilities = np.clip(rng.beta(6, 4, 12), 0.15, 0.92)
    numerators = rng.binomial(denominators, probabilities)
    meta = pd.DataFrame(
        {
            "study_id": [f"SYN-STUDY-{index:02d}" for index in range(1, 13)],
            "numerator": numerators,
            "denominator": denominators,
        }
    )
    meta["proportion"] = (meta["numerator"] / meta["denominator"]).round(4)
    meta.to_csv(output / "synthetic_meta_analysis.csv", index=False, encoding="utf-8-sig")
    print(f"created: {output}")


if __name__ == "__main__":
    main()
