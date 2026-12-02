from io import BytesIO
from email.parser import BytesParser
from email.policy import default
from unittest.mock import patch

from src.share_workflow import AppointmentDocument, InfraiClient, shareable


def test_external_share_requires_appointment_identity_and_pdf():
    complete = AppointmentDocument("apt-1042", "patient-77", "records@example.org", b"pdf")
    missing_identity = AppointmentDocument("", "patient-77", "records@example.org", b"pdf")

    assert shareable(complete) is True
    assert shareable(missing_identity) is False


def test_watermark_downloads_returned_url():
    client = InfraiClient("test-key")
    with patch.object(client, "_request", return_value={"data": {"url": "https://example.org/marked.pdf"}}), patch(
        "src.share_workflow.urlopen", return_value=BytesIO(b"%PDF-watermarked")
    ) as download:
        assert client.watermark(b"%PDF-original", "appointment:apt-1042") == b"%PDF-watermarked"
    download.assert_called_once_with("https://example.org/marked.pdf", timeout=30)


def test_upload_uses_presigned_multipart_method_and_fields():
    client = InfraiClient("test-key")
    presign = {"url": "https://example.org/upload", "method": "POST", "fields": {"key": "a.pdf", "policy": "signed-policy"}}
    with patch.object(client, "_request", return_value={"data": presign}), patch(
        "src.share_workflow.urlopen", return_value=BytesIO()
    ) as upload:
        client.upload("bucket", "a.pdf", b"%PDF-test")
    request = upload.call_args.args[0]
    assert request.method == "POST"
    message = BytesParser(policy=default).parsebytes(
        f'Content-Type: {request.get_header("Content-type")}\r\n\r\n'.encode() + request.data
    )
    parts = {part.get_param("name", header="content-disposition"): part for part in message.iter_parts()}
    assert parts["key"].get_payload(decode=True) == b"a.pdf"
    assert parts["policy"].get_payload(decode=True) == b"signed-policy"
    assert parts["file"].get_payload(decode=True) == b"%PDF-test"
    assert parts["file"].get_content_type() == "application/pdf"


def test_upload_uses_raw_body_without_multipart_fields():
    client = InfraiClient("test-key")
    presign = {"url": "https://example.org/upload", "method": "PUT", "fields": {}, "headers": {"X-Signed": "value"}}
    with patch.object(client, "_request", return_value={"data": presign}), patch(
        "src.share_workflow.urlopen", return_value=BytesIO()
    ) as upload:
        client.upload("bucket", "a.pdf", b"%PDF-test")
    request = upload.call_args.args[0]
    assert request.method == "PUT"
    assert request.data == b"%PDF-test"
    assert request.get_header("X-signed") == "value"
