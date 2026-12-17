import types
from pathlib import Path

from django.utils import timezone
from Happyface4.app_configs import AnalysisConfig
from Happyface4.status import STATUS

DEFAULT_INSTANCE = {
    "name": "Dummy Instance",
    "verbose_name": "Dummy Instance",
    "category": "Test",
    "source": "https://example.com",
    "description": "A test instance",
}


def _default_extract(self, instance):
    """Default extract: returns a trivially truthy payload."""
    return {"data": []}


def _default_save(self, data, instance):
    """Default save: reports OK at the current time."""
    return STATUS.OK, timezone.now()


def _default_retrieve(self, instance, time_of_readout, dt):
    """Default retrieve: no data was found."""
    return None, None


def make_analysis_config(name="dummy", instances=None, **members):
    """
    Factory for :class:`AnalysisConfig` subclasses.

    Returns the class (freshly created per call, so the name normalization
    done in ``__init__`` never leaks between tests). Override methods by
    passing them as keyword members, e.g. ``make_analysis_config(
    extract_data_from_url=lambda self, instance: None)``.
    """
    if instances is None:
        instances = [dict(DEFAULT_INSTANCE)]
    attrs = {
        "name": name,
        "instances": instances,
        "extract_data_from_url": _default_extract,
        "save_data_to_db": _default_save,
        "retrieve_data_from_db": _default_retrieve,
    }
    attrs.update(members)
    return type(f"{name.title()}Config", (AnalysisConfig,), attrs)


def instantiate(config_class):
    """Create a config instance with a minimal dummy module.

    The app_name passed to AppConfig must be a valid Python identifier (the
    label check runs before AnalysisConfig.__init__ normalizes the name).
    """
    module = types.ModuleType(config_class.name)
    module.__path__ = [str(Path("/tmp"))]
    # AppConfig.__init__ sets self.name from app_name (overwriting the class
    # attribute) and requires the label to be a valid identifier; keep the
    # analysis name as the app name.
    app_name = "".join(c for c in config_class.name if c.isalnum())
    return config_class(app_name, module)
