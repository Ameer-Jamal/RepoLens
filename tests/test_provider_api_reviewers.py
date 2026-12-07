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
