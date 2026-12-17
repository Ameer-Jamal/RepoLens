from unittest.mock import Mock, patch

import pytest
import requests

from models.contribution_models import RepositoryRef
from services.provider_api import BitbucketProviderClient, GitHubProviderClient


def repository(provider):
    return RepositoryRef(provider, "sample", "demo", "demo", "sample/demo")


def test_bitbucket_retains_existing_reviewers_and_deduplicates_aliases():
    repo = repository("bitbucket")
    client = BitbucketProviderClient(Mock())
    client._auth = Mock(return_value=("account", "token"))
    uuid = "11111111-2222-4333-8444-555555555555"
    with patch("requests.get") as get, patch("requests.put") as put:
        get.return_value.json.return_value = {
            "reviewers": [{"uuid": f"{{{uuid}}}", "account_id": "123"}, {"account_id": "456"}],
        }
        client.update_pull_request(repo, "42", title="Title", reviewers=["123", uuid, "789", "789"])

    assert put.call_args.kwargs["json"] == {
        "title": "Title",
        "reviewers": [{"uuid": f"{{{uuid}}}"}, {"account_id": "456"}, {"account_id": "789"}],
    }


def test_bitbucket_aborts_the_update_when_existing_reviewers_cannot_be_read():
    client = BitbucketProviderClient(Mock())
    client._auth = Mock(return_value=("account", "token"))
    with patch("requests.get") as get, patch("requests.put") as put:
        get.return_value.raise_for_status.side_effect = requests.HTTPError("unavailable")
        with pytest.raises(requests.HTTPError):
            client.update_pull_request(repository("bitbucket"), "42", reviewers=["123"])
        put.assert_not_called()


@pytest.mark.parametrize("reviewers", [None, []])
def test_bitbucket_omits_reviewer_operations_when_reviewers_are_empty(reviewers):
    client = BitbucketProviderClient(Mock())
    client._auth = Mock(return_value=("account", "token"))
    with patch("requests.get") as get, patch("requests.put") as put:
        client.update_pull_request(repository("bitbucket"), "42", title="Title", reviewers=reviewers)
        get.assert_not_called()
        assert put.call_args.kwargs["json"] == {"title": "Title"}


def test_github_requests_reviewers_via_additive_endpoint():
    client = GitHubProviderClient(Mock())
    client._headers = Mock(return_value={})
    with patch("requests.patch") as update, patch("requests.post") as post:
        client.update_pull_request(repository("github"), "42", title="Title", reviewers=["alice", " Alice ", "bob"])
    assert update.call_args.kwargs["json"] == {"title": "Title"}
    assert post.call_args.args[0].endswith("/pulls/42/requested_reviewers")
    assert post.call_args.kwargs["json"] == {"reviewers": ["alice", "bob"]}


@pytest.mark.parametrize("draft,mutation", [
    (False, "markPullRequestReadyForReview"),
    (True, "convertPullRequestToDraft"),
])
def test_github_draft_only_update_uses_get_instead_of_empty_patch(draft, mutation):
    client = GitHubProviderClient(Mock())
    client._headers = Mock(return_value={})
    with patch("requests.get") as get, patch("requests.patch") as update, patch("requests.post") as post:
        get.return_value.json.return_value = {
            "number": 42,
            "node_id": "PR_node",
            "draft": not draft,
            "state": "open",
        }
        post.return_value.json.return_value = {
            "data": {mutation: {"pullRequest": {"isDraft": draft}}},
        }
        result = client.update_pull_request(repository("github"), "42", draft=draft)

    update.assert_not_called()
    assert get.call_args.args[0].endswith("/pulls/42")
    assert post.call_args.args[0] == "https://api.github.com/graphql"
    assert mutation in post.call_args.kwargs["json"]["query"]
    assert result["draft"] is draft


def test_github_draft_only_update_requires_a_confirming_mutation_response():
    client = GitHubProviderClient(Mock())
    client._headers = Mock(return_value={})
    with patch("requests.get") as get, patch("requests.patch") as update, patch("requests.post") as post:
        get.return_value.json.return_value = {
            "number": 42,
            "node_id": "PR_node",
            "draft": True,
            "state": "open",
        }
        post.return_value.json.return_value = {"data": {}}
        with pytest.raises(ValueError, match="did not report the draft state"):
            client.update_pull_request(repository("github"), "42", draft=False)

    update.assert_not_called()


def test_github_draft_only_update_rejects_a_mismatched_mutation_response():
    client = GitHubProviderClient(Mock())
    client._headers = Mock(return_value={})
    with patch("requests.get") as get, patch("requests.patch") as update, patch("requests.post") as post:
        get.return_value.json.return_value = {
            "number": 42,
            "node_id": "PR_node",
            "draft": True,
            "state": "open",
        }
        post.return_value.json.return_value = {
            "data": {"markPullRequestReadyForReview": {"pullRequest": {"isDraft": True}}},
        }
        with pytest.raises(ValueError, match="reported draft=True instead of False"):
            client.update_pull_request(repository("github"), "42", draft=False)

    update.assert_not_called()


def test_bitbucket_draft_only_update_sends_only_the_draft_flag():
    client = BitbucketProviderClient(Mock())
    client._auth = Mock(return_value=("account", "token"))
    with patch("requests.get") as get, patch("requests.put") as put:
        put.return_value.json.return_value = {"id": 42, "draft": True, "state": "OPEN"}
        result = client.update_pull_request(repository("bitbucket"), "42", draft=True)

    get.assert_not_called()
    assert put.call_args.kwargs["json"] == {"draft": True}
    assert result["draft"] is True
