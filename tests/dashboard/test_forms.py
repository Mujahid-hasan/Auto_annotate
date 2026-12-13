"""Unit tests for dashboard/forms.py - the three workflow forms' pure view logic.

Every label, help line, unit, default, group, summary, result and history row is
built here; the tests pin the invariants the pages rely on: full field coverage,
at most three decisions, units on numbers, real defaults only, no banned
placeholder words, and honest result views for measured, unmeasured and failed
runs.
"""

import sys

import pytest

from dashboard import config, forms, settings


def defaults(workflow):
    return settings.defaults(workflow)


def walk_strings(value):
    """Every string inside a nested payload (renderer-visible text)."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from walk_strings(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from walk_strings(item)


def assert_no_banned(view):
    for text in walk_strings(view):
        lowered = text.lower()
        assert "not_measured" not in lowered, text
        assert "undefined" not in lowered, text
        assert "nan" not in lowered, text
        assert not any(word == "null" for word in lowered.replace(":", " ").split()), text


def fields_of(form):
    fields = [field for decision in form["decisions"] for field in decision["fields"]] + \
        [field for group in form["advanced"]["groups"] for field in group["fields"]]
    for group in (form.get("model") or {}).get("groups", []):
        fields.extend(group["fields"])
    return fields


def keys_of(form):
    return [field["key"] for field in fields_of(form)]


# --- the form model ---------------------------------------------------------

@pytest.mark.parametrize("workflow", ["crop-verification", "annotation"])
def test_form_covers_every_allowlisted_setting_exactly_once(workflow):
    form = forms.form_view(workflow, defaults(workflow), defaults(workflow),
                           class_choices=config.CLASSES)
    assert sorted(keys_of(form)) == sorted(settings.FIELDS[workflow])


def test_inference_forms_cover_every_option_the_endpoint_accepts():
    from dashboard import inference

    payload = defaults("inference")
    for target, allowed, extra in (
            ("crop", inference.CROP_FIELDS, ()),
            ("full", inference.FULL_FIELDS, ("save_crops",))):
        form = forms.form_view("inference", payload, payload, target=target,
                               class_choices=config.CLASSES)
        assert sorted(keys_of(form)) == sorted(set(allowed) | set(extra)), target


@pytest.mark.parametrize("workflow", ["crop-verification", "annotation"])
def test_at_most_three_visible_decisions_each_with_legend_and_help(workflow):
    form = forms.form_view(workflow, defaults(workflow), defaults(workflow))
    assert 1 <= len(form["decisions"]) <= 3
    for decision in form["decisions"]:
        assert decision["legend"].strip()
        assert decision["help"].strip()
        assert decision["fields"]


def test_inference_has_three_decisions_per_mode():
    payload = defaults("inference")
    for target in ("crop", "full"):
        form = forms.form_view("inference", payload, payload, target=target)
        assert len(form["decisions"]) == 3


def test_inference_model_and_server_live_in_one_shared_disclosure():
    payload = defaults("inference")
    forms_by_target = {target: forms.form_view("inference", payload, payload,
                                              target=target)
                       for target in ("crop", "full")}
    for target, form in forms_by_target.items():
        own = {field["key"] for group in form["advanced"]["groups"]
               for field in group["fields"]}
        assert "vllm_url" not in own and "model" not in own, target
        shared = [group["fields"] for group in form["model"]["groups"]]
        assert [field["key"] for group in shared for field in group] == \
            ["vllm_url", "model"], target
        assert form["model"]["summary"] == "Model settings (2)"
    assert [f["label"] for f in fields_of(forms_by_target["crop"])
            if f["key"] in ("vllm_url", "model")] == \
        [f["label"] for f in fields_of(forms_by_target["full"])
         if f["key"] in ("vllm_url", "model")]


@pytest.mark.parametrize("workflow", ["crop-verification", "annotation", "inference"])
def test_every_numeric_field_has_a_unit(workflow):
    payload = defaults(workflow)
    for target in (("crop", "full") if workflow == "inference" else (None,)):
        form = forms.form_view(workflow, payload, payload, target=target)
        for field in fields_of(form):
            if field["kind"] in ("int", "float"):
                assert field.get("unit"), (workflow, target, field["key"])


@pytest.mark.parametrize("workflow", ["crop-verification", "annotation", "inference"])
def test_defaults_are_shown_and_explained(workflow):
    payload = defaults(workflow)
    form = forms.form_view(workflow, payload, payload)
    for field in fields_of(form):
        assert field["default_text"].startswith("Default:")
        assert field["is_default"] is True, field["key"]


def test_a_saved_override_is_not_marked_as_the_default():
    payload = defaults("crop-verification")
    payload["limit"] = 7
    form = forms.form_view("crop-verification", payload, defaults("crop-verification"))
    limit = next(field for field in fields_of(form) if field["key"] == "limit")
    assert limit["is_default"] is False
    assert limit["value"] == 7
    assert limit["default_text"] == "Default: 0 crops"


def test_a_narrowed_class_list_can_be_widened_again():
    payload = defaults("crop-verification")
    payload["classes"] = ["telehandler"]
    form = forms.form_view("crop-verification", payload, defaults("crop-verification"),
                           class_choices=config.CLASSES)
    field = next(f for f in fields_of(form) if f["key"] == "classes")
    values = [choice["value"] for choice in field["choices"]]
    assert sorted(values) == sorted(config.CLASSES)
    assert [c["value"] for c in field["choices"] if c["selected"]] == ["telehandler"]


def test_nullable_paths_render_empty_never_null():
    payload = defaults("crop-verification")
    form = forms.form_view("crop-verification", payload, payload)
    prompt_file = next(f for f in fields_of(form) if f["key"] == "prompt_file")
    assert "value" not in prompt_file
    assert prompt_file["placeholder"]
    assert prompt_file["nullable"] is True


def test_inference_crop_judges_exactly_one_class_with_a_single_select():
    payload = defaults("inference")
    form = forms.form_view("inference", payload, payload, target="crop",
                           class_choices=config.CLASSES)
    field = next(f for f in fields_of(form) if f["key"] == "classes")
    assert field["kind"] == "one"
    assert field["value"] in config.CLASSES


@pytest.mark.parametrize("workflow", ["crop-verification", "annotation"])
def test_form_payload_contains_no_banned_placeholder(workflow):
    form = forms.form_view(workflow, defaults(workflow), defaults(workflow),
                           class_choices=config.CLASSES)
    assert_no_banned(form)


def test_unknown_workflow_is_refused():
    with pytest.raises(ValueError):
        forms.form_view("nope", {}, {})


def test_every_setting_has_a_label_and_help():
    for workflow in forms.WORKFLOWS:
        for key in forms.FIELD_SPECS[workflow]:
            assert forms.FIELD_SPECS[workflow][key]["label"].strip(), key
            assert forms.FIELD_SPECS[workflow][key].get("help"), (workflow, key)


# --- argv and checks --------------------------------------------------------

def test_argv_map_handles_multi_value_and_boolean_flags():
    flags = forms.argv_map([sys.executable, "scripts/verify_crops.py",
                            "--classes", "telehandler", "concrete_mixer_truck",
                            "--lenient", "--limit", "5"])
    assert flags["--classes"] == ["telehandler", "concrete_mixer_truck"]
    assert flags["--lenient"] == []
    assert flags["--limit"] == ["5"]


def test_check_rows_reads_lists_booleans_and_humanises_unknown_keys():
    rows = forms.check_rows({"classes": ["a", "b"], "display_only": True,
                             "maxlen_frame": 65536, "nothing": None})
    by_key = {row["k"]: row["v"] for row in rows}
    assert by_key["Allowed classes"] == "a, b"
    assert by_key["Display only"] == "yes"
    assert by_key["Max frame tokens"] == "65536"
    assert "Nothing" not in by_key


# --- what will run ----------------------------------------------------------

def _propose_argv(frames="20", images=None, out="reports/raw.jsonl"):
    argv = [sys.executable, "scripts/annotation/propose.py", "--dataset", "ds_1",
            "--frames", frames, "--workers", "10", "--size", "1024",
            "--overlap", "0.2", "--upscale", "2", "--resample", "NEAREST",
            "--max-tokens", "8192", "--discriminators", "sharpened",
            "--box-rule", "whole", "--expand", "0.0", "--out", out]
    if images:
        argv += ["--images", images]
    return argv


def test_annotation_preview_summary_is_a_sentence_with_units():
    payload = {"argv": _propose_argv(), "checks": {"classes": ["a"]},
               "preview_sha256": "a" * 64}
    view = forms.preview_summary("annotation", payload)
    assert view["headline"] == "Annotate 20 frames of ds_1 with the vision model."
    facts = {fact["k"]: fact["v"] for fact in view["facts"]}
    assert facts["Frames"] == "20 frames"
    assert facts["Tile size"] == "1024 px"
    assert facts["Tile overlap"] == "20%"
    assert facts["Workers"] == "10 parallel requests"
    assert facts["Max tokens"] == "8192 tokens"
    assert facts["Output file"] == "reports/raw.jsonl"
    assert view["details"]["argv"].startswith(sys.executable)
    assert view["details"]["checks"][0]["k"] == "Allowed classes"
    assert view["details"]["fingerprint"]["short"] == "a" * 12
    assert_no_banned(view)


def test_annotation_zero_frames_means_every_frame():
    view = forms.preview_summary("annotation", {"argv": _propose_argv(frames="0")})
    assert "every frame" in view["headline"]
    assert {f["k"]: f["v"] for f in view["facts"]}["Frames"] == "every frame"


def test_annotation_explicit_images_win_the_headline():
    view = forms.preview_summary("annotation",
                                 {"argv": _propose_argv(images="a.jpg,b.jpg")})
    assert "listed images" in view["headline"]
    assert {f["k"]: f["v"] for f in view["facts"]}["Explicit images"] == "a.jpg,b.jpg"


def _verify_argv(extra=()):
    return [sys.executable, "scripts/verify_crops.py",
            "--annotations", "a.json", "--crops-dir", "crops",
            "--vllm-url", "http://server/v1", "--model", "m",
            "--classes", "telehandler", "concrete_mixer_truck",
            "--output", "reports/verifications.json", *extra]


def test_crop_preview_defaults_to_the_strict_prompt():
    view = forms.preview_summary("crop-verification", {"argv": _verify_argv()})
    assert "telehandler, concrete_mixer_truck" in view["headline"]
    facts = {fact["k"]: fact["v"] for fact in view["facts"]}
    assert facts["Prompt"] == "Strict"
    assert facts["Annotations"] == "a.json"
    assert facts["Model server"] == "http://server/v1"


def test_crop_preview_reads_lenient_file_manifest_and_limit():
    lenient = forms.preview_summary("crop-verification",
                                    {"argv": _verify_argv(("--lenient",))})
    facts = {f["k"]: f["v"] for f in lenient["facts"]}
    assert facts["Prompt"] == "Lenient"

    file_mode = forms.preview_summary(
        "crop-verification",
        {"argv": _verify_argv(("--prompt-file", "configs/p.txt",
                               "--manifest", "reports/m.jsonl", "--limit", "5"))})
    facts = {f["k"]: f["v"] for f in file_mode["facts"]}
    assert facts["Prompt file"] == "configs/p.txt"
    assert facts["Manifest"] == "reports/m.jsonl"
    assert facts["Limit"] == "5"
    assert "Prompt" not in facts


def test_preview_summary_survives_a_payload_without_argv():
    view = forms.preview_summary("annotation", {"checks": {}})
    assert view["headline"]
    assert view["facts"] == []
    assert "details" not in view
    assert_no_banned(view)


# --- workflow results -------------------------------------------------------

def _verify_record(rows, result="ok"):
    scored = [row for row in rows if row.get("verdict") not in (None, "parse_error")]
    correct = sum(1 for row in scored if row["verdict"] == row["baseline_status"])
    return {
        "result": result, "returncode": 0 if result == "ok" else 1,
        "stdout": "prompt_sha256: " + "b" * 64,
        "summary": {
            "status": "measured" if scored else "not_measured",
            "agreement_rate": (correct / len(scored)) if scored else None,
            "prompt_sha256": "b" * 64,
            "source": "reports/verifications.json",
            "rows": rows,
        },
    }


def test_crop_result_measured_shows_agreement_and_known_cells_only():
    rows = [
        {"crop_key": "c0", "verdict": "good", "predicted_class": "telehandler",
         "confidence": 0.9, "baseline_status": "good"},
        {"crop_key": "c1", "verdict": "bad", "predicted_class": "telehandler",
         "confidence": 0.7, "baseline_status": "good"},
        {"crop_key": "c2", "verdict": "good", "predicted_class": "mixer",
         "confidence": None, "baseline_status": "good"},
        {"crop_key": "c3", "verdict": "good", "predicted_class": "person",
         "confidence": 0.5, "baseline_status": "good"},
        {"crop_key": "c4", "verdict": "bad", "predicted_class": "telehandler",
         "confidence": 0.6, "baseline_status": "bad"},
    ]
    view = forms.result_view("crop-verification", _verify_record(rows))
    assert view["state"] == "ok"
    assert view["agreement"]["value"] == "80.0%"
    assert view["agreement"]["detail"] == "4 of 5 scored crops match the baseline label"
    assert len(view["rows"]) == 5
    # c2 has no confidence: the cell is omitted, never "null".
    c2 = view["rows"][2]["cells"]
    assert [cell["k"] for cell in c2] == ["Crop", "Verdict", "Predicted", "Baseline"]
    assert view["prompt"]["full"] == "b" * 64
    assert view["output"]["path"] == "reports/verifications.json"
    assert_no_banned(view)


def test_crop_result_unmeasured_teaches_instead_of_printing_placeholders():
    view = forms.result_view("crop-verification",
                             {"result": "ok", "summary": {"status": "not_measured",
                                                          "rows": []}})
    assert "agreement" not in view
    assert view["empty"]["title"] == "No agreement was measured"
    assert view["empty"]["why"]
    assert_no_banned(view)


def test_annotation_result_reads_provenance_and_states_what_it_cannot_show():
    stdout = ("frames=20\nprompt_sha256=" + "c" * 64 +
              "  discriminators_sha256=" + "d" * 64 + "\n")
    view = forms.result_view("annotation", {"result": "ok", "returncode": 0,
                                            "stdout": stdout})
    hashes = {row["k"]: row["sha"]["full"] for row in view["fingerprints"]}
    assert hashes["Prompt fingerprint"] == "c" * 64
    assert hashes["Wording fingerprint"] == "d" * 64
    assert view["fingerprints"][0]["sha"]["short"] == "c" * 12
    assert "no proposal rows" in view["note"]
    assert_no_banned(view)


def test_failed_run_is_named_as_failed_with_its_error_output():
    view = forms.result_view("annotation", {
        "result": "failed", "returncode": 1, "stderr": "Traceback: boom",
        "stdout": ""})
    assert view["state"] == "failed"
    assert view["headline"] == "The run failed."
    facts = {fact["k"]: fact["v"] for fact in view["facts"]}
    assert facts["Outcome"] == "Failed"
    assert facts["Exit code"] == "1"
    assert "boom" in facts["Error output"]
    assert_no_banned(view)


# --- inference --------------------------------------------------------------

MOUNTS = [{"url": "/Datasets", "root": "Datasets"},
          {"url": "/gold", "root": "reports/annotation/gold_set"}]


def _infer_options(**overrides):
    options = {"image": "Datasets/telehandler/frame_1.jpg",
               "model": "qwen3-vl-verification", "classes": ["telehandler"],
               "prompt_mode": "strict", "max_tokens": 512,
               "vllm_url": "http://server/v1", "score": None,
               "box_rule": "whole", "discriminators": "sharpened",
               "save_crops": False}
    options.update(overrides)
    return options


def test_inference_summary_previews_a_servable_image():
    summary = forms.inference_summary("crop", _infer_options(), "prompt", "e" * 64,
                                      None, mounts=MOUNTS)
    assert summary["image"]["src"] == "/Datasets/telehandler/frame_1.jpg"
    facts = {fact["k"]: fact["v"] for fact in summary["facts"]}
    assert facts["Classes"] == "telehandler"
    assert facts["Max tokens"] == "512 tokens"
    assert summary["prompt"]["short"] == "e" * 12
    assert summary["prompt"]["text"] == "prompt"
    assert_no_banned(summary)


def test_inference_summary_says_when_the_image_cannot_be_served():
    summary = forms.inference_summary(
        "crop", _infer_options(image="reports/other/x.jpg"), "prompt", "e" * 64,
        None, mounts=MOUNTS)
    assert "image" not in summary or "src" not in summary.get("image", {})
    assert "Datasets/" in summary["image"]["note"]


def test_image_preview_maps_only_real_mounts():
    assert forms.image_preview("", MOUNTS) is None
    assert forms.image_preview("Datasets/a.jpg", MOUNTS)["src"] == "/Datasets/a.jpg"
    assert forms.image_preview("reports/annotation/gold_set/b.jpg",
                               MOUNTS)["src"] == "/gold/b.jpg"
    assert "note" in forms.image_preview("reports/elsewhere/c.jpg", MOUNTS)
    assert "note" in forms.image_preview("Datasets/a.jpg", [])
    # The server's file check decides between an image and an honest note.
    assert "src" not in forms.image_preview("Datasets/a.jpg", MOUNTS, exists=False)
    assert "No file" in forms.image_preview("Datasets/a.jpg", MOUNTS,
                                           exists=False)["note"]


def test_inference_result_rows_omit_unknown_cells():
    view = forms.inference_result_view("crop", {
        "status": "ok", "warning": None,
        "rows": [{"validity": "good", "predicted_class": "telehandler",
                  "confidence": 0.9123, "reason": "valid machine",
                  "status": "measured", "model": "m",
                  "prompt_sha256": "f" * 64}]})
    assert view["state"] == "ok"
    cells = {cell["k"]: cell["v"] for cell in view["rows"][0]["cells"]}
    assert cells["Verdict"] == "Good"
    assert cells["Confidence"] == "0.91"
    assert "Status" not in cells
    assert view["prompt"]["short"] == "f" * 12
    assert_no_banned(view)


def test_inference_failure_teaches_and_never_renders_a_null_row():
    view = forms.inference_result_view("crop", {
        "status": "backend_error", "warning": "backend down",
        "rows": [{"validity": None, "predicted_class": None, "confidence": None,
                  "reason": None, "status": "not_measured", "model": "m",
                  "prompt_sha256": "f" * 64}]})
    assert view["state"] == "failed"
    assert view["reason"] == "backend down"
    assert "rows" not in view
    assert view["empty"]["title"] == "No measurement was returned"
    assert view["empty"]["why"] == "backend down"
    assert_no_banned(view)


def test_inference_full_rows_keep_boxes_and_saved_crops():
    view = forms.inference_result_view("full", {
        "status": "ok", "warning": None,
        "rows": [{"bbox_2d": [1, 2, 30, 30], "label": "telehandler",
                  "status": "measured", "crop_path": "reports/annotation/inference_crops/x/crop_0.jpg",
                  "model": "m", "prompt_sha256": "f" * 64}]})
    cells = {cell["k"]: cell["v"] for cell in view["rows"][0]["cells"]}
    assert cells["Box"] == "[1, 2, 30, 30]"
    assert cells["Label"] == "telehandler"
    assert cells["Saved crop"].endswith("crop_0.jpg")


def test_inference_full_with_no_boxes_is_an_honest_empty():
    view = forms.inference_result_view("full", {"status": "ok", "rows": []})
    assert view["empty"]["title"] == "The model returned no boxes"


# --- last result and history ------------------------------------------------

@pytest.mark.parametrize("workflow", ["annotation", "crop-verification", "inference"])
def test_last_result_without_a_run_teaches(workflow):
    last = forms.last_result(workflow, None)
    empty = last["empty"]
    assert empty["title"] == "No result yet"
    # One sentence + why + one action: at most three lines, no explainer.
    assert "what" not in empty
    assert empty["why"] and empty["action"]
    assert len([empty["title"], empty["why"], empty["action"]["label"]]) == 3
    assert empty["action"]["href"].startswith("#")
    assert_no_banned(last)


def _run_row(**overrides):
    row = {"id": "AN-2026-12-10-3f2a", "href": "/runs?run=AN-2026-12-10-3f2a",
           "workflow": "annotation", "workflow_label": "Annotation",
           "action_label": "Propose frames", "when_label": "2 h ago",
           "started_label": "10:00", "duration_label": "00:04:00",
           "status": "succeeded", "status_label": "Succeeded",
           "status_tone": "ok", "numbers": [{"label": "Agreement", "value": "80.0%"}],
           "artifacts": {"count": 2, "label": "2 files", "kinds": ["log", "output"]}}
    row.update(overrides)
    return row


def test_last_result_summarises_the_run_and_links_its_artifacts():
    artifacts = [
        {"id": "log", "kind": "log", "label": "Run log", "size_label": "1.2 KB",
         "download": "/api/runs/AN-1/artifacts/log"},
        {"id": "output-0", "kind": "output", "label": "raw.jsonl",
         "size_label": "4.0 MB", "download": "/api/runs/AN-1/artifacts/output-0"},
    ]
    last = forms.last_result("annotation",
                             {"row": _run_row(),
                              "events": [{"argv": ["python", "propose.py"]}]},
                             artifacts)
    assert last["title"] == "Last run AN-2026-12-10-3f2a"
    assert last["status"] == {"label": "Succeeded", "tone": "ok"}
    facts = {fact["k"]: fact["v"] for fact in last["facts"]}
    assert facts["When"] == "2 h ago"
    assert facts["Agreement"] == "80.0%"
    links = {link["label"]: link["href"] for link in last["links"]}
    assert links["Open run report"] == "/runs?run=AN-2026-12-10-3f2a"
    assert links["Run log (1.2 KB)"].endswith("/artifacts/log")
    assert_no_banned(last)


def test_last_result_without_artifacts_says_so_instead_of_linking_nothing():
    last = forms.last_result("inference", {"row": _run_row(), "events": []})
    assert [link["label"] for link in last["links"]] == ["Open run report"]
    assert last["links_note"]


def test_history_rows_are_readable_and_limited():
    entries = [{"row": _run_row(id=f"IN-2026-12-10-{index:04d}",
                               status_label="Succeeded"),
                "events": [{"model": "m", "rows": 3, "status": "ok"}]}
               for index in range(10)]
    view = forms.history_view("inference", entries, limit=8)
    assert len(view["rows"]) == 8
    assert view["summary"] == "8 recent runs of this workflow"
    assert view["rows"][0]["detail"][0] == {"k": "Model", "v": "m"}
    assert view["rows"][0]["numbers"][0]["k"] == "Agreement"
    assert_no_banned(view)


def test_a_number_without_a_label_is_omitted_never_printed_as_none():
    row = _run_row(numbers=[{"value": "3"}, {"label": "Rows", "value": "2"}])
    history = forms.history_view("inference", [{"row": row, "events": []}])
    assert [n["k"] for n in history["rows"][0]["numbers"]] == ["Rows"]
    last = forms.last_result("inference", {"row": row, "events": []})
    assert [f["k"] for f in last["facts"] if f["k"] == "None"] == []
    assert {"k": "Rows", "v": "2"} in last["facts"]


def test_empty_history_teaches():
    view = forms.history_view("annotation", [])
    assert view["rows"] == []
    assert "empty" in view
    assert "summary" not in view


# --- the page payload -------------------------------------------------------

def test_page_view_for_a_single_form_workflow():
    view = forms.page_view("annotation", defaults("annotation"),
                           defaults("annotation"))
    assert view["title"] == "Annotate images"
    assert len(view["forms"]) == 1
    assert view["forms"][0]["target"] is None
    assert "empty" in view["last"]


def test_page_view_for_inference_builds_both_modes():
    view = forms.page_view("inference", defaults("inference"),
                           defaults("inference"), class_choices=config.CLASSES)
    assert [form["target"] for form in view["forms"]] == ["crop", "full"]
    assert [form["tab"] for form in view["forms"]] == ["Crop", "Full image"]
    assert_no_banned(view)
