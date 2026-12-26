from autotest.models import TestCase as Case, RequestConfig
from autotest.runner import needs_sequential


def test_dependency_detection():
    chain = Case("chain", request=RequestConfig("GET", "/${id}"))
    assert needs_sequential(chain)
    independent = Case("free", request=RequestConfig("GET", "/health"))
    assert not needs_sequential(independent)
