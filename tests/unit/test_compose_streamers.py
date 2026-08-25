"""What compose says about the streamer services, read as a value.

Two claims live in `compose.dev.yml` and nowhere else, and both are about this
unit's decisions rather than about YAML:

  * every streamer service names a real instance, so the Redis keys a container
    writes are derivable from the file that starts it;
  * every streamer healthcheck passes the process *kind*, never an instance.

The second is the one worth a test. `ROLES` stays two long so both streamer
services can share one healthcheck line, and the only place that claim is
actually made is a compose file nobody diffs. A service that spelled its own
instance there would exit 2 on every check and flap forever, and the reason
would be one word in a list.

`compose_streamers` is shared with the test that pins `Settings.declared_streamers`
against this same list, so the two cannot disagree about what a streamer service
is. Read with yaml.safe_load, the same trick test_provider_stream.py uses to
check stop_grace_period.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from app.health.heartbeat import STREAMER
from app.health.stream_status import INSTANCES, instance_of

COMPOSE = Path(__file__).resolve().parents[2] / "compose.dev.yml"
STREAMER_COMMAND = ["python", "-m", "app.services.streamer"]

# compose interpolation, e.g. ${STREAM_SOURCE:-replay}. Only the default is of
# interest: a shell override is outside anything a test can see, and the tracked
# default is the thing being pinned.
_INTERPOLATED = re.compile(r"^\$\{[A-Z_]+:-(?P<default>[^}]*)\}$")


def _resolved(value: str) -> str:
    match = _INTERPOLATED.match(value)
    return match.group("default") if match else value


def compose_streamers() -> dict[str, dict]:
    """Service name -> its definition, for every service that runs the streamer."""
    compose = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))
    return {
        name: service
        for name, service in compose["services"].items()
        if service.get("command") == STREAMER_COMMAND
    }


def service_instance(service: dict) -> str:
    """The instance a service's own STREAM_SOURCE resolves to."""
    return instance_of(_resolved(service.get("environment", {}).get("STREAM_SOURCE", "none")))


def test_there_is_at_least_one_streamer_service():
    """Guards the rest of this file: a selector that matched nothing would make
    every assertion below vacuously true, which is this repo's oldest defect."""
    assert compose_streamers(), f"no service in {COMPOSE.name} runs {STREAMER_COMMAND}"


@pytest.mark.parametrize("name", sorted(compose_streamers()))
def test_every_streamer_service_names_a_real_instance(name: str):
    """So the keys a container writes are derivable from the file that starts it.

    `instance_of` raises rather than returning a default, so a typo in compose is
    a failure here instead of a process quietly heartbeating on a key nothing
    reads.
    """
    assert service_instance(compose_streamers()[name]) in INSTANCES


@pytest.mark.parametrize("name", sorted(compose_streamers()))
def test_every_streamer_healthcheck_passes_the_kind_and_not_the_instance(name: str):
    """The decision that lets two services share one line.

    A service spelling its own instance here -- `probe streamer-crypto` -- exits
    2 on every check and flaps forever, and nothing in Python would notice.
    """
    test = compose_streamers()[name]["healthcheck"]["test"]

    assert test[:3] == ["CMD", "python", "-m"], test
    assert test[3] == "app.health.probe", test
    assert test[4:] == [STREAMER], (
        f"{name} passes {test[4:]} to the probe; it must pass the kind {STREAMER!r}, "
        "because the instance comes from the container's own STREAM_SOURCE"
    )


def test_no_two_streamer_services_share_an_instance():
    """Two processes on one instance is two publishers on one pair of keys, which
    is what this whole unit exists to stop -- and compose is where it would be
    introduced, by copying a service and forgetting to change STREAM_SOURCE."""
    services = compose_streamers()
    instances = [service_instance(service) for service in services.values()]

    assert len(instances) == len(set(instances)), (
        f"{sorted(services)} resolve to {instances}; each streamer service needs its own"
    )


def test_the_declared_list_matches_the_streamers_the_default_stack_starts():
    """The pin decision C exists for.

    `/metrics` enumerates a *declared* list because web-api carries no STREAM_*
    environment of its own and cannot ask a container which feed it opened.
    Declared means the label set is a function of tracked configuration, and this
    is the only thing that makes that true rather than merely stated: two files
    that must agree, and one test that reads both.

    Profiled services are excluded on purpose, which is what makes the profile
    assignment itself load-bearing. `streamer-replay` is started by hand and only
    with the live pair stopped, so declaring it would have web-api permanently
    exporting a series for a process that is not running -- and an absent series
    is how a dead instance already reports.
    """
    from app.settings import Settings

    default_stack = {
        service_instance(service)
        for service in compose_streamers().values()
        if "profiles" not in service
    }

    assert set(Settings().declared_streamers) == default_stack, (
        "Settings.stream_instances and the streamer services in compose.dev.yml "
        "disagree; a declared instance that nothing starts exports no series, "
        "and a started instance that is not declared is invisible to /metrics"
    )


def test_the_replay_streamer_is_profiled_and_therefore_not_declared():
    """Stated separately, because it is the reason above and not a detail of it.

    fixtures/ticks/dev.jsonl covers every instrument both live feeds cover, so
    replay beside a live feed is two writers on one instrument. Compose cannot
    express mutual exclusion, so the default set is made safe instead -- and the
    `profiles` key is the whole of that mechanism.
    """
    services = compose_streamers()
    replay = [name for name, s in services.items() if service_instance(s) == "replay"]

    assert replay, "the offline path must still exist"
    for name in replay:
        assert services[name].get("profiles"), f"{name} would start on a bare `up`"
