"""Validate independent relevance sidecars without importing the Agent runtime."""


def unique_ids(value, *, name):
    if not isinstance(value, list) or any(not isinstance(x, str) or not x.strip() for x in value):
        raise ValueError(f"{name} must be a list of nonblank string IDs.")
    if len(set(value)) != len(value):
        raise ValueError(f"Duplicate IDs in {name}.")
    return value


def validate_judgments(data):
    if data.get("version") != 1:
        raise ValueError("Unsupported judgment version.")
    corpora = data.get("corpora", {})
    if not corpora:
        raise ValueError("No evidence catalogs supplied.")
    for name, catalog in corpora.items():
        identifiers = unique_ids(catalog.get("reviewed_evidence_ids"), name=f"{name} catalog")
        if not identifiers or [u["id"] for u in catalog["units"]] != identifiers:
            raise ValueError(f"Canonical catalog order or membership differs: {name}")
    cases = {}
    for case in data.get("cases", []):
        identifier = case.get("id")
        if not isinstance(identifier, str) or not identifier.strip() or identifier in cases:
            raise ValueError("Missing or duplicate case ID.")
        if case.get("corpus") not in corpora:
            raise ValueError(f"Unknown corpus for {identifier}.")
        scope = set(corpora[case["corpus"]]["reviewed_evidence_ids"])
        required = unique_ids(case.get("required_evidence_ids"), name=f"{identifier} required")
        unjudged = unique_ids(case.get("unjudged_evidence_ids"), name=f"{identifier} unjudged")
        grades = case.get("grades")
        if not isinstance(grades, dict) or any(type(v) is not int or v not in {0, 1, 2} for v in grades.values()):
            raise ValueError(f"Invalid relevance grade: {identifier}")
        if not (set(required) | set(unjudged) | set(grades)) <= scope:
            raise ValueError(f"Unknown evidence ID in {identifier}.")
        if set(grades) & set(unjudged):
            raise ValueError(f"Conflicting judged and unjudged IDs in {identifier}.")
        if case.get("review_scope") != "entire_corpus" or "other_reviewed_grade" not in case:
            raise ValueError(f"An explicit complete review scope/default is required: {identifier}")
        default = case["other_reviewed_grade"]
        if case.get("status") == "answerable":
            if type(default) is not int or default != 0 or not required:
                raise ValueError(f"Answerable cases need a reviewed-zero default and mandatory IDs: {identifier}")
        elif case.get("status") == "not_applicable":
            if required or grades or default is not None or set(unjudged) != scope:
                raise ValueError(f"Non-answerable cases must not invent a relevance reference: {identifier}")
        else:
            raise ValueError(f"Unknown case status: {identifier}")
        expanded = {value: None if value in unjudged else grades.get(value, default)
                    for value in corpora[case["corpus"]]["reviewed_evidence_ids"]}
        if any(expanded[value] not in {1, 2} for value in required):
            raise ValueError(f"Mandatory evidence must have a positive reviewed grade: {identifier}")
        cases[identifier] = case | {"all_grades": expanded}
    if not cases:
        raise ValueError("No judgment cases supplied.")
    return {"corpora": corpora, "cases": cases, "review": data.get("review", {})}
