from pathlib import Path

import pytest

from unexist.models import Profile
from unexist.registry import load_sites
from unexist.store import Store


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "private")


@pytest.fixture
def profile():
    return Profile("Example Person", "Albany", "NY", aliases=["Example Othername"], phones=["202-555-0100"])


@pytest.fixture
def sites(tmp_path):
    return load_sites(tmp_path)
