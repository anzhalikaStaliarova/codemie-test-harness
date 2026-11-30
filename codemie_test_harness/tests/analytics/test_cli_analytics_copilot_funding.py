# Copyright 2026 EPAM Systems, Inc. (“EPAM”)
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""CLI Analytics funding of GitHub Copilot CLI sessions.

A codemie-copilot session routed through CodeMie is stored as CodeMie / profile and its cost
counts as API spend on the Overview; a native Copilot session sent without that evidence stays
Unknown and its cost stays out of API spend. Both sessions are sent to the module's project by
one user, so the project's Overview holds exactly these two.

The SDK models of the session detail and the Overview drop the classification and funding
fields, so both are read raw (AnalyticsUtils.get_cli_session_detail, get_cli_overview).
"""

import pytest
from hamcrest import assert_that, close_to, has_entries

from codemie_test_harness.tests.test_data.cli_analytics_test_data import (
    COST_TOLERANCE,
    PRESENCE_POLL_S,
    PRESENCE_TIMEOUT_S,
    session_catalog_cost,
)
from codemie_test_harness.tests.test_data.cli_copilot_funding_test_data import (
    EXPECTED_CLASSES,
    MANAGED,
    NATIVE,
    get_copilot_funding_seeds,
)
from codemie_test_harness.tests.utils.base_utils import poll_until


@pytest.fixture(scope="module")
def copilot_sessions(seed_cli_sessions, cost_model):
    """A managed and a native Copilot session in the module's project, rolled up, keyed
    by entrypoint. The managed one is sent with the CLI's evidence (its seed's
    evidence_headers). seed_cli_sessions keeps the first seeds of the module, so a rerun
    of a failed setup sends only the session not yet accepted."""
    seeds = get_copilot_funding_seeds(
        cost_model.deployment_name or cost_model.base_name
    )
    stored = seed_cli_sessions(list(seeds.values()))
    return {entrypoint: stored[seed.key] for entrypoint, seed in seeds.items()}


@pytest.mark.cli_analytics
@pytest.mark.api
@pytest.mark.parametrize("entrypoint", [MANAGED, NATIVE])
def test_copilot_session_is_classified_by_its_route(
    analytics_utils, copilot_sessions, entrypoint
):
    """A codemie-copilot session sent with proof of the CodeMie route is stored with
    subscription type codemie and project origin profile; a native Copilot session is not
    claimed as CodeMie-funded and stays unknown with no origin."""
    seed = copilot_sessions[entrypoint]

    detail = analytics_utils.get_cli_session_detail(seed.session_id)["data"]

    assert_that(  # repro:symptom
        detail,
        has_entries(EXPECTED_CLASSES[entrypoint]),
        f"subscription type and project origin of the {entrypoint} Copilot session",
    )


@pytest.mark.sanity
@pytest.mark.cli_analytics
@pytest.mark.api
def test_overview_counts_routed_copilot_cost_as_api_spend(
    analytics_utils, cost_model, cli_analytics_project, copilot_sessions
):
    """On the project's Overview the codemie-copilot session is in the api_based funding
    bucket and its cost is API spend; the native session is in the unknown bucket and its
    cost is subscription usage."""
    managed_cost = session_catalog_cost(copilot_sessions[MANAGED], cost_model.cost)
    native_cost = session_catalog_cost(copilot_sessions[NATIVE], cost_model.cost)

    overview = poll_until(
        lambda: analytics_utils.get_cli_overview(cli_analytics_project),
        lambda data: data["kpis"]["total_sessions"] >= len(copilot_sessions),
        PRESENCE_TIMEOUT_S,
        PRESENCE_POLL_S,
    )

    assert_that(  # repro:symptom
        overview["funding"],
        has_entries(
            api_based=has_entries(
                session_count=1, cost_usd=close_to(managed_cost, COST_TOLERANCE)
            ),
            unknown=has_entries(
                session_count=1, cost_usd=close_to(native_cost, COST_TOLERANCE)
            ),
        ),
        "funding buckets of the project's Copilot sessions",
    )
    assert_that(  # repro:symptom
        overview["kpis"],
        has_entries(
            total_sessions=len(copilot_sessions),
            api_cost_usd=close_to(managed_cost, COST_TOLERANCE),
            subscription_cost_usd=close_to(native_cost, COST_TOLERANCE),
        ),
        "API spend and subscription usage of the project's Copilot sessions",
    )
