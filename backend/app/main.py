from pathlib import Path
from uuid import uuid4

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.contracts import Customer, Quotation, RFQRequest
from app.fixtures import fixture_draft_quote

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

app = FastAPI(title="Push-and-Pray")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_methods=["POST"],
    allow_headers=["Content-Type"],
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/rfq")
def submit_rfq(request: RFQRequest) -> Quotation:
    """Return a clearly marked stand-in priced from a synthetic Draft Quote."""
    draft_quote = fixture_draft_quote().model_copy(
        update={
            "rfq_id": f"demo-{uuid4()}",
            "customer": Customer(name=request.customer_name, email=request.customer_email),
            "raw_rfq_text": request.message,
        }
    )
    return Quotation.from_draft_quote(draft_quote, is_demo=True)
