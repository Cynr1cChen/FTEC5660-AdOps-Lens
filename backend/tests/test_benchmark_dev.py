from backend.model import ModelRouter, ModelSettings, Provider
from eval.protocol import SCENARIOS
from eval.runner import pair_scenario, score_observations


def test_mix_and_fair_supplement_development_cases(tmp_path):
    disabled = Provider("disabled", "https://unused.invalid", "")
    router = ModelRouter(ModelSettings(disabled, disabled))
    paired = [pair_scenario(scenario, router, tmp_path / scenario.case_id)
              for scenario in SCENARIOS if scenario.case_id in {"INC-001", "INC-004"}]
    results = score_observations(paired, live=False)
    assert all(case["status"] == "PASSED" for case in results)
    branch = results[0]
    assert branch["round2_match"]["same_inputs"] is True
    assert len(set(branch["round2_match"]["supplement_sha256"].values())) == 2
    assert branch["systems"]["fixed_baseline"]["handoffs"] == branch["systems"]["agent"]["handoffs"]
    for result in results[1]["systems"].values():
        assert result["assessment_status"] == "MIX_DOMINATED_SHIFT"
        assert next(check for check in result["checks"] if check["check"] == "mix_rate")["passed"]
