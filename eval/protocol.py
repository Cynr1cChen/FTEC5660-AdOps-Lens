"""The published evaluation protocol. Runtime requests contain only opaque case IDs."""

from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RULE_LOCK = ROOT / "eval" / "freeze" / "rules.json"
DATA_LOCK = ROOT / "eval" / "freeze" / "heldout.json"
CASES = ROOT / "data" / "cases"
TRUTH = ROOT / "eval" / "ground_truth"
VARIANT_CASES = ROOT / "eval" / "heldout" / "variant_01"
VARIANT_TRUTH = TRUTH / "variant_01"
QUESTION = ("Investigate the change between this project's current and baseline advertising revenue. "
            "Show material movements, the evidence for each conclusion and what still needs verification.")
FALLBACK_QUESTION = "Use mix-versus-rate evidence to explain the change in aggregate eCPM."


@dataclass(frozen=True)
class Scenario:
    case_id: str
    split: str
    presets: tuple = ()

    @property
    def case_root(self):
        return VARIANT_CASES if self.split == "variant" else CASES

    @property
    def truth_path(self):
        directory = VARIANT_TRUTH if self.split == "variant" else TRUTH
        return directory / f"{self.case_id}.json"


SCENARIOS = (
    Scenario("INC-001", "dev", ("sup_opt_1", "sup_opt_2")),
    Scenario("INC-002", "dev"),
    Scenario("INC-003", "dev"),
    Scenario("INC-004", "dev"),
    Scenario("INC-005", "held_out", ("sup_opt_1",)),
    Scenario("INC-006", "held_out", ("sup_opt_1",)),
    Scenario("INC-007", "held_out"),
    Scenario("INC-006", "variant", ("sup_opt_1",)),
    Scenario("REG-OFFSET-2X2", "regression"),
)
