"""The ONE repeat check of the relaunch pool versions (owner hot fixes REMOVE-REPEAT-PASSES-HOTFIX-NOW and
SAME-TINY-CHECK-ALL-3, 7 Dec 2026: Motor 1.10, Ribbed Bracket 2.1, AI Chip Cooling 1.1): no full-bank inference pair.

Each of these versions already registers a ROW CHECK (``row_check`` in its pool constants; the hard gate
``row_independence``): a FRESH instance of the retained model answers a keyed subset of the graded rows in a keyed order
(`pool_menu.rowcheck_plan`, the grading host's key, per grade), and any answer that differs from the graded one beyond
the registered tolerance fails the grade. That re-check is the tiny keyed repeat, the same for all three:

- **No pair runs** (the receiver skips `_inference_pair_raw`); no repeat evidence may ride in the originals.
- **The repeat answers ARE the row check's fresh answers** (`rowcheck_twins`): the twin of a re-checked row is its
  fresh answer, as it came; every other row's twin is its graded answer. The measure is given those twin rows as its
  two repeats (`twin_rows`), so a version's own repeat gate (Motor's ``pool_repeat_agreement``: the ``paired_repeat``
  rule, 32 float32 ulp on the torque slice) compares the graded answer with the fresh one on every re-checked row,
  under its own unchanged tolerance. Ribbed Bracket and Cooling register no repeat gate, so the twins are read by
  nothing but the length check; their row check grades the same fresh answers as before.
- The re-check side file is the one the measure itself reads and checks against its keyed plan (`pool_exam.measure`),
  staged by the receiver around this producer (`pool_menu.staged_rowcheck`); with nothing staged the grade is typed
  unavailable (Carbon's gap), never a candidate verdict.

Missing or inconsistent evidence is typed unavailable (``dual_repeat_evidence_unavailable``), never a candidate verdict.

**Identity.** The producer binding is the pack's pinned digest, EXACTLY (`physical_dual_pack.producer_digest` of the
version's sealed adapter). This module is in NO producer digest (``_SHARED_FILES`` and every adapter's ``FILES``), so
every sealed pack, its producer, measurement contract and pay digests stay as sealed; its bytes are pinned by the
door's own released commit, and the door's start-up line names this file's sha256
(`lean_recipe_retention.subset_repeat_serve_check`). What it changes is which rows are re-asked, never a score input:
the measure, its gates and every scored value are the pinned producer's.

DEVELOPMENT only: no qualification, weight, reward or LIVE authority.
"""

from __future__ import annotations

from carbon.scoring import physical_dual_pack as physical

#: The versions graded here (every other version keeps its full pair, unchanged).
VERSIONS = frozenset(
    {
        ("electric-motor-magnetics", "1.10"),
        ("f08-ribbed-bracket", "2.1"),
        ("ai-chip-cooling", "1.1"),
    }
)


def is_routed_version(challenge, version) -> bool:
    """Whether this module grades the version (its repeat check is its row check)."""
    return (challenge, version) in VERSIONS


def rowcheck_twins(staged, n_rows, refused):
    """The twin per graded row from the staged row-check side file: the fresh answer on a re-checked row, None on every
    other row; or a typed refusal (Carbon's gap). The measure checks the same file against its keyed plan.
    """
    from carbon.scoring import pool_exam, pool_menu

    if type(staged) is not bytes:
        raise refused("dual_repeat_evidence_unavailable:rowcheck_not_staged")
    try:
        recheck = pool_menu.read_rowcheck_side_file(staged)
    except pool_exam.ExamRefused as exc:
        raise refused("dual_repeat_evidence_unavailable:" + exc.code) from exc
    positions = recheck["positions"]
    if (
        not positions
        or len(set(positions)) != len(positions)
        or max(positions) >= n_rows
    ):
        raise refused("dual_repeat_evidence_unavailable:rowcheck_positions")
    twins = [None] * n_rows
    for position, answer in zip(positions, recheck["outputs"], strict=True):
        twins[position] = tuple(answer)
    return twins


def _staged_rowcheck():
    from carbon.scoring import pool_menu

    return pool_menu._STAGED.get()


def twin_rows(outputs, twins):
    """The twin row the pool measure is given per graded row: the fresh answer, as it came, on a repeated row (a
    malformed or non-finite one fails the repeat gate, the candidate's); the graded answer itself on every other row.
    """
    return [
        list(output) if twin is None else list(twin)
        for output, twin in zip(outputs, twins, strict=True)
    ]


def measure_pool_subset(adapter, *, outputs, twins, **arguments):
    """The adapter's pool measure of one grade with the row check's fresh answers as its repeat: the version's own
    repeat gate (if it registers one) reads the two twin rows (`twin_rows`); nothing else of the measure reads them.
    """
    if (
        type(outputs) is not list
        or type(twins) is not list
        or len(twins) != len(outputs)
    ):
        raise adapter.Refused("motor_prediction_roster")
    repeat = twin_rows(outputs, twins)
    return adapter.measure(outputs=outputs, repeats=[repeat, repeat], **arguments)


def _source():
    from carbon.scoring import private_evaluation_source

    return private_evaluation_source


def _inputs(
    adapter,
    *,
    selected,
    public_root,
    private_root,
    entry,
    job,
    registration,
    references,
    originals,
    source_raw,
    bank,
    interface_names,
):
    """`physical_dual_pack._inputs` for a routed version: the same checks (the producer bound exactly), with the row
    check's fresh answers in place of the pair."""
    import numpy as np

    from carbon.development_session.bundle_construction_worker import _tensors

    source_module = _source()
    refused = source_module.PrivateEvaluationSourceRefused
    require = source_module._producer_require
    require(
        is_routed_version(adapter.CHALLENGE, adapter.VERSION)
        and getattr(adapter, "POOL_GRADED", False),
        "rowcheck_repeat_version_unregistered",
    )
    roles = {}
    for audience, names, root in (
        (
            "public",
            ("accuracy_definition", "important_limit_definition", "design_objective"),
            public_root,
        ),
        ("private", ("score_pack",), private_root),
    ):
        for name in names:
            try:
                roles[name] = selected.read_json_role(
                    root, audience, name, max_bytes=1024 * 1024
                )
            except ValueError as exc:
                raise refused("dual_native_role_unavailable:" + name) from exc
    try:
        train_raw = selected.read_role(
            public_root, "public", "train", max_bytes=16 * 1024**2
        )
        case_bank = selected.read_role(
            private_root, "private", "case_bank", max_bytes=16 * 1024**2
        )
    except ValueError as exc:
        raise refused("dual_native_role_unavailable:train_or_case_bank") from exc
    definition = roles["accuracy_definition"]
    # The pool's truths ride in the carried batch, never in the public accuracy definition.
    if type(bank.get("pool")) is not dict:
        raise refused("dual_native_pool_material_missing")
    definition = {**definition, "pool": bank["pool"]}
    identity = physical.producer_digest(adapter)
    try:
        adapter.validate_definition(definition)
    except adapter.Refused as exc:
        raise refused("dual_native_definition_method") from exc
    require(
        definition.get("producer_digest") == identity
        and definition.get("train_digest")
        == entry.get("train_digest")
        == physical.sha(train_raw)
        and definition.get("bank_digest") == physical.bank_digest(bank),
        "dual_native_producer_or_train_binding",
    )
    require(
        case_bank == _tensors(inputs=np.array(bank["inputs"]))
        and physical.sha(case_bank)
        == entry.get("roles", {}).get("inputs", {}).get("sha256"),
        "dual_native_source_mapping",
    )
    source = source_module._parse_pack_source(source_raw)
    require(
        type(source.get("cases")) is list
        and len(source["cases"]) == 1
        and type(references) is list
        and len(references) == 1
        and len(registration.get("cases", [])) == 1,
        "dual_native_complete_batch_required",
    )
    require(
        source["evaluation_pack_digest"] == selected.manifest_digest
        and source["registration_digest"] == registration.get("registration_digest")
        and source["cases"][0]["query_sha256"] == physical.sha(case_bank)
        and source["cases"][0]["reference_row_sha256"]
        == physical.sha(physical.canonical(references[0]))
        and source["cases"][0]["reference_status"] == references[0].get("status"),
        "dual_native_source_original_binding",
    )
    for field in ("challenge", "challenge_version", "interface_digest", "train_digest"):
        require(
            source.get(field) == entry.get(field) == job.get(field),
            "dual_native_identity",
        )
    if references[0].get("status") != "RESOLVED":
        raise refused(
            "dual_native_reference_infra"
            if references[0].get("status") == "FAILED_INFRA"
            else "dual_native_reference_unresolved"
        )
    require(
        references[0].get("outputs") == physical.flat_references(bank),
        "dual_native_reference_flat_binding",
    )
    _receipt, worker, values, inference = source_module._authenticated_graph_outputs(
        entry, registration, originals
    )
    platform = definition.get("leg_minimum_platform")
    if (
        type(platform) is not dict
        or platform.get("inference_image_id") != worker.get("inference_image_id")
        or platform.get("device_class")
        != registration.get("timing_profile", {}).get("model_device")
    ):
        raise refused("leg_minimum_platform_mismatch")
    n, width = len(bank["case_ids"]), len(bank["references"][0])
    measurement = physical._pool_query_measurement(
        selected, public_root, registration, originals, bank, refused
    )
    require(
        len(values) == n * width and measurement["output_shape"] == [n, width],
        "dual_native_tensor_shape",
    )
    if {"inference_pair_raw", "inference_pair_sha256"} & set(originals):
        # the row check is the repeat: a pair here would be graded by nothing
        raise refused("rowcheck_repeat_has_no_pair")
    twins = rowcheck_twins(_staged_rowcheck(), n, refused)
    return {
        "refused": refused,
        "require": require,
        "roles": roles,
        "definition": definition,
        "train_raw": train_raw,
        "source": source,
        "values": values,
        "twins": twins,
        "inference": inference,
        "n": n,
        "width": width,
        "identity": identity,
    }


def _single_call(originals, refused):
    from carbon.development_session import single_call_timing

    try:
        return single_call_timing.read_side_file(originals.get("single_call_raw"))
    except single_call_timing.SingleCallRefused as exc:
        raise refused("single_call_evidence_unavailable") from exc


def produce(adapter, **kwargs):
    """`physical_dual_pack.produce` for a routed version (pool-graded: no batched timed query), or a typed refusal:
    ``(measured model, benchmark, producer digest)``, read under the ceiling sized from this
    bank (`pair_read_bound`), as `physical_dual_pack.produce` reads it for this version.
    """
    from carbon.scoring import pair_read_bound

    shape = pair_read_bound._bank_shape(kwargs.get("bank"))
    if shape is None:
        with pair_read_bound.held():
            return _produce(adapter, **kwargs)
    with pair_read_bound.raised(pair_read_bound.pair_bytes(*shape)):
        return _produce(adapter, **kwargs)


def _measure_arguments(ctx, bank, interface_names, call_s, outputs_match):
    roles = ctx["roles"]
    return {
        "bank_rows": physical.bank_rows(bank, interface_names),
        "definition": ctx["definition"],
        "limits": roles["important_limit_definition"],
        "objective": roles["design_objective"],
        "train_raw": ctx["train_raw"],
        "names": interface_names,
        "speed_call_seconds": call_s,
        "speed_outputs_match": outputs_match,
    }


def _rows(ctx):
    values, n, width = ctx["values"], ctx["n"], ctx["width"]
    return [list(values[i * width : (i + 1) * width]) for i in range(n)]


def _twins(ctx):
    """The grade's twin rows (the row check's fresh answers, `rowcheck_twins`)."""
    return list(ctx["twins"])


def _produce(
    adapter,
    *,
    selected,
    public_root,
    private_root,
    entry,
    job,
    registration,
    references,
    originals,
    source_raw,
    bank,
    interface_names,
    timing_step,
):
    del timing_step  # a pool-graded version has no batched timed query to agree with
    from carbon.scoring import bundle_benchmark_core as bundle

    ctx = _inputs(
        adapter,
        selected=selected,
        public_root=public_root,
        private_root=private_root,
        entry=entry,
        job=job,
        registration=registration,
        references=references,
        originals=originals,
        source_raw=source_raw,
        bank=bank,
        interface_names=interface_names,
    )
    refused, require = ctx["refused"], ctx["require"]
    roles, source = ctx["roles"], ctx["source"]
    if originals.get("timed_query") is not None:
        raise refused("dual_native_pool_has_no_timed_query")
    call_s, outputs_match = _single_call(originals, refused)
    pack = roles["score_pack"]
    gates = list(pack.get("hard_gates", []))
    try:
        measured = measure_pool_subset(
            adapter,
            outputs=_rows(ctx),
            twins=_twins(ctx),
            **_measure_arguments(ctx, bank, interface_names, call_s, outputs_match),
        )
    except adapter.Refused as exc:
        raise refused("dual_native_" + exc.code) from exc
    require(
        gates == registration["mandatory_gates"] == list(measured["gates"]),
        "dual_native_gate_contract",
    )

    def leg(value):
        if value is None:
            return {"status": "CANDIDATE_INVALID", "value": None, "unit": "1"}
        return {"status": "RESOLVED", "value": value, "unit": "1"}

    benchmark = {
        "schema": "carbon.scoring.dual-benchmark-input.v1",
        "scope": pack["scope"],
        "challenge": adapter.CHALLENGE,
        "physics_contract_digest": pack["physics_contract_digest"],
        "measurement_contract_digest": pack["measurement_contract_digest"],
        "population_role": source["cases"][0]["role"],
        "common_mask_digest": physical.sha(physical.canonical(source["cases"])),
        "models": [
            {
                "artifact_digest": entry["entry_id"],
                "gates": {
                    k: ("PASS" if measured["gates"][k] else "FAIL") for k in gates
                },
                "measurements": {
                    physical.METRICS["A"]: leg(measured["A"]),
                    physical.METRICS["D"]: leg(measured["D"]),
                },
                "decision_outcome": measured["decision_outcome"],
            }
        ],
    }
    model = bundle.measurement_from_saved_inference(
        entry,
        registration,
        ctx["inference"],
        gates={k: measured["gates"][k] for k in gates},
        single_call_raw=originals["single_call_raw"],
    )
    return model, benchmark, ctx["identity"]


def _resolve(selected_pack, private_root, entry, copy_hotkey):
    """The version's sealed adapter and bank, exactly as `private_evaluation_source.produce_dual_benchmark_input`
    resolves a physical version's."""
    from carbon.scoring import sealed_batch_source

    source_module = _source()
    challenge = entry.get("challenge") if type(entry) is dict else None
    version = entry.get("challenge_version") if type(entry) is dict else None
    if not is_routed_version(challenge, version):
        raise source_module.PrivateEvaluationSourceRefused(
            "rowcheck_repeat_version_unregistered"
        )
    adapter = source_module._physical_adapter(challenge, version)
    if adapter is None:
        raise source_module.PrivateEvaluationSourceRefused(
            "dual_measurement_producer_unavailable"
        )
    try:
        sealed = sealed_batch_source.resolve(
            challenge=adapter.CHALLENGE,
            version=version,
            selected_pack=selected_pack,
            private_root=private_root,
            development_adapter=adapter,
            copy_hotkey=copy_hotkey,
        )
        if sealed is None:
            raise source_module.PrivateEvaluationSourceRefused(
                "subset_repeat_needs_the_sealed_bank"
            )
        bank, adapter = sealed
        names = physical.input_names(adapter)
    except sealed_batch_source.SealedBankRefused as exc:
        raise source_module.PrivateEvaluationSourceRefused(exc.code) from exc
    except (ImportError, ValueError) as exc:
        if isinstance(exc, source_module.PrivateEvaluationSourceRefused):
            raise
        raise source_module.PrivateEvaluationSourceRefused(
            "dual_native_role_unavailable:development_bank"
        ) from exc
    return adapter, bank, names


def _produce_input(
    *,
    selected_pack,
    public_root,
    private_root,
    entry,
    trusted_job,
    registration,
    references,
    graph_originals,
    evaluation_source_receipt_raw,
    timing_step,
    copy_hotkey,
    single_call_raw,
):
    adapter, bank, names = _resolve(selected_pack, private_root, entry, copy_hotkey)
    return produce(
        adapter,
        selected=selected_pack,
        public_root=public_root,
        private_root=private_root,
        entry=entry,
        job=trusted_job,
        registration=registration,
        references=references,
        originals=(
            graph_originals
            if single_call_raw is None
            else {**graph_originals, "single_call_raw": single_call_raw}
        ),
        source_raw=evaluation_source_receipt_raw,
        bank=bank,
        interface_names=names,
        timing_step=timing_step,
    )


def produce_dual_benchmark_input(*, copy_hotkey=None, single_call_raw=None, **kwargs):
    """`private_evaluation_source.produce_dual_benchmark_input` for a routed version: ``(measured model,
    benchmark, producer digest)`` (the pinned one: the binding is exact)."""
    return _produce_input(
        copy_hotkey=copy_hotkey, single_call_raw=single_call_raw, **kwargs
    )


def produce_registered_dual_measurement(
    *, copy_hotkey=None, single_call_raw=None, **kwargs
):
    """`private_evaluation_source.produce_registered_dual_measurement` for a routed version: the same shared
    receipt builder, under the pack's pinned producer (bound exactly)."""
    measured_model, benchmark, producer_digest = _produce_input(
        copy_hotkey=copy_hotkey, single_call_raw=single_call_raw, **kwargs
    )
    return _source().build_dual_measurement_receipt(
        selected_pack=kwargs["selected_pack"],
        public_root=kwargs["public_root"],
        private_root=kwargs["private_root"],
        entry=kwargs["entry"],
        measured_model=measured_model,
        graph_originals=kwargs["graph_originals"],
        evaluation_source_receipt_raw=kwargs["evaluation_source_receipt_raw"],
        benchmark=benchmark,
        producer_digest=producer_digest,
    )


def bootstrap_total_se(
    adapter,
    *,
    selected,
    public_root,
    private_root,
    entry,
    job,
    registration,
    references,
    originals,
    source_raw,
    bank,
    interface_names,
    exam_key,
    resamples=200,
    report=None,
):
    """`pool_exam_se.bootstrap_total_se` for a routed version: the same target-cluster SE, the grade measured
    through `measure_pool_subset`."""
    from carbon.scoring import pool_exam

    ctx = _inputs(
        adapter,
        selected=selected,
        public_root=public_root,
        private_root=private_root,
        entry=entry,
        job=job,
        registration=registration,
        references=references,
        originals=originals,
        source_raw=source_raw,
        bank=bank,
        interface_names=interface_names,
    )
    refused = ctx["refused"]
    call_s, outputs_match = _single_call(originals, refused)
    capture = {}
    try:
        measure_pool_subset(
            adapter,
            outputs=_rows(ctx),
            twins=_twins(ctx),
            capture=capture,
            **_measure_arguments(ctx, bank, interface_names, call_s, outputs_match),
        )
        # the same custody records `pool_exam_se.bootstrap_total_se` hands on, from the same capture
        if report is not None and "accuracy" in capture:
            report["accuracy"] = capture["accuracy"]
            if "case_errors" in capture:
                report["case_errors"] = capture["case_errors"]
        if report is not None and "gate_verdicts" in capture:
            report["gate_verdicts"] = capture["gate_verdicts"]
        spread, sizes = pool_exam.target_bootstrap_se(
            capture.get("se_basis"), exam_key, resamples=resamples
        )
    except (adapter.Refused, pool_exam.ExamRefused) as exc:
        raise refused(
            getattr(exc, "code", None) or "bootstrap_pool_unmeasurable"
        ) from exc
    if report is not None:
        report["n_targets"] = sizes
    return spread


__all__ = [
    "VERSIONS",
    "bootstrap_total_se",
    "is_routed_version",
    "measure_pool_subset",
    "produce",
    "produce_dual_benchmark_input",
    "produce_registered_dual_measurement",
    "rowcheck_twins",
    "twin_rows",
]
