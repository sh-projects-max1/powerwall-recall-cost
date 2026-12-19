import json

from make_parity_fixture import OUT, build


def test_parity_fixture_is_current():
    # If this fails after an intended change to model.py: python tests/make_parity_fixture.py
    assert json.loads(OUT.read_text()) == json.loads(json.dumps(build()))
