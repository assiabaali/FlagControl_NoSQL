"""The fast impact count must always agree with the evaluation of each user."""

from __future__ import annotations

import fakeredis
import pytest

from api.evaluation import evaluate_feature, feature_impact
from scripts.init_data import load_all


@pytest.fixture
def fake() -> fakeredis.FakeRedis:
    server = fakeredis.FakeRedis(decode_responses=True)
    load_all(server)
    return server


def counted_by_evaluation(fake: fakeredis.FakeRedis, name: str) -> int:
    return sum(
        1
        for user_id in fake.smembers("users:all")
        if evaluate_feature(fake, name, user_id)["active"]
    )


def test_impact_matches_evaluation_for_every_feature_and_rollout(
    fake: fakeredis.FakeRedis,
) -> None:
    for name in sorted(fake.smembers("features:all")):
        for rollout in (0, 10, 50, 100):
            fake.hset(f"feature:{name}", "rollout_percentage", str(rollout))
            expected = counted_by_evaluation(fake, name)
            assert feature_impact(fake, name)["active_users"] == expected


def test_impact_of_disabled_feature_is_zero(fake: fakeredis.FakeRedis) -> None:
    fake.hset("feature:wishlist", "enabled", "false")
    assert feature_impact(fake, "wishlist")["active_users"] == 0


def test_impact_counts_targeting_and_blocking(fake: fakeredis.FakeRedis) -> None:
    assert feature_impact(fake, "promo_banner")["active_users"] == 12
    assert feature_impact(fake, "customer_reviews")["active_users"] == 5
    assert feature_impact(fake, "advanced_filters")["active_users"] == 50
    fake.hset("feature:express_delivery", "rollout_percentage", "100")
    assert feature_impact(fake, "express_delivery")["active_users"] == 49