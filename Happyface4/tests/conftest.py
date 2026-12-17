import pytest
from django.utils import timezone
from Happyface4.status import STATUS
from Happyface4.utilities import DummyInstanceStatus

from .helpers import instantiate, make_analysis_config


@pytest.fixture
def analysis_config():
    """Instance of a bare AnalysisConfig subclass (default implementations)."""
    return instantiate(make_analysis_config())


@pytest.fixture
def dummy_status():
    def make(status=STATUS.OK, time=None):
        return DummyInstanceStatus(time=time or timezone.now(), status=status)

    return make
