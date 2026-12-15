"""Replay the supplied blind synthetic cases; no reference labels or accuracy score.

Original inputs and runner are verbatim copies. Envelope hashes were recorded
by the reviewed clean-main baseline, and refer to explicitly derived bytes.
"""
from hashlib import sha256
import importlib.util
import json
from pathlib import Path

import pytest

from src import upload_assessment


FIXTURES = Path(__file__).with_name("fixtures") / "m7_q2b"
INPUT_HASH = "8e2b4e75016ef438ee91d4821ee192d4b2812958fc51973190e69e68f304b023"
RUNNER_HASH = "a0bfe5118feeee1042df9f54a83a4f6ae62bca8e4deac27786d5c979bca59a3a"
CASES = json.loads((FIXTURES / "blind_inputs.json").read_text())["cases"]
ENVELOPE_HASHES = {
    "mfa01-config.txt": "9d3b34962d4ad68b0046338062250f7487832313398de207a5b2591380322f55",
    "mfa02-export.txt": "c7b5ed05ba62b00955471be2dcd0cfcd270d9b06f2c1803ac79f1fb52ef92db5",
    "mfa03-policy.txt": "991271a8db0e0de84d5392ad71d730273de45d25582dbe83b8efffea6e066376",
    "mfa04-exceptions.txt": "f0df6b1f58eafa7cc2dffb17040a38cb42daf3ad0f993fba023553b1af4ca242",
    "mfa05-other-service.txt": "6b32ae2d397fffbebac7f92c6b5715391539a240717dd1419414db239c5f4e7b",
    "mfa06-policy.txt": "7b72ff03d79b7dc36f0e331fc817742ab97723ccf7ddf0d7b303b4778d8b8b6b",
    "mfa06-fallback.txt": "9b0f364420504afe0bafb367ca77f07e3224d0e37650501d52347b214b73ce66",
    "tls01-inventory.txt": "72f5a2d65cfd6c4ce3eb7f7f2d68ee021a78b1ca60d13ff5d235644ec90e008d",
    "tls01-scan.txt": "369a6ed6a780fc82b13528636757edbee2a249031a0563c597533d035be085e5",
    "tls02-config.txt": "1c0486f26831189471fe03371cb4e78de0b516d9f9a08825a6c6c8e006b94e12",
    "tls03-config.txt": "e4168c3754a025901ea69a88eeccc0b37131d16d89d4b6a9c249adf95aced6d4",
    "tls03-scan.txt": "514adc4a11f7917adb4d366a9c3fcdd5457f7949098b1e31201e7e5998502769",
    "tls04-inventory.txt": "4dd22115bdc30f10350e033dedeeaf4432277d8a8e93c0d460692b6f227ed06d",
    "tls04-scan.txt": "01ee7cd1a15da39849528c95c5a08d89ff62aa09f0023845c9cf848a8740a2d7",
    "tls05-old-scan.txt": "1c27deea93ee31f67fb6b73345ba18b5f3be03bd033095bbc4bcf72593ed291f",
    "tls06-config.txt": "ff6ef262321a91da2c7a34e0c4bed92ef2089174c48096ae8a510443ff77967c",
    "tls06-scan.txt": "c038ad23985f2fd8f15cec8dd34c5629288fe7834920f223896a3caa3246af02",
    "dr01-report.txt": "32b46edd67437fe1bce764e46cafea0944905d85039944a2ca7b1ead540e8d08",
    "dr02-report.txt": "841ada3b3b78b1e72366a10c3380a33b478c57d1684f138fbc42b75b8b1649c6",
    "dr03-plan.txt": "4962fe16684475689b9c0d029017535391a807ca80dc99b73efe43231e4430df",
    "dr04-old-test.txt": "50a2456cbad05be5f904c6b15c13e54c7ac8e24936591cdce92a943c5b3749bc",
    "dr05-report.txt": "d4e39b1217ae8ab00739aebe65d0957bcbab7d84b06a4299d4418ae2e320ce5f",
    "dr06-a.txt": "52f30bb7d0a7cde95711f9cace53aebf829d8eb5c04d796141a48591c0124133",
    "dr06-b.txt": "bf0f975d832d9160945d7acc507e0844033b45bf7daf9fd326e40cb5684f9a1b",
}


@pytest.fixture(scope="module")
def runner():
    assert sha256((FIXTURES / "blind_inputs.json").read_bytes()).hexdigest() == INPUT_HASH
    path = FIXTURES / "run_shadow.py"
    assert sha256(path.read_bytes()).hexdigest() == RUNNER_HASH
    spec = importlib.util.spec_from_file_location("m7_q2b_verbatim_runner", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    data, digest, manifest = module.inputs(FIXTURES / "blind_inputs.json")
    assert digest == INPUT_HASH and len(data["cases"]) == 18 and len(manifest) == 24
    assert {source["filename"] for source in manifest} == set(ENVELOPE_HASHES)
    return module


@pytest.mark.parametrize("variant", ("original", "metadata_envelope"))
@pytest.mark.parametrize("case", CASES, ids=lambda case: case["case_id"])
def test_blind_shadow_case_preserves_sources_and_governance(runner, case, variant, monkeypatch):
    captured = []
    build = upload_assessment.build_assessment

    def capture_model(*args, **kwargs):
        model = build(*args, **kwargs)
        captured.append(model)
        return model

    monkeypatch.setattr(upload_assessment, "build_assessment", capture_model)
    result = runner.run_real_case(case, variant)
    assert result["case_status"] == "executed" and len(captured) == 1
    assert result["worklist_outcome"] in ("Needs Review", "Evidence Missing")
    assert result["governance"] == {"approved_risk": False, "residual_score": None,
        "vendor_approved": False, "all_facts_unconfirmed": True}
    model = captured[0]
    policy = model.customer_context["methodology_snapshot"]
    requirement = next(item for item in policy["requirements"] if item["id"] == result["control_id"])
    assert requirement["criteria"] == case["customer_threshold"]
    assert policy["version"] == result["policy_version"] == "m7-q2b-" + case["case_id"].lower()
    originals = {source["filename"]: source for source in case["sources"]}
    bounds = {bound.document.filename: bound for bound in model.documents}
    assert set(bounds) == set(originals)
    for source in result["input_sources"]:
        name = source["filename"]
        raw = originals[name]["content_utf8"].encode("utf-8")
        assert sha256(raw).hexdigest() == originals[name]["sha256"] == source["original_sha256"]
        expected = source["original_sha256"] if variant == "original" else ENVELOPE_HASHES[name]
        bound = bounds[name]
        assert sha256(bound.source.content).hexdigest() == bound.content_sha256 == expected
        assert source["actual_evaluated_sha256"] == expected
        assert bound.source.content.endswith(raw)
        assert source["original_bytes_used"] is (bound.source.content == raw)
        assert bool(source["adapter_added_lines"]) is (bound.source.content != raw)
        assert bound.fingerprint == source["lma_binding_fingerprint"]
    citations = []
    for evaluation in result["typed_evaluation"]:
        citations.extend(evaluation["facts"])
        for source in evaluation["sources"]:
            citations.extend(source["context_citations"])
        if variant == "original":
            assert not any(fact["eligible_for_preview"] for fact in evaluation["facts"])
    draft = result["focused_draft"]
    citations.extend(draft["citations"] if draft else [])
    segments = {(bound.document.filename, bound.fingerprint, part.location): (bound, ordinal, part)
        for bound in model.documents for ordinal, part in enumerate(bound.document.segments, 1)}
    for citation in citations:
        bound, ordinal, part = segments[(citation["filename"], citation["source_fingerprint"], citation["location"])]
        assert citation["source_id"] == f"{bound.source.document_id}:{ordinal}"
        assert citation["quote"] and citation["quote"] in part.text
        assert citation["quote"] in bound.source.content.decode("utf-8")
        assert citation.get("confirmed", False) is False
    if result["control_id"] == "PAM-01":
        assert not result["typed_evaluation"] and draft is None
