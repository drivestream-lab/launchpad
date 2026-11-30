"""rc.3 #102: derived ticket-model state maps to GitHub issue state."""

from launchpad.github_ops import github_issue_state


def test_done_and_stopped_close():
    assert github_issue_state("done") == "closed"
    assert github_issue_state("stopped") == "closed"
    assert github_issue_state("DONE") == "closed"


def test_other_states_stay_open():
    assert github_issue_state("planned") == "open"
    assert github_issue_state("in-progress") == "open"
    assert github_issue_state("in-review") == "open"
    assert github_issue_state("") == "open"


def test_wrong_id_is_caller_problem_not_this_map():
    """Mapping never infers an id — callers must pass the matched issue."""
    assert github_issue_state("done") == "closed"
