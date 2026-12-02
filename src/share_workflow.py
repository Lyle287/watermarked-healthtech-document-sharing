"""Watermarked document sharing for a healthtech appointment workflow."""

from __future__ import annotations

import base64
import json
import os
import time
import uuid
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class InfraiError(RuntimeError):
    def __init__(self, code: str, detail: object, status: int):
        super().__init__(f"Infrai request rejected: {code}")
        self.code = code
        self.detail = detail
        self.status = status


@dataclass(frozen=True)
class AppointmentDocument:
    appointment_id: str
    patient_reference: str
    recipient: str
    pdf_bytes: bytes


def shareable(document: AppointmentDocument) -> bool:
    """External sharing is allowed only for a named appointment document."""
    return bool(document.appointment_id and document.patient_reference and document.recipient and document.pdf_bytes)


class InfraiClient:
    def __init__(self, api_key: str, base_url: str = "https://api.infrai.cc"):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")

    def _request(self, method: str, path: str, body: dict | None = None) -> dict:
        payload = json.dumps(body).encode() if body is not None else None
        request = Request(
            self.base_url + path,
            data=payload,
            method=method,
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
        )
        for attempt in range(4):
            try:
                with urlopen(request, timeout=30) as response:
                    status = response.status
                    raw = response.read()
                envelope = json.loads(raw)
                if not envelope.get("ok"):
                    error = envelope.get("error", {})
                    raise InfraiError(error.get("code", "REQUEST_REJECTED"), error, status)
                return envelope
            except HTTPError as error:
                raw = error.read()
                try:
                    envelope = json.loads(raw)
                except json.JSONDecodeError:
                    if error.code >= 500 and attempt < 3:
                        time.sleep(2**attempt)
                        continue
                    raise
                if not envelope.get("ok"):
                    detail = envelope.get("error", {})
                    raise InfraiError(detail.get("code", "REQUEST_REJECTED"), detail, error.code)
                return envelope
            except URLError:
                if attempt == 3:
                    raise
                time.sleep(2**attempt)
        raise RuntimeError("request retry budget exhausted")

    def ensure_bucket(self, bucket: str) -> None:
        self._request("POST", "/v1/storage/bucket/create", {"name": bucket})

    def watermark(self, pdf_bytes: bytes, text: str) -> bytes:
        # The domain call represented here is infrai.pdf.watermark.
        encoded = base64.b64encode(pdf_bytes).decode()
        result = self._request("POST", "/v1/pdf/watermark", {"pdf": encoded, "text": text, "opacity": 0.2, "position": "center"})
        with urlopen(result["data"]["url"], timeout=30) as response:
            return response.read()

    def signed_download(self, bucket: str, key: str) -> str:
        result = self._request(
            "POST",
            f"/v1/storage/object/presign/{bucket}/{key}",
            {"op": "get", "expires_seconds": 900, "response_disposition": "attachment"},
        )
        return result["data"]["url"]

    def upload(self, bucket: str, key: str, pdf_bytes: bytes) -> None:
        result = self._request(
            "POST",
            f"/v1/storage/object/presign/{bucket}/{key}",
            {"op": "put", "content_type": "application/pdf", "max_bytes": len(pdf_bytes)},
        )
        presign = result["data"]
        payload = pdf_bytes
        headers = dict(presign.get("headers") or {})
        fields = presign.get("fields")
        if fields or (fields is not None and presign["method"].upper() == "POST"):
            boundary = uuid.uuid4().hex
            parts = []
            for name, value in fields.items():
                parts.append(
                    f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
                )
            parts.append(
                f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="document.pdf"\r\n'
                'Content-Type: application/pdf\r\n\r\n'.encode() + pdf_bytes + b"\r\n"
            )
            parts.append(f"--{boundary}--\r\n".encode())
            payload = b"".join(parts)
            headers = {name: value for name, value in headers.items() if name.lower() != "content-type"}
            headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
        elif not any(name.lower() == "content-type" for name in headers):
            headers["Content-Type"] = "application/pdf"
        request = Request(presign["url"], data=payload, method=presign["method"], headers=headers)
        with urlopen(request, timeout=30):
            pass


def prepare_external_share(document: AppointmentDocument, client: InfraiClient, bucket: str = "healthtech-shares") -> str:
    if not shareable(document):
        raise ValueError("an appointment document is required before external sharing")
    client.ensure_bucket(bucket)
    marker = f"appointment:{document.appointment_id} patient:{document.patient_reference}"
    watermarked_pdf = client.watermark(document.pdf_bytes, marker)
    object_key = f"appointments/{document.appointment_id}/{uuid.uuid4().hex}.pdf"
    client.upload(bucket, object_key, watermarked_pdf)
    return client.signed_download(bucket, object_key)


def client_from_environment() -> InfraiClient:
    return InfraiClient(os.environ["INFRAI_API_KEY"])


if __name__ == "__main__":
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length 43 >>\nstream\nBT /F1 18 Tf 72 720 Td (Appointment) Tj ET\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    example_pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for number, body in enumerate(objects, 1):
        offsets.append(len(example_pdf))
        example_pdf.extend(f"{number} 0 obj\n".encode() + body + b"\nendobj\n")
    xref_offset = len(example_pdf)
    example_pdf.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    example_pdf.extend(b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets[1:]))
    example_pdf.extend(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n".encode())
    example = AppointmentDocument("apt-1042", "patient-77", "records@example.org", bytes(example_pdf))
    print(prepare_external_share(example, client_from_environment()))
