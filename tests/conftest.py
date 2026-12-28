import pytest

from viva.hub import Hub
from viva.world import World

BRIEF = "Class 7 worksheet with 6 questions on percentages and simple interest"


@pytest.fixture
def world():
    world = World(Hub(seed=1))
    world.add_honest_agents()
    return world


@pytest.fixture
def brief():
    return BRIEF
