import json
import dataclasses
from datetime import date
from decimal import Decimal
from enum import Enum  # orchestrator fix: crash bug -- used below but never
                        # imported in the raw model output (see QUALITY-LOG.md)
from typing import Any, Dict, List, Tuple
from .models import Report, Finding, Transaction

def _json_safe(obj: Any) -> Any:
    """
    Recursively converts custom types (Decimal, date, dataclasses) into JSON-serializable formats.
    """
    if isinstance(obj, Enum):
        return obj.value
    
    if isinstance(obj, Decimal):
        # Return as a string with 2 decimal places
        return f"{obj:.2f}"
    
    if isinstance(obj, date):
        return obj.isoformat()
    
    if isinstance(obj, tuple):
        # Convert tuple to list
        return [_json_safe(x) for x in obj]
    
    if isinstance(obj, list):
        return [_json_safe(x) for x in obj]
    
    if isinstance(obj, dict):
        return {k: _json_safe(v) for k, v in obj.items()}

    # Handle dataclass instances
    if dataclasses.is_dataclass(obj):
        result = {}
        for field in dataclasses.fields(obj):
            field_name = field.name
            value = getattr(obj, field_name)
            result[field_name] = _json_safe(value)
        return result
    
    # Base case: return as-is (strings, ints, bools, etc.)
    return obj

def render_json(report: Report) -> str:
    """
    Converts a Report object into a structured JSON string.
    """
    
    def serialize_transaction(txn: Transaction) -> Dict[str, Any]:
        """Serializes a Transaction. Evidence-list capping happens in the caller."""
        return {
            "date": txn.date.isoformat(),
            "description": txn.description,
            "amount": f"{txn.amount:.2f}",
            "txn_type": txn.txn_type,
            "line_number": txn.line_number
        }

    def serialize_finding(finding: Finding) -> Dict[str, Any]:
        """Serializes a Finding, including capped evidence."""
        
        # Cap evidence list (first 3 + last 3)
        evidence_list = finding.evidence
        if len(evidence_list) > 6:
            capped_evidence = evidence_list[:3] + evidence_list[-3:]
        else:
            capped_evidence = evidence_list
            
        serialized_evidence = [
            serialize_transaction(txn) for txn in capped_evidence
        ]

        return {
            "type": finding.finding_type.value,
            "merchant": finding.canonical_merchant,
            "confidence": finding.confidence.value,
            "detail": _json_safe(finding.detail),
            "annual_cost": f"{finding.annual_cost:.2f}",
            # orchestrator fix: crash bug -- raw `date` objects aren't
            # JSON-serializable; the model passed the tuple through unconverted
            # (see QUALITY-LOG.md).
            "date_range": _json_safe(finding.date_range),
            "evidence": serialized_evidence,
            "note": finding.note
        }

    # Build the final structure
    findings_dicts = [serialize_finding(f) for f in report.findings]
    
    output_dict = {
        "schema_version": "1.0",
        "generated_at": report.generated_at,
        "currency": report.currency,
        "llm_used": report.llm_used,
        "llm_model": report.llm_model,
        "csv_info": {
            "row_count": report.csv_row_count,
            "formats_detected": report.formats_detected,
            "date_range": _json_safe(report.csv_date_range),  # orchestrator fix, same bug as above
        },
        "total_annual_leak": f"{report.total_annual_leak:.2f}",
        "caveats": report.caveats,
        "findings": findings_dicts
    }

    # Use json.dumps with indent=2
    return json.dumps(output_dict, indent=2)
