"""The structured result we want from an invoice (SRS REQ-IVP-04).

The same Pydantic model is (1) sent to Ollama as a JSON schema so the model can only answer in
this shape, and (2) used to validate the answer (REQ-IVP-05). Anything not visible on the
invoice must be null, never guessed.
"""

from pydantic import BaseModel, Field


class InvoiceLine(BaseModel):
    description: str = Field(description="Product name exactly as printed, incl. strength/pack")
    batch_no: str | None = Field(default=None, description="Batch / lot number")
    expiry: str | None = Field(default=None, description="Expiry as printed, e.g. 03/2027")
    quantity: float | None = Field(default=None, description="Quantity supplied (packs)")
    bonus: float | None = Field(default=None, description="Free/bonus quantity if shown")
    rate: float | None = Field(default=None, description="Unit price (trade price) per pack")
    discount: float | None = Field(default=None, description="Line discount amount or percent")
    tax: float | None = Field(default=None, description="Line tax amount")
    line_total: float | None = Field(default=None, description="Line net amount")


class InvoiceExtraction(BaseModel):
    supplier_name: str | None = None
    invoice_number: str | None = None
    invoice_date: str | None = Field(default=None, description="As printed, e.g. 28-11-2026")
    subtotal: float | None = None
    discount: float | None = None
    tax: float | None = None
    total: float | None = Field(default=None, description="Grand total payable")
    lines: list[InvoiceLine] = Field(default_factory=list)


def json_schema() -> dict[str, object]:
    return InvoiceExtraction.model_json_schema()
