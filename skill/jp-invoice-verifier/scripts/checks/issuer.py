"""Issuer-name comparison against the registry name."""
from .normalize import normalize_name, strip_company_form


def name_match(printed, registry_name):
    """'exact' (same after NFKC/space/(株) normalisation), 'same_core' (same without the legal form), else 'different'."""
    if normalize_name(printed) == normalize_name(registry_name):
        return "exact"
    core_a, core_b = strip_company_form(printed), strip_company_form(registry_name)
    return "same_core" if core_a and core_a == core_b else "different"
