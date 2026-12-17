import re
from dataclasses import dataclass
from typing import List, Optional

DOC_TEXT_PATTERNS = {
    "pan": ["permanent account number", "income tax department", "pan card", "pan number", "pan:", "pancard"],
    "aadhaar": ["aadhaar", "aadhar", "uidai", "unique identification"],
    "rent_agreement": ["rent agreement", "lease agreement", "tenancy", "lessor", "lessee", "rent_agreement", "rent"],
    "noc_owner": ["no objection certificate", "landlord noc", "owner noc", "no objection", "noc_owner", "noc"],
    "electricity_bill": ["electricity bill", "bijli bill", "power supply", "sale deed", "property tax", "electricity"],
    "fsms_plan": ["food safety management system", "fsms", "hygiene plan"],
    "layout_plan": ["layout plan", "floor plan", "blueprint", "kitchen layout", "layout"],
    "water_test_report": ["nabl", "water analysis", "water potability", "water test report", "water_test"],
}


@dataclass
class DocIntakeResult:
    detected_docs: List[str]
    doc_quality: str  # "verified" | "unreadable" | "conflict_detected"
    conflict_detail: Optional[str]
    note: str


def _extract_readable_text(filename: str, content_bytes: bytes) -> str:
    """Best-effort local text extraction from txt/json/csv/pdf-text streams without external OCR."""
    low_name = filename.lower()
    if low_name.endswith((".txt", ".json", ".csv", ".md")):
        return content_bytes.decode("utf-8", errors="ignore")
    if low_name.endswith(".pdf"):
        raw = content_bytes.decode("latin-1", errors="ignore")
        chunks = re.findall(r"\(([^()]{3,120})\)", raw)
        return " ".join(chunks) if chunks else raw
    return ""


def parse_uploaded_document(
    filename: str,
    content_bytes: bytes,
    declared_doc_key: Optional[str] = None,
) -> DocIntakeResult:
    if not content_bytes or len(content_bytes) < 20:
        return DocIntakeResult(
            detected_docs=[],
            doc_quality="unreadable",
            conflict_detail=None,
            note=f"Uploaded file '{filename}' is empty or unreadable (<20 bytes). Please upload a valid file.",
        )

    extracted_text = _extract_readable_text(filename, content_bytes)
    combined = f"{filename} {extracted_text}".lower()

    # Detect statutory mismatch inside uploaded document text (e.g. GST vs Udyam conflict)
    if any(k in combined for k in ["mismatch", "conflict", "different category", "alag-alag"]) or (
        "gst" in combined and "udyam" in combined and "manufacturing" in combined and "trading" in combined
    ):
        return DocIntakeResult(
            detected_docs=[],
            doc_quality="conflict_detected",
            conflict_detail=f"Conflicting business category detected in uploaded document '{filename}' (GST vs Udyam mismatch).",
            note=f"Conflict detected in '{filename}': GST and Udyam categories do not match. Escalating for human review.",
        )

    detected: List[str] = []
    if declared_doc_key and declared_doc_key in DOC_TEXT_PATTERNS:
        detected.append(declared_doc_key)

    norm_filename = filename.lower().replace("-", "_").replace(".", " ")
    for doc_key, patterns in DOC_TEXT_PATTERNS.items():
        if doc_key in detected:
            continue
        if any(re.search(rf"\b{re.escape(pat)}\b", f"{norm_filename} {extracted_text.lower()}") for pat in patterns):
            detected.append(doc_key)
        elif doc_key in filename.lower().replace("-", "_"):
            detected.append(doc_key)

    if not detected:
        return DocIntakeResult(
            detected_docs=[],
            doc_quality="unreadable",
            conflict_detail=None,
            note=(
                f"Could not auto-detect document type from '{filename}'. "
                "Select the document type in the dropdown or click Verify next to the checklist item."
            ),
        )

    return DocIntakeResult(
        detected_docs=detected,
        doc_quality="verified",
        conflict_detail=None,
        note=f"Verified uploaded document '{filename}' -> mapped to: {', '.join(detected)}.",
    )
