"""Small supported API. Internal analysis functions remain legacy-compatible."""
from .paths import AnalysisConfig, configuration


def analyze(source, reference="", *, config=None, progress=None):
    from .resources import resource_status
    config = config or AnalysisConfig()
    with configuration(config):
        missing = [key for key, value in resource_status().items() if not value["ready"]]
        if missing:
            raise RuntimeError("Missing resources: " + ", ".join(missing)
                               + ". Run: ptecoach resources prepare")
        from .analysis import analyze as implementation
        return implementation(str(source), reference, progress or (lambda *args: None),
                              force_cpu=config.device == "cpu")


def resource_status(*, config=None, with_voice=False, full=False):
    from .resources import resource_status as implementation
    with configuration(config):
        return implementation(with_voice=with_voice, full=full)


def prepare_resources(*, config=None, with_voice=False, source=None, progress=None):
    from .resources import prepare_resources as implementation
    with configuration(config):
        return implementation(with_voice=with_voice, source=source,
                              progress=progress or (lambda *args: None))


def export_report(result, path):
    from .report import export_report as implementation
    return implementation(result, path)
