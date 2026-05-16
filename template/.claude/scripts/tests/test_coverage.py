from coverage import classify_query, coverage_status, should_trigger_synthesis


def test_classify_lookup():
    assert classify_query("什么是 GRPO？") == "lookup"
    assert classify_query("GRPO 是什么") == "lookup"
    assert classify_query("What is PPO?") == "lookup"


def test_classify_comparison():
    assert classify_query("PPO 和 GRPO 的区别？") == "comparison"
    assert classify_query("compare PPO vs DPO") == "comparison"
    assert classify_query("X 与 Y 对比") == "comparison"


def test_classify_overview():
    assert classify_query("RL 算法的演进脉络") == "overview"
    assert classify_query("overview of RLHF methods") == "overview"


def test_classify_exploratory():
    assert classify_query("DAPO 怎么改进 GRPO 的？") == "exploratory"
    assert classify_query("为什么需要 KL 散度？") == "exploratory"


def test_coverage_full_when_top_high():
    assert coverage_status([0.92, 0.7, 0.5]) == "full"


def test_coverage_partial_when_top_mid():
    assert coverage_status([0.6, 0.4]) == "partial"


def test_coverage_gap_when_no_hits():
    assert coverage_status([]) == "gap"
    assert coverage_status([0.2]) == "gap"


def test_synthesis_trigger_lookup_no():
    assert should_trigger_synthesis("lookup", "full", 1, False) is False


def test_synthesis_trigger_comparison_yes():
    assert should_trigger_synthesis("comparison", "full", 2, False) is True


def test_synthesis_trigger_overview_yes():
    assert should_trigger_synthesis("overview", "partial", 3, False) is True


def test_synthesis_trigger_exploratory_few_pages_no():
    assert should_trigger_synthesis("exploratory", "full", 1, False) is False


def test_synthesis_trigger_exploratory_many_pages_yes():
    assert should_trigger_synthesis("exploratory", "full", 3, False) is True


def test_synthesis_trigger_web_research_always_yes():
    assert should_trigger_synthesis("lookup", "gap", 0, True) is True
